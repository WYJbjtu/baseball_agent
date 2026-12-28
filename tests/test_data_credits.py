from ballagent import answer, credits, product_composer
from ballagent.runtime import Run


def test_admitted_sources_control_portable_credit_even_after_reuse():
    run = Run()
    run.tables = {'t0': {'source':'parquet','version':{'retrosheet':True}},
                  't1': {'source':'python','version':{'packaged_retrosheet':True, 'retained_from':'previous:t1'}},
                  't2': {'source':'parquet','version':{}}}
    for ref, expected in [('t2', []), ('t1', ['retrosheet']), ('t0', ['retrosheet','register'])]:
        run.assessment = answer.Assessed(['a'], [], [ref], [], table_lines=((ref,1),))
        text = answer.finish(run, 'Finding.\n\nEvidence:\n[1] A.', 'assessed', 'composer')
        assert list(credits.delivered(run)) == expected
        for key, notice in credits.NOTICES.items():
            assert text.count(notice) == int(key in expected)
        assert text.endswith('\n\nEvidence:\n[1] A.')


def test_identity_use_and_checkpoint_tables_remain_credited():
    run = Run()
    run.event('register_identity')
    text = answer.finish(run, 'An identity', 'explicit_scope', 'native observation')
    assert credits.RETROSHEET not in text
    assert 'https://github.com/chadwickbureau/register ' in text and text.endswith('licenses/by/1-0/')
    run.memory = {'native_tables': {'t2': {'source':'Retrosheet'}}}
    answer.finish(run, 'Result', 'deadline', 'assessed fallback')
    assert credits.delivered(run) == credits.NOTICES


def test_remove_only_standalone_model_echoes_before_link_cleanup():
    source = 'Retrosheet appearances do not establish defensive value [1].'
    linked = credits.RETROSHEET.replace('www.retrosheet.org','[www.retrosheet.org](https://www.retrosheet.org/)')
    for notice in [credits.RETROSHEET, linked, credits.REGISTER, credits.NOTICES['register']]:
        assert product_composer.render(source+'\n\n**'+notice+'**', {'1'}) == source
    assert product_composer.render('See the Chadwick Baseball Bureau Persons Register.', set()).endswith('Register.')


def test_revisions_carry_credits_even_if_only_prior_names_are_reused(monkeypatch):
    from ballagent import continuity
    run = Run()
    run.context.focus_question = 'Adjust the order'
    run.context.prior_lineup = {'entry_request':'revised'}
    slots = [{'player':4123,'name':'Sample Hitter'}]
    original = dict(analytical_focus={'request':'first'},
                    decision=dict(ordered_selection={'slots':slots},cited=['t0']),
                    native_tables={'t0':{'version':{'retrosheet':True}}})
    revision = dict(analytical_focus={'request':'revised'},
                    decision=dict(ordered_selection={'slots':slots},cited=[],order_basis='first'))
    monkeypatch.setattr(continuity,'admitted_decisions',lambda _: [original,revision])
    assert credits.for_answer(run,'Start Sample Hitter.') == credits.NOTICES
    assert not credits.for_answer(run,'Unrelated principle.')
    monkeypatch.setattr(continuity,'admitted_decisions',lambda _: [])
    assert not credits.for_answer(run,'Start Sample Hitter.')
