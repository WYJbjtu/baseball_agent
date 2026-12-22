"""A registration-time restriction is not necessarily in any worker's events."""
import pytest
from tools import cognitive_campaign as campaign


@pytest.mark.parametrize('web,count',[(True,1),(True,9),(False,1)])
def test_external_hold_precedes_all_io_except_marker_check(tmp_path,monkeypatch,web,count):
    monkeypatch.delenv('DEEPSEEK_API_KEY',raising=False)
    monkeypatch.setattr(campaign,'public_pin',lambda *a:pytest.fail('unexpected DNS'))
    hold=tmp_path/'cognitive-access-hold.json'
    hold.write_text('')  # Even an incomplete registrar receipt must hold, not unlock.
    with pytest.raises(SystemExit,match='held before traffic'):
        campaign.launch(tmp_path/'absent-questions',tmp_path/'cognitive-new',web,count)
    assert list(tmp_path.iterdir())==[hold]
