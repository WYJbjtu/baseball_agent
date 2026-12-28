"""Run pytest with disposable fixtures, including on failed or interrupted runs."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

GIB = 1024**3


# Query only the current distribution's registered disk. The Windows volume
# containing that file can differ from both the Windows system and Linux drives.
# https://learn.microsoft.com/en-us/windows/wsl/vhd-size
_VOLUME = r"""
$ErrorActionPreference = 'Stop'
$entries = @(Get-ChildItem -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' |
    Where-Object { $_.GetValue('DistributionName') -eq $env:WSL_DISTRO_NAME })
if ($entries.Count -ne 1 -or $entries[0].GetValue('Version') -ne 2) { exit 1 }
$entry = $entries[0]
$disk = [IO.Path]::Combine($entry.GetValue('BasePath'), $entry.GetValue('VhdFileName', 'ext4.vhdx'))
if ($disk.StartsWith('\\?\')) { $disk = $disk.Substring(4) }
if ($disk -notmatch '^[a-z]:\\' -or -not [IO.File]::Exists($disk)) { exit 1 }
(Get-Volume -FilePath $disk).DriveLetter
"""


def wsl_host_drive():
    error = 'Mount the Windows volume holding the WSL disk and set BASEBALL_WSL_HOST_DRIVE to its Linux mount point.'
    configured = os.environ.get('BASEBALL_WSL_HOST_DRIVE')
    if configured is not None:
        path = Path(configured)
    else:
        # Pass the distribution name as data. Never splice it into shell code,
        # forward unrelated WSLENV entries or log the private disk path.
        if not os.environ.get('WSL_DISTRO_NAME'):
            raise SystemExit(error)
        env = {k:os.environ[k] for k in ('PATH','WSL_INTEROP','WSL_DISTRO_NAME') if k in os.environ}
        env['WSLENV'] = 'WSL_DISTRO_NAME/w'
        try:
            result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',_VOLUME],
                                    env=env, timeout=20, check=True, capture_output=True)
            drive = result.stdout.strip().decode('ascii')
            if len(drive)!=1 or not drive.isalpha():
                raise SystemExit(error)
            mount = subprocess.run(['wslpath','-u',drive+':\\'], env=env, timeout=5, check=True,
                                   capture_output=True, text=True)
            path = Path(mount.stdout.strip())
        except (OSError, UnicodeError, subprocess.SubprocessError):
            raise SystemExit(error) from None
    if not path.is_absolute() or path == Path('/') or not path.is_mount():
        raise SystemExit(error)
    return path


def check_space():
    paths = [Path.cwd(), Path(tempfile.gettempdir())]
    if 'microsoft' in os.uname().release.lower():
        # A dynamically sized WSL filesystem can report more space than its host.
        paths.append(wsl_host_drive())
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
