import argparse
import json
import sys

from pydantic import ValidationError

from .delivery import deliver
from .domain import EVENTS, MEASURES, Ranking, Scope
from .runtime import Run, Stop
from . import product
from .stores import ConversationStore


def main():
    cli = argparse.ArgumentParser(description='Read-only Statcast research')
    cli.add_argument('--trace', action='store_true', help='write request diagnostics to stderr')
    subs = cli.add_subparsers(dest='command', required=True)
    from . import knowledge_cli
    knowledge_cli.parser(subs)
    subs.add_parser('ask').add_argument('question')
    mode=subs.add_parser('serve',help='same-origin loopback API and browser interface').add_mutually_exclusive_group()
    mode.add_argument('--archive-only',action='store_true',help='disable live questions intentionally')
    mode.add_argument('--setup',action='store_true',help='set private interactive limits and shared research permission, then exit')
    mode.add_argument('--usage',action='store_true',help='show local interactive spending and holds, then exit')
    mode.add_argument('--gallery',action='store_true',help='serve only the offline visual fixtures, without any API or credentials')
    subs.add_parser('chat',help='isolated follow-ups in this process; /reset forgets the last turn')
    lookup = subs.add_parser('lookup', help='fully specified local query, no LLM')
    rank=subs.add_parser('rank',help='rank observed archive pitcher means, no LLM')
    rank.add_argument('--minimum',required=True,type=int,help='minimum non-null measurements in scope')
    rank.add_argument('--direction',required=True,choices=['highest','lowest']); rank.add_argument('--limit',required=True,type=int)
    lookup.add_argument('player')
    for cmd in (lookup,rank):
        cmd.add_argument('year',type=int);cmd.add_argument('metric',choices=list(MEASURES) if cmd is rank else ['pitch_rows',*MEASURES,*EVENTS]);
        cmd.add_argument('--batter-side',choices=['L','R']);cmd.add_argument('--pitcher-hand',choices=['L','R'])
        cmd.add_argument('--start');cmd.add_argument('--end');cmd.add_argument('--competition',default='regular',choices=['regular','postseason'])
        cmd.add_argument('--pitch',help='Statcast pitch type, e.g. FF')
    lookup.add_argument('--role', choices=['pitcher','batter'],default='pitcher')
    a = cli.parse_args()
    if a.command == 'knowledge':return knowledge_cli.execute(a)
    if a.command == 'serve':
        if a.setup or a.usage:
            from . import interactive
            try:
                if a.setup:
                    interactive.setup()
                else:
                    interactive.configure()
                    interactive.print_usage()
            except (Stop,OSError,EOFError,ValueError) as exc:
                cli.error(str(exc) if isinstance(exc,Stop) else 'Check private file access and enter valid limits.')
            return
        from .api import serve
        serve(archive_only=a.archive_only,gallery=a.gallery); return
    if a.command in ('ask','chat'):
        try:
            from . import interactive
            interactive.configure()
            product.credentials()
            limits = product.Limits.configured()
            product.status(limits)
            product.configure_sources()
        except (OSError,ValueError,Stop) as exc:
            cli.error(str(exc) if isinstance(exc, Stop) else 'cannot read private product configuration')
    def new_turn():
        run = limits.run()
        if limits.profile == 'local':
            try:interactive.prepare(run)
            except Stop as exc:cli.error(str(exc))
        return run
    if a.command == 'chat':
        turns = ConversationStore()
        for line in sys.stdin:
            question=line.strip()
            if question == '/reset':
                turns.forget('cli'); print('Previous turn cleared.',flush=True); continue
            if question in ('/quit','/exit'):
                break
            run=new_turn(); print(deliver(question,run,previous=turns.get('cli')),flush=True); turns.commit('cli',question,run)
            if a.trace:
                for event in run.events:
                    print(json.dumps(event),file=sys.stderr)
        return
    run = new_turn() if a.command=='ask' else Run()
    try:
        if a.command == 'ask':
            text = deliver(a.question, run)
        else:
            fields={k:v for k,v in vars(a).items() if k in Scope.model_fields}
            scope=(Ranking(scope=fields|{'player':None},minimum=a.minimum,direction=a.direction,limit=a.limit)
                   if a.command=='rank' else Scope(**fields))
            text = deliver(scope, run)
        print(text)
    except ValidationError:
        cli.error('invalid lookup parameters')
    finally:
        if a.trace:
            for event in run.events:
                print(json.dumps(event, ensure_ascii=False), file=sys.stderr)


if __name__ == '__main__':
    main()
