import json
from test_workflow import app,post,rows,sign_in
from test_request_job_plan import setup as plan_setup,payload
from test_intake import receive,decision,convert
from test_lots import uv,tv,qty
from test_work_tracking import act


def setup(app):
    c,plan=plan_setup(app);plan['overlap']=True;plan['steps'][0]['first_piece']=False
    rid=receive(c,quantity='100',**payload(plan)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    r=convert(app,c,rid,tracking='batch');assert r.status_code==302
    tid=r.location.split('/')[-1]
    assert post(c,f'/tickets/{tid}/release',version=tv(app,tid),reason='Reviewed requirements',plan_review='yes').status_code==302
    units=rows(app,'SELECT * FROM serial_units');assert len(units)==1
    uid=units[0]['id'];assert qty(app,uid)==100
    assert json.loads(rows(app,'SELECT data FROM job_plans')[0][0])['overlap']
    sign_in(c,'operator')
    return c,tid,uid,rows(app,'SELECT * FROM operations ORDER BY sequence')


def ready(app,c,uid,op,amount,**kw):
    return post(c,f'/units/{uid}/pieces-ready',**(dict(version=uv(app,uid),operation_id=str(op['id']),completed_quantity=str(amount),confirm='yes',verification_result='checks_passed')|kw))


def test_overlap_handoff_preserves_remaining_session_and_inspection(app):
    c,tid,uid,ops=setup(app)
    assert act(app,c,uid,'start',mode='machine').status_code==302
    page=c.get('/work/'+uid);assert page.status_code==200 and b'confirm pieces ready' in page.data
    old=uv(app,uid)
    r=ready(app,c,uid,ops[0],40);assert r.status_code==302,r.data
    child=rows(app,'SELECT unit_id FROM production_lots WHERE parent_id=?',(uid,))[0][0]
    assert (qty(app,uid),qty(app,child))==(60,40)
    from productionrunner.database import connect
    from productionrunner.station_queue import travelers
    with connect(app.config['DATABASE']) as db:
        station=db.execute('SELECT station_id FROM operation_assignments WHERE operation_id=?',(ops[1]['id'],)).fetchone()[0]
        queue=travelers(db,1,station)
        assert any(r['unit_id']==child and r['quantity']==40 and r['status']=='ready' for r in queue)
        assert any(r['unit_id']==uid and r['quantity']==60 and r['status']=='upcoming' for r in queue)
    assert ready(app,c,uid,ops[0],40,version=old).status_code==409
    assert not rows(app,"SELECT * FROM work_events WHERE action='finish'")
    assert not rows(app,'SELECT * FROM unit_completions WHERE unit_id=?',(uid,))
    assert ready(app,c,child,ops[1],41).status_code==400
    assert act(app,c,child,'start',mode='production').status_code==302
    assert ready(app,c,child,ops[1],40).status_code==302
    assert rows(app,'SELECT state FROM serial_units WHERE id=?',(child,))[0][0]=='awaiting_inspection'
    assert post(c,f'/units/{child}/inspect',version=uv(app,child),result='pass',notes='Own work',inspected_quantity='40').status_code==403
    assert ready(app,c,uid,ops[0],60).status_code==302
    assert len(rows(app,"SELECT * FROM work_events WHERE action='finish'"))==2
    assert sum(r[0] for r in rows(app,'SELECT quantity FROM production_lots'))==100
    assert rows(app,'SELECT SUM(l.quantity) FROM unit_completions c JOIN production_lots l ON l.unit_id=c.unit_id WHERE c.operation_id=?',(ops[0]['id'],))[0][0]==100


def test_overlap_rejects_wrong_step_missing_confirmation_paused_and_bad_evidence(app):
    c,tid,uid,ops=setup(app)
    assert ready(app,c,uid,ops[1],20).status_code==409
    assert ready(app,c,uid,ops[0],20,confirm='').status_code==400
    assert ready(app,c,uid,ops[0],20,verification_result='').status_code==400
    assert len(rows(app,'SELECT * FROM production_lots'))==1
    assert act(app,c,uid,'start').status_code==302
    assert act(app,c,uid,'pause').status_code==302
    assert ready(app,c,uid,ops[0],20).status_code==409
    sign_in(c,'viewer');assert ready(app,c,uid,ops[0],20).status_code==403


def test_template_retains_overlap_and_downstream_split_preserves_upstream_quantity(app):
    from test_plan_templates import publish
    from test_intake import rv
    c,tid,uid,ops=setup(app)
    sign_in(c,'planner')
    rid=rows(app,'SELECT id FROM intake_requests')[0][0]
    assert publish(app,c,rid).status_code==302
    template=c.get('/parts/'+str(rows(app,'SELECT part_id FROM intake_requests')[0][0])+'/plan-template').json['template']
    assert template['plan']['overlap'] is True
    sign_in(c,'operator')
    assert ready(app,c,uid,ops[0],100).status_code==302
    assert ready(app,c,uid,ops[1],25).status_code==302
    assert rows(app,'SELECT SUM(l.quantity) FROM unit_completions c JOIN production_lots l ON l.unit_id=c.unit_id WHERE c.operation_id=?',(ops[0]['id'],))[0][0]==100
    assert rows(app,'SELECT SUM(l.quantity) FROM unit_completions c JOIN production_lots l ON l.unit_id=c.unit_id WHERE c.operation_id=?',(ops[1]['id'],))[0][0]==25
