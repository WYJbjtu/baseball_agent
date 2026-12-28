"""Portable data notices. Credit delivered evidence, independent of layout."""
import re

from .foundation_names import CREDIT as REGISTER
from .retrosheet import CREDIT as RETROSHEET


NOTICES = {
    'retrosheet': RETROSHEET,
    'register': ('Contains information from the Chadwick Baseball Bureau Persons Register '
                 'https://github.com/chadwickbureau/register under the ODC Attribution License 1.0 '
                 'https://opendatacommons.org/licenses/by/1-0/'),
}


def without_echoes(text):
    """Only standalone copies of the notices supplied to the model.

    Do this before normal URL removal, which would leave orphaned punctuation.
    The native evidence appendix and genuine source discussion are separate.
    """
    if 'Retrosheet' not in text and 'Chadwick' not in text:
        return text
    copies = (RETROSHEET, REGISTER, NOTICES['register'],
              'Player IDs: Chadwick Baseball Bureau Persons Register (ODC-By 1.0).')
    def echo(line):
        plain = re.sub(r'\[([^\]]+)\]\(https?://[^)]+\)', r'\1', line)
        plain = ' '.join(plain.strip(' \t*_>').replace('“','"').replace('”','"').split())
        return plain in copies or plain == RETROSHEET+' '+copies[-1]
    return '\n'.join(line for line in text.split('\n') if not echo(line))


def notices(tables, *, logs=False, register=False):
    for table in tables:
        v = table.get('version', {})
        logs |= bool(table.get('source') == 'Retrosheet' or v.get('retrosheet') or v.get('packaged_retrosheet'))
        # The linked edition uses Register keys. The standalone packaged
        # Daily Logs projection is independent of the Register.
        register |= bool(v.get('retrosheet') or v.get('register_identity'))
    return {key: NOTICES[key] for key, used in [('retrosheet',logs),('register',register)] if used}


def order_inputs(run, answer):
    """A revised order may use the earlier names without re-running its SQL."""
    from .continuity import admitted_decisions, prior_context
    from .domain import mentioned
    article = answer.partition('\n\nEvidence:\n')[0]
    for packet in prior_context(run):
        # Editorial prose may mention a previously selected subject without
        # asking for a new measurement or a revised order.
        for table in packet['native_tables'].values():
            if any(mentioned(name,article) for name in table.get('labels',{}).values()):
                yield table
    basis = (run.context.prior_lineup or {}).get('entry_request')
    if not basis or not run.context.focus_question:
        return
    ids = {row.get('player') for view in (run.presentation or {}).get('items', ())
           if view.get('spec', {}).get('kind')=='lineup' for row in view.get('records', {}).values()
           if isinstance(row, dict)}
    # Acyclic, latest first. A prior slot can be more than one edit old.
    for packet in reversed(admitted_decisions(run)):
        if packet['analytical_focus']['request'] != basis:
            continue
        decision = packet['decision']
        slots = decision.get('ordered_selection', {}).get('slots', ())
        if not any(s['player'] in ids or mentioned(s['name'], article) for s in slots):
            break
        for ref in decision['cited']:
            if ref in packet['native_tables']:
                yield packet['native_tables'][ref]
        basis = decision.get('order_basis')
        if not basis:
            break


def for_answer(run, answer):
    # An abandoned inspection doesn't implicate every later answer. Use
    # admitted / provisional tables (including historical lineage) when
    # available. Checkpoints may only have the retained dependency closure.
    tables = run.tables or (run.memory or {}).get('native_tables', {})
    if run.assessment:
        tables = {ref: tables[ref] for ref, _ in run.assessment.table_lines if ref in tables}
    events = {e['event'] for e in run.events}
    logs = ('retrosheet.org/' in answer or any('retrosheet.org/' in line for line in
            (run.assessment.lines if run.assessment else ())) or ('structured_read' in events and not run.assessment))
    return notices([*tables.values(), *order_inputs(run, answer)], logs=logs,
                   register='register_identity' in events)


def delivered(run):
    event = next((e for e in reversed(run.events) if e['event']=='final'), {})
    return {key: NOTICES[key] for key in event.get('data_credits', ()) if key in NOTICES}
