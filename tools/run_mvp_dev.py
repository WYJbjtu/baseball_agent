"""Isolated entry for the one ordinary local development allocation."""
import os
from pathlib import Path
import pwd
import sys

if __name__ == '__main__':
    if not sys.flags.isolated or not sys.dont_write_bytecode or len(sys.argv) != 2:
        sys.exit('Use python -I -B tools/run_mvp_dev.py register|ask|retire')
    command = sys.argv[1]
    if command not in ('register', 'ask', 'retire'):
        sys.exit('Unknown development operation')
    clean = {'HOME': pwd.getpwuid(os.geteuid()).pw_dir, 'PATH': os.defpath}
    if command == 'ask' and os.getenv('DEEPSEEK_API_KEY'):
        clean['DEEPSEEK_API_KEY'] = os.environ['DEEPSEEK_API_KEY']
    os.chdir(Path(__file__).resolve().parents[1])
    entry = 'import os,sys; sys.path.insert(0,os.getcwd()); from tools.mvp_dev import main; sys.exit(main())'
    os.execve(sys.executable, [sys.executable, '-I', '-B', '-c', entry, command], clean)
