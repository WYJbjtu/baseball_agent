"""Operator entry: python -I -B tools/run_rag_02.py register|1|2|3|4|retire. No secret on argv."""
import os
from pathlib import Path
import pwd
import sys

if __name__=='__main__':
    if not sys.flags.isolated or not sys.dont_write_bytecode or len(sys.argv)!=2:
        sys.exit('Use the trusted environment python -I -B tools/run_rag_02.py COMMAND')
    command=sys.argv[1]
    if command not in ('register','1','2','3','4','retire'):sys.exit('Unknown RAG-02 operation')
    # Fresh interpreter before product/HTTP imports. No proxy, debug, PG, or
    # alternate-provider variables. The credential never travels in an argument.
    clean={'HOME':pwd.getpwuid(os.geteuid()).pw_dir,'PATH':os.defpath}
    if command.isdigit() and os.getenv('DEEPSEEK_API_KEY'):clean['DEEPSEEK_API_KEY']=os.environ['DEEPSEEK_API_KEY']
    os.chdir(Path(__file__).resolve().parents[1])
    entry="import os,sys; sys.path.insert(0,os.getcwd()); from tools.rag_development import main; sys.exit(main())"
    os.execve(sys.executable,[sys.executable,'-I','-B','-c',entry,command],clean)
