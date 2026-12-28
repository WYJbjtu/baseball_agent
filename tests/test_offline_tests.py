"""Synthetic Windows interop only. No shell or host storage probes."""
from pathlib import Path
from types import SimpleNamespace
import subprocess

import pytest

from tools import offline_tests as runner


@pytest.fixture
def wsl(monkeypatch):
    monkeypatch.delenv('BASEBALL_WSL_HOST_DRIVE',raising=False)
    monkeypatch.setenv('WSL_DISTRO_NAME',"Distro 'Sample'")
    monkeypatch.setenv('WSLENV','UNRELATED/w')
    monkeypatch.setenv('UNRELATED','private')
    monkeypatch.setattr(runner.os,'uname',lambda: SimpleNamespace(release='microsoft-standard-WSL2'))
    monkeypatch.setattr(Path,'is_mount',lambda path:path==Path('/custom/r'))


def test_detect_registered_disk_and_check_host_space(wsl,monkeypatch):
    calls=[]
    def probe(command,*,env,timeout,check,capture_output,**kwargs):
        calls.append(command[0])
        assert check and capture_output and 0<timeout<=20 and 'UNRELATED' not in env
        assert env['WSLENV']=='WSL_DISTRO_NAME/w'
        if command[0]=='powershell.exe':
            assert env['WSL_DISTRO_NAME'] not in command[-1] and '-NoProfile' in command
            return SimpleNamespace(stdout=b'R\r\n')
        assert command==['wslpath','-u','R:\\']
        return SimpleNamespace(stdout='/custom/r/\n')
    monkeypatch.setattr(subprocess,'run',probe)
    monkeypatch.setattr(runner.shutil,'disk_usage',
                        lambda path:SimpleNamespace(free=1 if path==Path('/custom/r') else 2*runner.GIB))
    with pytest.raises(SystemExit,match='GiB'):
        runner.check_space()
    assert calls==['powershell.exe','wslpath']


@pytest.mark.parametrize('result',[b'',b'Z\nD',b'1',b'Network',b'\xff',None])
def test_no_default_drive_on_lookup_failure(wsl,monkeypatch,result):
    def failed(command,**kwargs):
        if result is None:raise subprocess.TimeoutExpired(command,20)
        return SimpleNamespace(stdout=result)
    monkeypatch.setattr(subprocess,'run',failed)
    with pytest.raises(SystemExit,match='BASEBALL_WSL_HOST_DRIVE'):
        runner.check_space()


def test_verified_override_needs_no_interop(wsl,monkeypatch):
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:pytest.fail('unexpected interop'))
    monkeypatch.delenv('WSL_DISTRO_NAME')
    with pytest.raises(SystemExit):runner.wsl_host_drive()
    monkeypatch.setenv('BASEBALL_WSL_HOST_DRIVE','/custom/r')
    assert runner.wsl_host_drive()==Path('/custom/r')
    monkeypatch.setenv('BASEBALL_WSL_HOST_DRIVE','/custom/unmounted')
    with pytest.raises(SystemExit):runner.wsl_host_drive()
