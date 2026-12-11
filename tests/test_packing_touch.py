import json
from test_workflow import app,post,sign_in,rows
from test_fulfillment import accepted,version,checkpoint
from productionrunner.database import connect
from productionrunner.fulfillment import packing_checks


def fields(app,tid):
    with connect(app.config['DATABASE']) as c:plan,checks=packing_checks(c,1,tid)
    return dict(version=version(app,tid),touch_packing='yes',packing_plan_id=str(plan['id'] if plan else 0),quantity='1',confirm='yes',**{f'packing_check_{i}':'pass' for i in range(len(checks))})


def test_pack_without_typing_records_checks_quantity_actor(app):
    c,tid=accepted(app);assert c.get('/packing/'+tid).status_code==200
    data=fields(app,tid)
    assert post(c,f'/tickets/{tid}/delivery/pack',**(data|{'packing_check_0':'fail'})).status_code==400
    assert not rows(app,'SELECT * FROM fulfillment_records')
    response=post(c,f'/tickets/{tid}/delivery/pack',**data)
    assert response.status_code==302 and ('/tickets/'+tid+'/delivery/records/') in response.location
    record=rows(app,'SELECT * FROM fulfillment_records')[0]
    assert record['quantity']==1 and record['actor_id'] and record['notes']
    audit=json.loads(rows(app,"SELECT detail FROM events WHERE action='packing_checks_recorded'")[0][0])
    assert len(audit['checks'])>=4 and audit['notes']==''
    assert post(c,f'/tickets/{tid}/delivery/pack',**data).status_code==409
    assert len(rows(app,'SELECT * FROM fulfillment_records'))==1


def test_touch_packing_keeps_checkpoint_and_quantity_guards(app):
    c,tid=accepted(app);data=fields(app,tid)
    assert post(c,f'/tickets/{tid}/delivery/pack',**(data|dict(quantity='999'))).status_code==409
    assert post(c,f'/tickets/{tid}/delivery/pack',**(data|dict(packing_plan_id='999'))).status_code==409
    sign_in(c,'planner');assert checkpoint(app,c,tid).status_code==302
    sign_in(c,'operator')
    assert post(c,f'/tickets/{tid}/delivery/pack',**fields(app,tid)).status_code==409
    assert not rows(app,"SELECT * FROM events WHERE action='packing_checks_recorded'")
    assert not rows(app,'SELECT * FROM fulfillment_records')


def test_touch_packing_records_saved_job_plan_evidence(app):
    from test_inspection_policy import waiting,enable,fields as inspection_fields
    c,tid=waiting(app);enable(app,c)
    assert post(c,f'/tickets/{tid}/inspect',**inspection_fields(app,c,tid)).status_code==302
    assert post(c,f'/tickets/{tid}/delivery/pack',**fields(app,tid)).status_code==302
    events=[json.loads(r['detail']) for r in rows(app,"SELECT detail FROM events WHERE action='job_plan_check_recorded'") if r['detail'].startswith('{')]
    packed=[e for e in events if e['step']=='packing']
    assert len(packed)==1 and packed[0]['criteria']=='Verify packing'
    assert json.loads(packed[0]['evidence'])['checks'][-1]['check']=='Verify packing'


def test_bulk_ready_control_and_operation_dropdown(app):
    c,tid=accepted(app)
    assert b'data-mark-ready' in c.get('/packing/'+tid).data
    from flask import render_template
    with app.test_request_context('/'):
        # The shared operation partial must use a choice even outside touch pages.
        html=app.jinja_env.get_template('plan_evidence.html').render(ticket={'id':'test'},plan_key=1,job_plan=lambda t:dict(data=dict(operations={'1':dict(criteria='Verify packaging',station_name='Packing')})))
        assert 'name="verification_result"' in html
        assert 'name="plan_evidence" required' not in html
