import json
import os
import socket
import pytest
from unittest.mock import Mock

from ballagent import access, addresses, product, serving


@pytest.fixture(autouse=True)
def startup_env(monkeypatch):
    monkeypatch.setattr(os,'environ',os.environ.copy())


def test_private_serving_defaults_never_grant_research_or_fall_back_on_error(monkeypatch,tmp_path):
    monkeypatch.setattr(os,'environ',{'HOME':str(tmp_path),'_BASEBALL_ARCHIVE_FALLBACK':'/legacy'})
    path=product.directory()/'serving.json'
    data=dict.fromkeys(serving.SWITCHES|serving.OFF,'0') | dict.fromkeys(serving.PATHS,'/private')
    valid=json.dumps(data)
    for content in [valid[:-1]+',"BASEBALL_ARCHIVE":"/other"}', '{}', 'export A=b',
                    *(json.dumps(data|override) for override in [dict(BASEBALL_WEB_ENABLED='1'),
                      dict(BASEBALL_DEEPSEEK_NATIVE_SEARCH='1'),dict(BASEBALL_ARCHIVE='relative'),
                      dict(BASEBALL_FOUNDATION_NAMES=True),dict(BASEBALL_PG_ENABLED='1')])]:
        path.write_text(content);path.chmod(0o600)
        with pytest.raises(product.Stop,match='serving.json'):product.configure_sources(archive_only=True)
    path.write_text(valid);path.chmod(0o644)
    with pytest.raises(product.Stop,match='serving.json'):serving.local_defaults()
    path.unlink();path.symlink_to(tmp_path/'absent')
    with pytest.raises(product.Stop,match='serving.json'):serving.local_defaults()
    assert 'BASEBALL_ARCHIVE' not in os.environ and 'BASEBALL_WEB_ENABLED' not in os.environ
    monkeypatch.setenv('BASEBALL_PRODUCT_PROFILE','cloud')
    assert serving.local_defaults()=={}
    path.unlink();monkeypatch.delenv('BASEBALL_PRODUCT_PROFILE')
    product.configure_sources(archive_only=True)
    assert os.environ['BASEBALL_ARCHIVE']=='/legacy' and os.environ['BASEBALL_PG_ENABLED']=='1'
    monkeypatch.setenv('BASEBALL_ARCHIVE',str(tmp_path))
    (tmp_path/'READY').touch()
    with pytest.raises(product.Stop,match='overlapping'):product.configure_sources(archive_only=True)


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
