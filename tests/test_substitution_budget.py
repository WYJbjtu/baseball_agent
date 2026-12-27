import pytest

from ballagent import product, providers
from ballagent.model import FinalizationReserve
from ballagent.runtime import Stop


def test_fixed_shared_ceiling_including_prior_hold_and_tools(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    old=product.Limits().run().product_meter
    old.dispatch=('openai','composer','gpt-6.3-astra')
    old.reserve(32000,260)
    old.failed('model_transport_failure')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('BASEBALL_PRODUCT_STUDY','substitution-v1')
    monkeypatch.setenv('BASEBALL_SUBSTITUTION_LIMIT_CENTS','115')
    def state():
        return product.status(product.Limits())['substitution']
    assert state()['prior_held_nano']==330400000
    op=product.reserve_tool('tool','search','abc')
    assert state()['held_nano']==331150000
    product.settle_tool(op,200,'result',25,750)
    a,b=[product.Limits().run().product_meter for _ in range(2)]
    a.dispatch=('deepseek','analytics','deepseek-flash')
    b.dispatch=('openai','analytics','gpt-6.2-sol')
    a.reserve(30000,500)
    with pytest.raises(FinalizationReserve):b.reserve(4000,100)
    a.details={'price':50000,'status':'stop'}
    a.settle(200,30)
    b.reserve(4000,100)
    product.interrupted(b.request)
    assert state()['held_nano']==341400000
    assert state()['estimated_nano']==800000
    monkeypatch.setenv('BASEBALL_OPENAI_LIMIT_CENTS','1')
    c=product.Limits().run().product_meter
    c.dispatch=('openai','composer','gpt-6.2-sol')
    with pytest.raises(FinalizationReserve):c.reserve(1,1)
    monkeypatch.setenv('BASEBALL_SUBSTITUTION_LIMIT_CENTS','3001')
    with pytest.raises(Stop):state()
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    assert not product.studying()
    assert providers.ceiling()==10_000_000
