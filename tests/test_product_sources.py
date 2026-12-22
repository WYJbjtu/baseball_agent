import os
import socket
import pytest
from unittest.mock import Mock

from ballagent import access, addresses, product


@pytest.fixture(autouse=True)
def startup_env(monkeypatch):
    monkeypatch.setattr(os,'environ',os.environ.copy())


def test_startup_confirms_only_reviewed_fake_names_once(monkeypatch):
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"www.nps.gov":null,"blogs.loc.gov":null}')
    monkeypatch.setenv('BASEBALL_NPS_PAGE_IPV4','1.1.1.1')
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','mwmbl')
    monkeypatch.delenv('BASEBALL_PG_ENABLED',raising=False)
    fake=Mock(return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('198.18.1.1',443))])
    resolver=Mock(side_effect=lambda hosts:dict.fromkeys(hosts,'1.1.1.1'))
    monkeypatch.setattr(socket,'getaddrinfo',fake);monkeypatch.setattr(addresses,'confirm',resolver)
    product.configure_sources();product.configure_sources()
    assert os.getenv('BASEBALL_PG_ENABLED')=='1'
    resolver.assert_called_once_with(['api.mwmbl.org','blogs.loc.gov']);assert fake.call_count==2
    assert product.verified_pin('blogs.loc.gov')=='1.1.1.1'
    assert product.verified_pin('www.nps.gov') is None


def test_startup_respects_opt_out_holds_and_mixed_dns(monkeypatch):
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','exa')
    monkeypatch.setenv('BASEBALL_PG_ENABLED','0');monkeypatch.setenv('BASEBALL_WEB_ENABLED','0')
    product.configure_sources();assert os.getenv('BASEBALL_PG_ENABLED')=='0'
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','1')
    monkeypatch.setattr(access,'receipt',lambda h:{'held':h=='mcp.exa.ai'})
    addresses.prepare(set())  # offline harness forbids any resolution
    monkeypatch.setattr(access,'receipt',lambda h:{})
    monkeypatch.setenv('BASEBALL_CONFIRM_FAKE_IP','0');addresses.prepare(set())
    monkeypatch.setenv('BASEBALL_CONFIRM_FAKE_IP','1')
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**kw:[(0,0,0,'',(ip,443)) for ip in ('127.0.0.1','198.18.0.1')])
    closed=set();addresses.prepare(closed);assert 'mcp.exa.ai' in closed
