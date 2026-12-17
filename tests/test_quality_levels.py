import json
import pytest
from test_workflow import app,post,rows,sign_in
from productionrunner.database import connect
from productionrunner.quality_levels import level,organization


def change(app,c,tid,value):
    sign_in(c,'admin')
    v=rows(app,'SELECT version FROM tickets WHERE id=?',(tid,))[0][0]
    return post(c,f'/tickets/{tid}/quality-control',version=v,level=value,reason='Match organization policy')


def test_organization_default_is_tenant_scoped_and_existing_jobs_are_frozen(app):
    from test_work_tracking import setup
    c,tid,code,ops=setup(app)
    sign_in(c,'operator');assert post(c,'/admin/quality-control',version=0,level='none').status_code==403
    sign_in(c,'admin');assert post(c,'/admin/quality-control',version=0,level='none').status_code==302
    assert post(c,'/admin/quality-control',version=0,level='full').status_code==409
    with connect(app.config['DATABASE']) as db:
        assert level(db,1,tid)=='full' and organization(db,2)['level']=='full'
    from test_workflow import create_ticket
    sign_in(c,'planner')
    new=create_ticket(c).location.split('/')[-1]
    with connect(app.config['DATABASE']) as db:assert level(db,1,new)=='none'


@pytest.mark.parametrize('serial',[False,True])
def test_no_qc_start_finish_pack_and_counts_without_fake_inspection(app,serial):
    from test_work_tracking import setup,act,advance,finish
    from productionrunner.quantity_reports import records
    from productionrunner.fulfillment import progress
    c,tid,code,ops=setup(app,serial)
    assert change(app,c,tid,'none').status_code==302
    sign_in(c,'operator')
    assert b'Start Job' in c.get('/work/'+code).data
    for op in ops:
        assert act(app,c,code,'start').status_code==302
        page=c.get('/work/'+code)
        assert b'Finish Job' in page.data and b'name="verification_result"' not in page.data
        advance(app,1)
        assert finish(app,c,code,op,plan_evidence='').status_code==302
    table='serial_units' if serial else 'tickets'
    assert rows(app,'SELECT state FROM '+table+' WHERE id=?',(code,))[0][0]=='accepted'
    assert not rows(app,'SELECT * FROM inspections') and not rows(app,'SELECT * FROM unit_inspections')
    assert len(rows(app,"SELECT * FROM events WHERE action='production_completed_without_qc'"))==1
    with connect(app.config['DATABASE']) as db:
        counts=records(db,1,'accepted','2000','2099')
        assert sum(x['quantity'] for x in counts)==(1 if serial else 2)
        t=db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone()
        assert progress(db,1,t)['available']==(1 if serial else 2)
    # Work route is discovered by the application URL map in case route names change.
    with app.test_request_context():
        from flask import url_for
        page=c.get(url_for('packing_work',ticket_id=tid))
    assert page.status_code==200 and b'name="packing_check_' not in page.data
    from test_fulfillment import move
    from productionrunner.job_plan import current
    with connect(app.config['DATABASE']) as db:
        plan=current(db,1,tid);plan_id=str(plan['id'] if plan else 0)
    fields={'unit_id':[code]} if serial else {'quantity':'2'}
    assert move(app,c,tid,'pack',touch_packing='yes',packing_plan_id=plan_id,**fields).status_code==302
    assert move(app,c,tid,'depart',touch_departure='yes',departure_plan_id=plan_id,**fields).status_code==302
    assert change(app,c,tid,'full').status_code==409


def test_standard_has_simple_final_pass_hold(app):
    from test_work_tracking import setup,act,advance,finish
    c,tid,code,ops=setup(app)
    assert change(app,c,tid,'standard').status_code==302
    sign_in(c,'operator')
    for op in ops:
        assert act(app,c,code,'start').status_code==302
        advance(app,1);assert finish(app,c,code,op,plan_evidence='').status_code==302
    assert rows(app,'SELECT state FROM tickets')[0][0]=='awaiting_inspection'
    sign_in(c,'inspector');page=c.get('/inspection/'+tid)
    assert b'Pass' in page.data and b'name="check_result_' not in page.data
    v=rows(app,'SELECT version FROM tickets')[0][0]
    assert post(c,f'/tickets/{tid}/inspect',version=v,result='fail',inspected_quantity='2',notes='',plan_evidence='').status_code==400
    assert post(c,f'/tickets/{tid}/inspect',version=v,result='pass',inspected_quantity='2',notes='',plan_evidence='',touch_inspection='yes').status_code==302
    assert rows(app,'SELECT state FROM tickets')[0][0]=='accepted'
    assert len(rows(app,'SELECT * FROM inspections'))==1


@pytest.mark.parametrize('qc,expected',[('none','accepted'),('standard','awaiting_inspection')])
@pytest.mark.parametrize('serial',[False,True])
def test_vendor_returns_continue_without_inspection_but_keep_custody(app,qc,expected,serial):
    from test_outside_processing import ready,act,last
    c,path,ops=ready(app,serial);tid=path.split('/')[-1]
    assert change(app,c,tid,qc).status_code==302
    sign_in(c,'operator');fields=dict(serials='S1\nS2') if serial else dict(quantity='2')
    assert act(app,c,path,ops[0],'send',**fields).status_code==302
    sid=last(app,'send')
    assert act(app,c,path,ops[0],'receive',shipment_id=sid,**fields).status_code==302
    assert rows(app,'SELECT state FROM tickets')[0][0]==expected
    assert not rows(app,'SELECT * FROM outside_inspections')
    assert len(rows(app,"SELECT * FROM events WHERE action='outside_receipt_released_without_qc'"))==(2 if serial else 1)
    assert act(app,c,path,ops[0],'receive',shipment_id=sid,**fields).status_code==409
    assert b'No returned parts' in c.get('/outside/returns').data or tid.encode() not in c.get('/outside/returns').data


def test_active_change_does_not_clear_hold_or_open_session(app):
    from test_work_tracking import setup,act
    c,tid,code,ops=setup(app)
    assert act(app,c,code,'start').status_code==302
    assert change(app,c,tid,'none').status_code==409
    assert not rows(app,"SELECT * FROM events WHERE action='job_quality_level_changed'")


def test_no_qc_partial_production_counts_actual_finished_pieces(app):
    from test_overlap import setup,ready
    from productionrunner.quantity_reports import records
    c,tid,uid,ops=setup(app)
    assert change(app,c,tid,'none').status_code==302
    sign_in(c,'operator')
    assert ready(app,c,uid,ops[0],100,verification_result='').status_code==302
    assert ready(app,c,uid,ops[1],25,verification_result='').status_code==302
    child=rows(app,'SELECT unit_id FROM production_lots WHERE parent_id=?',(uid,))[0][0]
    assert rows(app,'SELECT state FROM serial_units WHERE id=?',(child,))[0][0]=='accepted'
    with connect(app.config['DATABASE']) as db:
        assert sum(r['quantity'] for r in records(db,1,'accepted','2000','2099'))==25
    assert ready(app,c,uid,ops[1],75,verification_result='').status_code==302
    with connect(app.config['DATABASE']) as db:
        assert sum(r['quantity'] for r in records(db,1,'accepted','2000','2099'))==100
    assert not rows(app,'SELECT * FROM unit_inspections')


def test_explicit_change_releases_waiting_job_without_fabricating_inspection(app):
    from test_inspection_policy import waiting
    c,tid=waiting(app)
    assert change(app,c,tid,'none').status_code==302
    assert rows(app,'SELECT state FROM tickets WHERE id=?',(tid,))[0][0]=='accepted'
    assert not rows(app,'SELECT * FROM inspections')
    assert len(rows(app,"SELECT * FROM events WHERE action='production_completed_without_qc'"))==1


@pytest.mark.skipif(__import__('os').environ.get('PR_BROWSER_TESTS')!='1',reason='Opt-in browser suite')
def test_no_qc_tablet_start_finish_and_pack(app):
    import subprocess
    from threading import Thread
    from werkzeug.serving import make_server
    from test_work_tracking import setup
    c,tid,code,ops=setup(app)
    assert change(app,c,tid,'none').status_code==302
    sign_in(c,'operator')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        r=subprocess.run(['node','tests/browser/quality-levels.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,work='/work/'+code)),capture_output=True,text=True,timeout=90)
        assert r.returncode==0,r.stdout+r.stderr
        assert rows(app,"SELECT quantity FROM fulfillment_records WHERE kind='pack'")[0][0]==2
        assert not rows(app,'SELECT * FROM inspections')
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


@pytest.mark.parametrize('qc',['standard','none'])
def test_rework_still_requires_documented_inspection_in_simple_modes(app,qc):
    from test_overlap import setup,ready
    from test_lots import action,tv
    from test_production_controls import authorize,repair,reinspect
    c,tid,uid,ops=setup(app)
    assert change(app,c,tid,qc).status_code==302
    sign_in(c,'operator')
    assert action(app,c,uid,'hold').status_code==302
    sign_in(c,'admin')
    r=authorize(c,'/tickets/'+tid,version=tv(app,tid),unit_id=uid)
    assert r.status_code==302,r.data
    sign_in(c,'operator');assert repair(c,r.location).status_code==302
    sign_in(c,'inspector');assert reinspect(c,r.location).status_code==302
    assert rows(app,'SELECT state FROM serial_units WHERE id=?',(uid,))[0][0]=='in_progress'
