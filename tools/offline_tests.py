"""Run pytest with disposable fixtures, including on failed or interrupted runs."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

GIB = 1024**3


def check_space():
    paths = [Path.cwd(), Path(tempfile.gettempdir())]
    if 'microsoft' in os.uname().release.lower():
        # A dynamically sized WSL filesystem can report more space than its host.
        host = Path(os.environ.get('BASEBALL_WSL_HOST_DRIVE', '/mnt/c'))
        if not host.is_mount():
            raise SystemExit('Mount the Windows drive holding the WSL disk and set BASEBALL_WSL_HOST_DRIVE.')
        paths.append(host)
    for path in paths:
        free = shutil.disk_usage(path).free
        print(f'{path} · {free/GIB:.2f} GiB free', flush=True)
        if free < GIB:
            raise SystemExit('Leave at least 1 GiB free for the offline checks.')
    return paths


def interrupted(signum, frame):
    raise KeyboardInterrupt


def main():
    os.umask(0o077)
    paths = check_space()
    signal.signal(signal.SIGTERM, interrupted)
    if any(arg.startswith('--basetemp') for arg in sys.argv[1:]):
        raise SystemExit('This runner owns its disposable test directory.')
    env = {k:v for k,v in os.environ.items()
           if not k.startswith(('BASEBALL_', 'PYTEST_')) and k not in
           ('DEEPSEEK_API_KEY', 'OPENAI_API_KEY', 'POSTGRES_PASSWORD')}
    peak = 0
    with tempfile.TemporaryDirectory(prefix='baseball-offline-') as root:
        env.update(TMPDIR=root, BASEBALL_PG_ENABLED='0')
        args = [sys.executable, '-m', 'pytest', '-q', *sys.argv[1:]]
        with subprocess.Popen(args, env=env) as tests:
            try:
                while True:
                    try:
                        return tests.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        if any(shutil.disk_usage(p).free < GIB//2 for p in paths):
                            raise SystemExit('Low space during tests. Stopping and cleaning fixtures.')
                        # Files may disappear between directory enumeration and stat.
                        sample = subprocess.run(['du','-sB1',root], capture_output=True, text=True)
                        if sample.stdout:
                            peak = max(peak, int(sample.stdout.split()[0]))
            finally:
                if tests.poll() is None:
                    tests.terminate()
                    try:
                        tests.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        tests.kill()
                        tests.wait()
                print(f'Sampled fixture peak {peak/1024**2:.1f} MiB. Cleaning disposable root.', flush=True)


if __name__ == '__main__':
    sys.exit(main())
