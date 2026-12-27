"""Offline regression harness. No implicit resolver, network connection or operator ledger."""
import itertools
import socket
import pytest
from ballagent import access


@pytest.fixture(autouse=True)
def offline_only(monkeypatch,tmp_path):
    def denied(*a,**kw):pytest.fail('unexpected real network operation in offline suite')
    monkeypatch.setattr(socket,'getaddrinfo',denied)
    monkeypatch.setattr(socket.socket,'connect',denied)
    monkeypatch.setattr(socket.socket,'connect_ex',denied)
    monkeypatch.setattr(access,'directory',lambda:tmp_path/'allocation')
    # Isolate product usage/credentials as well as source ledgers. Web tests
    # explicitly mock the transport; an operator's archive-only shell isn't a fixture.
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('BASEBALL_WEB_ENABLED',raising=False)
    ticks=itertools.count(100,10);monkeypatch.setattr(access,'time',lambda:next(ticks))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')  # tests opt in with private DBs
    monkeypatch.delenv('DEEPSEEK_API_KEY',raising=False)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    monkeypatch.delenv('POSTGRES_PASSWORD',raising=False)
