"""A measured breakdown and a highest-group selection are different outcomes."""
import pytest

from ballagent.answer import assess
from ballagent.domain import Observation, Scope, Verdict
from ballagent.runtime import Run


@pytest.mark.parametrize('members,group_only,status', [(['r0','r1'],['o0'],'supported'),
    (['r0'],['o0'],'partial'), (['r0','r1'],[],'partial')])
def test_breakdown_correction_requires_assessed_whole_group(members,group_only,status):
    q='Group the measured speed by batter side.'
    r=Run();r.task.question=q;r.task.add(q,'coordinator','measurement',relation='selection')
    rows=[Observation(Scope(player='Test Pitcher',year=2022,metric='pitch_speed',competition='regular',batter_side=side),1,'archive',88+i,12) for i,side in enumerate('LR')]
    r.group_refs=[[0,1]]
    result=assess(q,rows,Verdict(findings={'o0':members},group_only=group_only),r,web_gap='no candidate')
    assert len(r.published)==len(members) and r.task.status==status
    if status=='supported':
        assert not r.task.gaps and not r.task.requirements[0].relations and len(result.lines)==2
    else:
        assert r.task.requirements[0].relations=={'selection'}
        assert 'highest or lowest group' in ' '.join(result.lines)
