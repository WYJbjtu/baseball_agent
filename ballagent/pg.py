"""Optional fixed local PostgreSQL source. No DSN, SQL or role from the model."""
from contextlib import contextmanager, nullcontext
from threading import Lock
from datetime import UTC, datetime
import math
import os

from .domain import COMPETITIONS, EVENTS, MEASURES, Missing, Observation, filters
from .runtime import Stop

ROLE = 'baseball_readonly'
DB = 'baseball_analytics'
GUARD = """SELECT session_user=current_user AND current_user=%s AND current_database()=%s
 AND current_setting('transaction_read_only')='on' AND current_setting('default_transaction_read_only')='on'
 AND current_schemas(false)=ARRAY['pg_catalog']::name[]
 AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)
 AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
 AND NOT has_database_privilege(current_database(),'CREATE')
 AND NOT EXISTS (SELECT FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
                 AND has_schema_privilege(oid,'CREATE'))
 AND NOT EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
   WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND c.relkind IN ('r','p','v','m','f')
   AND (has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
        OR has_any_column_privilege(c.oid,'INSERT,UPDATE,REFERENCES')))
 AND (SELECT count(*)=2 FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
      WHERE n.nspname='public' AND c.relname IN ('player_dictionary','statcast_pitches')
      AND c.relkind IN ('r','p') AND has_table_privilege(c.oid,'SELECT'))
 FROM pg_roles r WHERE rolname=current_user"""


# A worker may run two native reads, never two PostgreSQL transactions.
# Guard the actual connection, including archive fallback and identity reads.
_lane=Lock()


@contextmanager
def reader(run):
    with _lane if run.native_lock else nullcontext():
        with _reader(run) as cur:yield cur


@contextmanager
def _reader(run):
    if run.rag_campaign is not None:
        raise Stop('local campaign source disabled')
    if os.environ.get('BASEBALL_PG_ENABLED') != '1':
        raise Stop('local PostgreSQL disabled')
    password = os.environ.get('POSTGRES_PASSWORD')
    if not password:raise Stop('reader password not configured')
    if any(k.startswith('PG') for k in os.environ):raise Stop('ambient PG overrides not permitted')
    try:
        import psycopg2
    except ImportError:
        raise Stop('PostgreSQL driver unavailable') from None
    conn = None
    try:
        run.db_call('connect')
        statement_ms = int(run.limits.sql_seconds*1000) if run.limits and run.limits.profile=='local' else 2500
        if run.limits:statement_ms=min(statement_ms,max(1,int(run.acquisition_time()*1000)))
        conn = psycopg2.connect(host='127.0.0.1',hostaddr='127.0.0.1',port=5433,dbname=DB,user=ROLE,
            password=password,passfile='/dev/null',sslmode='disable',gssencmode='disable',connect_timeout=2,
            options=f'-c default_transaction_read_only=on -c default_transaction_isolation=repeatable\\ read -c search_path=pg_catalog -c statement_timeout={statement_ms} -c lock_timeout=500 -c work_mem=4MB -c max_parallel_workers_per_gather=0')
        with conn.cursor() as cur:
            run.db_call('role_check'); cur.execute(GUARD,(ROLE,DB))
            if cur.fetchone() != (True,):
                run.event('db_role', verified=False)
                raise Stop('PostgreSQL reader role not verified')
            run.event('db_role', verified=True)
            yield cur
    except psycopg2.Error as exc:
        # SQLSTATE is safe; a database error message can include connection or input details.
        run.event('db_error', sqlstate=exc.pgcode)
        message=str(exc).lower()
        reason=next((label for needle,label in (('connection refused','loopback port 5433 refused connection'),
                    ('password authentication failed','reader authentication failed'),('timeout','reader timed out'),
                    ('permission denied','reader permission denied')) if needle in message), 'local PostgreSQL read failed')
        if exc.pgcode in ('42703','42803','42883','42702','42P01','42601','22012','57014'):
            reason={'42703':'unknown column','42803':'invalid GROUP BY','42883':'function or argument type mismatch','42702':'ambiguous column','42P01':'unknown relation','42601':'syntax error','22012':'division by zero','57014':'statement timed out'}[exc.pgcode]
        if exc.pgcode:
            # Never forward PG's raw detail/line (it may echo data or parameters).
            hint={'0A000':'unsupported feature; ORDER BY a UNION output column or use an outer SELECT',
                  '42883':'cast to numeric for round(value, decimals) or compute in Python',
                  '42702':'qualify columns with the relation alias','42703':'inspect logical field names and SELECT aliases',
                  '42803':'group non-aggregates or aggregate in a CTE first','22012':'use NULLIF(denominator,0)',
                  '57014':'narrow the year range or pre-aggregate before joining'}.get(exc.pgcode)
            if hint:reason+=f' ({exc.pgcode}): '+hint
        raise Stop(reason) from None
    finally:
        if conn is not None:
            conn.close()  # discard transaction, never commit


def metadata(run):
    if run.pg_inventory is None:run.pg_inventory=inventory(run)
    return run.pg_inventory


def inventory(run=None):
    """Live read-only inventory. Only the logical analytical view goes to roles."""
    from .runtime import Run
    run=run or Run(); view={'enabled':os.getenv('BASEBALL_PG_ENABLED')=='1',
                     'observed_at':datetime.now(UTC).isoformat(timespec='seconds')}
    try:
        with reader(run) as cur:
            run.db_call('columns')
            cur.execute("""SELECT table_name,column_name,data_type FROM information_schema.columns
                WHERE table_schema='public' AND table_name IN ('player_dictionary','statcast_pitches')
                ORDER BY table_name,ordinal_position LIMIT 512""")
            tables={}
            for table,name,kind in cur:tables.setdefault('public.'+table,{})[name]=kind
            run.db_call('observed_span')
            cur.execute('SELECT min(game_date),max(game_date) FROM public.statcast_pitches')
            span=[v.isoformat() if v else None for v in cur.fetchone()]
            return view|{'state':'reader verified','tables':tables,'date_coverage':span}
    except Stop as exc:return view|{'state':str(exc),'date_coverage':'unknown'}


def identify(cur, s, run):
    first, _, last = s.player.rpartition(' ')
    run.db_call('identity')
    cur.execute('SELECT DISTINCT player_id FROM public.player_dictionary WHERE lower(player_name) IN (lower(%s),lower(%s)) LIMIT 2',
                (s.player,last+', '+first))
    rows = cur.fetchall()
    if len(rows) != 1 or type(rows[0][0]) is not int or rows[0][0] <= 0:
        return Missing(s,'ambiguous player name' if len(rows)>1 else 'player not found in directory')
    return rows[0][0]


def lookup_pg(cur, s, player_id, run):
    # Only closed schema constants select SQL structure. All data are bound parameters.
    subject = {'pitcher':'pitcher_id','batter':'batter_id'}[s.role]
    where = [subject+'=%s','game_date >= %s','game_date <= %s','game_type = ANY(%s)']
    params = [player_id, s.start or f'{s.year}-01-01', s.end or f'{s.year}-12-31', list(COMPETITIONS[s.competition])]
    for col,val in filters(s).items():
        where.append(col+'=%s'); params.append(val)
    if s.metric=='pitch_rows':projection='count(*), count(*)'
    elif s.metric in EVENTS:
        projection = 'count(*), count(*) FILTER (WHERE events=ANY(%s))'
        params.insert(0,list(EVENTS[s.metric]))
    else:
        col=MEASURES[s.metric][0]; projection=f'count({col}),avg({col}::numeric)'
    run.db_call('aggregate')
    cur.execute('SELECT '+projection+' FROM public.statcast_pitches WHERE '+' AND '.join(where),params)
    n,value = cur.fetchone()
    if not n or value is None:
        return Missing(s,'no matching records with usable values')
    if not math.isfinite(value):
        return Missing(s,'non-finite result')
    return Observation(s,player_id,'PostgreSQL public.statcast_pitches',int(value) if s.metric in EVENTS or s.metric=='pitch_rows' else float(value),n)
