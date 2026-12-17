import pytest
from test_workflow import app,sign_in,post,rows
from test_outside_processing import ready,act,last
from test_dispatch import version


def returned(app,serial=False,quantity='2'):
    c,path,ops=ready(app,serial)
    fields=dict(serials='S1\nS2') if serial else dict(quantity=quantity)
    assert act(app,c,path,ops[0],'send',**fields).status_code==302
    assert act(app,c,path,ops[0],'receive',shipment_id=last(app,'send'),**fields).status_code==302
    return c,path,ops[0],last(app,'receive')


def review(app,c,path,op,rid,**kw):
    data=dict(version=version(app,path),receipt_id=rid,touch_return='yes',plan_evidence='',result='pass',return_check='checks_passed')|kw
    return post(c,path+f"/outside/{op['id']}/inspect",**data)


def test_touch_acceptance_inbox_and_resume_without_typing(app):
    c,path,op,rid=returned(app)
    assert b'awaiting inspection approval' in c.get('/today').data
    assert b'Review returned parts' in c.get('/outside/returns').data
    assert b'Inspector role' in c.get('/outside/returns').data
    sign_in(c,'inspector')
    page=c.get(path+'/outside').data
    assert page.index(b'Accept returned parts')<page.index(b'Vendor shipments, receiving')
    assert review(app,c,path,op,rid).status_code==302
    page=c.get(path+'/outside').data
    assert b'Continue job' in page and b'Accept returned parts' not in page
    assert b'No returned parts' in c.get('/outside/returns').data
    assert rows(app,'SELECT state FROM tickets')[0][0]=='awaiting_inspection'
    assert 'checks passed' in rows(app,'SELECT notes FROM outside_inspections')[0][0]
    assert not rows(app,'SELECT * FROM inspections')  # Still requires final inspection.
    assert review(app,c,path,op,rid).status_code==409


def test_return_hold_reinspection_and_measurements(app):
    c,path,op,rid=returned(app);sign_in(c,'inspector')
    assert review(app,c,path,op,rid,return_check='measurements').status_code==400
    assert review(app,c,path,op,rid,return_check='damage').status_code==400
    assert review(app,c,path,op,rid,result='fail',return_check='finish').status_code==302
    assert rows(app,'SELECT completed_by FROM operations')[0][0] is None
    assert b'On hold' in c.get('/outside/returns').data
    assert review(app,c,path,op,rid,return_check='recorded',plan_evidence='Check sheet Q-17, signed').status_code==302
    assert len(rows(app,'SELECT * FROM outside_inspections'))==2
    assert 'Q-17' in rows(app,'SELECT notes FROM outside_inspections ORDER BY id DESC')[0][0]


def test_independence_permissions_versions_and_tenant_scope(app):
    c,path,op,rid=returned(app)
    assert review(app,c,path,op,rid).status_code==403
    runner=app.test_cli_runner()
    assert runner.invoke(args=['set-membership','planner','--tenant','alpha','--roles','planner,inspector']).exit_code==0
    sign_in(c,'planner')
    assert b'A different inspector' in c.get(path+'/outside').data
    assert b'Accept returned parts' not in c.get(path+'/outside').data
    assert review(app,c,path,op,rid).status_code==403
    sign_in(c,'inspector')
    assert review(app,c,path,op,rid,version='-1').status_code==409
    assert not rows(app,'SELECT * FROM outside_inspections')
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','inspector','--tenant','beta','--roles','inspector']).exit_code==0
    sign_in(c,'inspector',tenant='beta')
    assert b'No returned parts' in c.get('/outside/returns').data
    assert c.get(path+'/outside').status_code==404
    assert review(app,c,path,op,rid).status_code==404


def test_serial_returns_advance_only_accepted_travelers(app):
    c,path,ops=ready(app,True);op=ops[0]
    assert act(app,c,path,op,'send',serials='S1\nS2').status_code==302
    assert act(app,c,path,op,'receive',shipment_id=last(app,'send'),serials='S1').status_code==302
    rid=last(app,'receive');sign_in(c,'inspector')
    assert review(app,c,path,op,rid).status_code==302
    assert len(rows(app,'SELECT * FROM unit_completions'))==1
    assert b'Continue S1' in c.get(path+'/outside').data
    assert b'Continue S2' not in c.get(path+'/outside').data


def test_return_acceptance_exposes_next_internal_operation(app):
    from test_outside_processing import setup,plan
    from test_dispatch import assign,release
    c,path,ops=setup(app,route='Coat | Coat\nBend | Form bends')
    assert plan(app,c,path,ops[0]).status_code==302
    assert assign(app,c,path,ops[1],1).status_code==302
    assert release(app,c,path).status_code==302
    assert act(app,c,path,ops[0],'send',quantity='2').status_code==302
    assert act(app,c,path,ops[0],'receive',shipment_id=last(app,'send'),quantity='2').status_code==302
    sign_in(c,'inspector');assert review(app,c,path,ops[0],last(app,'receive')).status_code==302
    assert rows(app,'SELECT state FROM tickets')[0][0]=='in_progress'
    sign_in(c,'operator')
    screen=c.get('/shop-floor/work/'+path.split('/')[-1],follow_redirects=True)
    assert screen.status_code==200 and b'Start' in screen.data and b'Bend' in screen.data


def test_required_measured_return_cannot_use_checks_only(app):
    from test_outside_processing import setup,plan
    from test_dispatch import release
    c,path,ops=setup(app,route='Coat | Coat');op=ops[0]
    assert plan(app,c,path,op,inspection_requirements='Record measured coating thickness.').status_code==302
    assert release(app,c,path).status_code==302
    assert act(app,c,path,op,'send',quantity='2').status_code==302
    assert act(app,c,path,op,'receive',shipment_id=last(app,'send'),quantity='2').status_code==302
    sign_in(c,'inspector');rid=last(app,'receive')
    assert review(app,c,path,op,rid).status_code==400
    assert review(app,c,path,op,rid,return_check='measurements',plan_evidence='Both 0.10 mm, gauge G-4').status_code==302


def test_at_vendor_receiving_queue_partial_and_complete(app):
    c,path,ops=ready(app)
    assert b'No parts are currently at vendors' in c.get('/outside/returns').data
    assert act(app,c,path,ops[0],'send',quantity='2').status_code==302
    sid=last(app,'send')
    page=c.get('/outside/returns').data
    assert b'2 pieces at Coating Shop' in page and b'PO-12' in page
    assert b'Receive parts' in page and b'name="quantity" value="2"' in page
    result=act(app,c,path,ops[0],'receive',shipment_id=sid,quantity='1',return_to='outside_returns')
    assert result.location.endswith('/outside/returns')
    page=c.get('/outside/returns').data
    assert b'1 pieces at Coating Shop' in page and b'Review returned parts' in page
    assert act(app,c,path,ops[0],'receive',shipment_id=sid,quantity='2').status_code==409
    assert act(app,c,path,ops[0],'receive',shipment_id=sid,quantity='1').status_code==302
    assert b'No parts are currently at vendors' in c.get('/outside/returns').data


def test_at_vendor_serial_selection_and_permissions(app):
    c,path,ops=ready(app,serial=True)
    assert act(app,c,path,ops[0],'send',serials='S1\nS2').status_code==302
    sid=last(app,'send')
    page=c.get('/outside/returns').data
    assert b'name="return_serial" value="S1"' in page
    assert act(app,c,path,ops[0],'receive',shipment_id=sid,return_serial='S1',return_to='outside_returns').status_code==302
    page=c.get('/outside/returns').data
    assert b'name="return_serial" value="S1"' not in page
    assert b'name="return_serial" value="S2"' in page
    sign_in(c,'inspector')
    assert b'<summary>Receive parts</summary>' not in c.get('/outside/returns').data
    assert act(app,c,path,ops[0],'receive',shipment_id=sid,return_serial='S2').status_code==403
