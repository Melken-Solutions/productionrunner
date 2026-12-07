import pytest
from test_workflow import app,post,sign_in,rows
from test_inspection_policy import waiting,enable,fields


@pytest.mark.parametrize('result',['pass','fail'])
def test_inspection_returns_to_saved_outcome_with_visible_drawing(app,result):
    c,tid=waiting(app);enable(app,c)
    page=c.get('/inspection/'+tid)
    assert page.status_code==200 and b'aria-label="Job documents"' in page.data
    assert b'<summary>View drawing' not in page.data
    data=fields(app,c,tid)
    if result=='fail':
        data['check_result'][0]='fail';data.update(result='fail',failure_reason='Surface damage or finish')
    r=post(c,f'/tickets/{tid}/inspect',**data)
    assert r.location=='/inspection/'+tid
    before=len(rows(app,'SELECT * FROM inspections'))
    for _ in range(2):
        page=c.get(r.location)
        assert b'aria-label="Recorded inspection"' in page.data
        assert (b'Open packing' in page.data)==(result=='pass')
        assert b'This traveler is not awaiting inspection' not in page.data
    assert len(rows(app,'SELECT * FROM inspections'))==before
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','operator','--tenant','beta','--roles','operator'])
    sign_in(c,'operator',tenant='beta');assert c.get(r.location).status_code==404


def test_lot_inspector_receipt_does_not_grant_packing_role(app):
    from test_lots import setup,complete,uv
    from productionrunner.inspection_policy import assessment,checks
    from productionrunner.database import connect
    c,tid,units,ops=setup(app,total=2,size=2);uid=units[0]['id']
    sign_in(c,'operator')
    for op in ops:assert complete(app,c,uid,op).status_code==302
    sign_in(c,'inspector')
    with c.session_transaction() as session:user=session['user_id']
    with connect(app.config['DATABASE']) as db:
        a=assessment(db,1,tid,user,uid);count=len(checks(db,1,tid))
    r=post(c,f'/units/{uid}/inspect',version=uv(app,uid),touch_inspection='yes',inspection_policy_version=f"{a['version']}:{a['requirement_version']}:{a['plan_id']}",check_result=['pass']*count,inspected_quantity='2',result='pass')
    assert r.location=='/inspection/'+uid
    page=c.get(r.location)
    assert page.status_code==200 and b'Inspection accepted' in page.data
    assert b'Open packing' not in page.data
