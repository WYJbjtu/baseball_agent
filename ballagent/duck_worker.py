"""Fault containment for a single already-authorized native query.

No model programs, new SQL parser or independent source grants here. The caller
compiles and checks the AST, then applies release checks to the result. Native
bindings still validate descriptors and partition seals inside the child.
"""
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from . import foundation_reader
from .sql_tools import ResultBoundary, ToolError, result_table


def query(command, root, years, relations, columns, inputs, spatial, disclose, seconds, logs_only=False):
    import duckdb
    import pyarrow as pa
    config={'enable_external_access':'false','allow_unsigned_extensions':'false',
            'autoload_known_extensions':'false','autoinstall_known_extensions':'false',
            'python_enable_replacements':'false','memory_limit':'384MB','threads':'2',
            'max_temp_directory_size':'0B','temp_directory':''}
    stamps,spans={},{}
    with ExitStack() as stack, closing(duckdb.connect(':memory:',config=config)) as db:
        try:
            if root:
                try:
                    stamps,spans=foundation_reader.bind(db,stack,Path(root),years,set(relations),columns,logs_only=logs_only)
                except (OSError,KeyError,ValueError,pa.ArrowException):
                    raise ToolError('unavailable or incompatible Parquet relation in selected years; inspect_schema') from None
            for ref,tab in inputs.items():
                db.register(ref,pa.table({k:[r[i] for r in tab['rows']] for i,k in enumerate(tab['columns'])}))
            db.execute('SET lock_configuration=true')
            timer=threading.Timer(seconds,db.interrupt)
            timer.start()
            try:
                out=result_table(db.execute(command),spatial_meta=spatial)
            finally:
                timer.cancel()
                timer.join()
        except duckdb.Error as exc:
            # Data/conversion errors can contain a private cell or a path.
            msg=str(exc).splitlines()[0][:210] if isinstance(exc,duckdb.BinderException) and disclose else type(exc).__name__
            if isinstance(exc,duckdb.OutOfMemoryException):
                msg+=': pre-aggregate each side before joining or use a smaller cohort'
            raise ToolError('DuckDB: '+msg) from None
    return out,stamps,spans


def child(parent):
    import resource
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if sys.platform=='linux':
        import ctypes, signal
        # The request worker can be cancelled without running Python cleanup.
        if ctypes.CDLL(None).prctl(1,signal.SIGKILL,0,0,0) or os.getppid()!=parent:
            raise SystemExit(1)
    try:
        reply={'result':query(**json.load(sys.stdin))}
    except ResultBoundary as exc:
        reply={'boundary':exc.kind}
    except ToolError as exc:
        reply={'error':str(exc)}
    json.dump(reply,sys.stdout,allow_nan=False)


def run_query(run, source, **job):
    from .providers import common
    # Propagate the restriction explicitly. The SQL worker receives no profile,
    # operator environment, provider settings or credentials.
    if common():job['logs_only']=True
    seconds=min(run.limits.sql_seconds if run.limits and run.limits.profile=='local' else 6,run.acquisition_time())
    run.event('sql_execution',source=source)
    if not run.product_meter or not run.emit:
        return query(**job,seconds=seconds)
    # Fresh interpreter, even when two native lanes are reading concurrently.
    # Never fork a running Arrow/BLAS thread pool or inherit processor secrets.
    args=[sys.executable,'-IB','-c',
          'import sys; sys.path.insert(0,sys.argv[1]); from ballagent.duck_worker import child; child(int(sys.argv[2]))',
          str(Path(__file__).resolve().parent.parent),str(os.getpid())]
    payload=json.dumps(dict(job,seconds=seconds),allow_nan=False).encode()
    end=time.monotonic()+min(seconds+3,run.acquisition_time())
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          env={'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},close_fds=True) as proc:
        try:
            while True:
                left=min(end-time.monotonic(),run.acquisition_time())
                if left<=0:
                    run.event('sql_interrupted',reason='query deadline')
                    raise ToolError('DuckDB execution timed out; pre-aggregate or narrow the query')
                try:
                    raw,_=proc.communicate(payload,timeout=min(.2,left))
                    break
                except subprocess.TimeoutExpired:
                    payload=None
        finally:
            if proc.poll() is None:proc.kill()
    if proc.returncode:
        run.event('sql_interrupted',reason='native exit',exit_code=proc.returncode)
        raise ToolError('DuckDB worker stopped without a result; simplify the operation or reuse earlier aggregates')
    reply=json.loads(raw)
    if 'boundary' in reply:raise ResultBoundary(reply['boundary'])
    if 'error' in reply:raise ToolError(reply['error'])
    out,stamps,spans=reply['result']
    return out,{int(y):v for y,v in stamps.items()},{k:{int(y):v for y,v in values.items()} for k,values in spans.items()}
