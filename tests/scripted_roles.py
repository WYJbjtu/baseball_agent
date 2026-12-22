"""Supply bounded decisions for the new roles in historical Planner/Judge scenarios.

Tests of actual role behavior use their own full scripts or the mock wire, not this adapter.
"""
from ballagent.agent import Decision
from ballagent.composer import Draft


def scripted(fn):
    async def roles(role,prompt,data,schema,run):
        if role=='composer':return Draft(order=list(range(len(data['evidence_lines']))))
        if role=='orchestrator':
            if data['objective_status']=='supported' and not data['waiting'] and not data['plans'][-1]['revisit']:
                return Decision(action='finalize',reason='sufficient_evidence')
            return Decision(action='plan',reason='change_strategy',use_prior_subject=True)
        return await fn(role,prompt,data,schema,run)
    return roles
