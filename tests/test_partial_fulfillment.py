from test_workflow import app, post, rows, sign_in, prepared
from test_lots import setup, tv, uv, qty, complete, accept, move, stats, action
from test_overlap import ready
from productionrunner.database import connect
from productionrunner.quantity_reports import records


def enable(app,c,tid):
    return post(c,f'/tickets/{tid}/allow-partials',version=tv(app,tid))


def test_enable_after_started_lot_partial_produce_inspect_pack_ship(app):
    c,tid,units,ops=setup(app,size=100,total=100)
    uid=units[0]['id'];sign_in(c,'operator')
    assert complete(app,c,uid,ops[0]).status_code==302
    assert enable(app,c,tid).status_code==403
    sign_in(c,'planner');assert enable(app,c,tid).status_code==302
    sign_in(c,'operator')
    assert ready(app,c,uid,ops[1],40).status_code==302
    child=rows(app,'SELECT unit_id FROM production_lots WHERE parent_id=?',(uid,))[0][0]
    assert qty(app,uid)==60 and qty(app,child)==40
    assert move(app,c,tid,child,'pack').status_code==409
    sign_in(c,'inspector')
    assert post(c,f'/units/{child}/inspect',version=uv(app,child),result='pass',notes='Verified',inspected_quantity='40').status_code==302
    sign_in(c,'operator')
    assert move(app,c,tid,child,'pack').status_code==302
    assert move(app,c,tid,child,'depart').status_code==302
    state=stats(app,tid)
    assert state['departed']==40 and state['remaining']==60 and not state['closed']
    assert move(app,c,tid,child,'depart').status_code==409
    with connect(app.config['DATABASE']) as db:
        results=records(db,1,'operations','2000','2100')
    assert sum(r['quantity'] for r in results if r['operation']==ops[0]['name'])==100
    assert sum(r['quantity'] for r in results if r['operation']==ops[1]['name'])==40


def test_started_batch_preserves_completions_and_stopped_work(app):
    from test_work_tracking import setup as timed,act,finish,advance
    c,tid,code,ops=timed(app)
    assert act(app,c,code,'start').status_code==302
    advance(app,5)
    sign_in(c,'planner');assert enable(app,c,tid).status_code==409
    assert not rows(app,'SELECT * FROM production_lots')
    sign_in(c,'operator');assert finish(app,c,code,ops[0]).status_code==302
    original=dict(rows(app,'SELECT * FROM operations WHERE id=?',(ops[0]['id'],))[0])
    # A second operator worked on the remaining step without completing it.
    assert act(app,c,code,'start').status_code==302
    advance(app,2);assert act(app,c,code,'stop').status_code==302
    sign_in(c,'planner');assert enable(app,c,tid).status_code==302
    uid=rows(app,'SELECT id FROM active_serial_units')[0][0]
    completion=rows(app,'SELECT * FROM unit_completions')[0]
    assert completion['actor_id']==original['completed_by'] and completion['completed_at']==original['completed_at']
    assert dict(rows(app,'SELECT * FROM operations WHERE id=?',(ops[0]['id'],))[0])==original
    assert len(rows(app,'SELECT * FROM work_sessions'))==2
    from productionrunner.inspection_policy import contributors
    with connect(app.config['DATABASE']) as db:
        assert any(x['username']=='operator' for x in contributors(db,1,tid,uid))
        assert sum(r['quantity'] for r in records(db,1,'operations','2000','2100'))==2
    assert enable(app,c,tid).status_code==302
    assert len(rows(app,'SELECT * FROM production_lots'))==1


def test_accepted_unpacked_lot_split_keeps_inspection_and_totals(app):
    c,tid,units,ops=setup(app,size=100,total=100);uid=units[0]['id']
    accept(app,c,uid,ops)
    sign_in(c,'planner');assert enable(app,c,tid).status_code==302
    original=dict(rows(app,'SELECT * FROM unit_inspections')[0])
    assert action(app,c,uid,'split',quantity='30').status_code==302
    child=rows(app,'SELECT unit_id FROM production_lots WHERE parent_id=?',(uid,))[0][0]
    inherited=rows(app,'SELECT * FROM unit_inspections WHERE unit_id=?',(child,))[0]
    assert inherited['inspector_id']==original['inspector_id'] and inherited['created_at']==original['created_at']
    with connect(app.config['DATABASE']) as db:
        assert sum(r['quantity'] for r in records(db,1,'accepted','2000','2100'))==100
    sign_in(c,'operator');assert move(app,c,tid,child,'pack').status_code==302
    assert action(app,c,child,'split',quantity='10').status_code==409
    assert move(app,c,tid,child,'depart').status_code==302
    assert stats(app,tid)['remaining']==70


def test_partials_stale_version_and_tenant_access(app):
    c,path=prepared(app);tid=path.split('/')[-1]
    assert post(c,path+'/allow-partials',version='999').status_code==409
    assert not rows(app,'SELECT * FROM production_lots')
    runner=app.test_cli_runner();assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner']).exit_code==0
    sign_in(c,'planner',tenant='beta');assert enable(app,c,tid).status_code==404
