import json
import pytest
from test_workflow import app,post,rows,sign_in
from test_inventory import enable,state
from productionrunner.database import connect


def destinations(app,c):
    sign_in(c,'admin')
    for name in ('FLM Local Stock','Plano'):
        assert post(c,'/admin/shipping',action='destination',name=name,address='Warehouse address',reason='Test setup').status_code==302
    ids=[r[0] for r in rows(app,'SELECT id FROM shipping_destinations ORDER BY id')]
    assert post(c,'/admin/local-stock-destination',destination_id=str(ids[0])).status_code==302
    return ids


def test_request_destination_is_explicit_and_snapshotted(app):
    from test_intake import receive,decision,convert
    from test_parts import add_part
    from productionrunner.local_stock import request_choice,job
    c=app.test_client();ids=destinations(app,c)
    sign_in(c,'planner');add_part(c)
    assert receive(c,delivery_destination_id=str(ids[0]),destination='').status_code==409
    assert enable(app).status_code==302
    response=receive(c,delivery_destination_id=str(ids[0]),destination='')
    assert response.status_code==302,response.data
    rid=response.location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    converted=convert(app,c,rid);assert converted.status_code==302,converted.data
    tid=converted.location.split('/')[-1]
    with connect(app.config['DATABASE']) as db:
        assert request_choice(db,1,rid)['local']
        assert job(db,1,tid)['name']=='FLM Local Stock'
    assert not state(app)['rows']  # Planning never creates physical pieces.
    sign_in(c,'admin');assert post(c,'/admin/local-stock-destination',destination_id=str(ids[1])).status_code==302
    with connect(app.config['DATABASE']) as db:assert job(db,1,tid)['name']=='FLM Local Stock'
    sign_in(c,'planner');assert post(c,'/admin/local-stock-destination',destination_id=str(ids[0])).status_code==403
    assert receive(c,delivery_destination_id='99999').status_code==400


@pytest.mark.parametrize('qc',['none','full'])
@pytest.mark.parametrize('serial',[False,True])
@pytest.mark.parametrize('local',[False,True])
def test_completed_stock_is_available_without_shipping(app,qc,serial,local,monkeypatch):
    from test_work_tracking import setup,act,advance,finish,v
    from test_quality_levels import change
    from productionrunner.local_stock import receive
    from productionrunner.fulfillment import progress
    assert enable(app).status_code==302
    from productionrunner import local_stock
    monkeypatch.setattr(local_stock,'request_choice',lambda *args:dict(local=local,name='FLM' if local else 'Plano',destination_id=1))
    c,tid,code,ops=setup(app,serial)
    sign_in(c,'admin')
    assert change(app,c,tid,qc).status_code==302
    sign_in(c,'operator')
    for op in ops:
        assert act(app,c,code,'start').status_code==302
        advance(app,1);r=finish(app,c,code,op);assert r.status_code==302,r.data
    if qc=='full':
        assert not state(app)['rows']
        sign_in(c,'inspector')
        r=post(c,('/units/' if serial else '/tickets/')+code+'/inspect',version=v(app,code),result='pass',notes='Accepted')
        assert r.status_code==302,r.data
    sign_in(c,'operator')
    for path in ('/work/'+code, '/shop-floor/work/'+code, ('/units/' if serial else '/tickets/')+code):
        page=c.get(path,follow_redirects=True)
        assert page.status_code==200
        assert (b'Put away on shelf' in page.data)==local, path
        assert (b'Pack job' in page.data)==(not local), path
    if qc=='full':
        page=c.get('/inspection/'+code)
        assert (b'Open packing' in page.data)==(not local)
        assert (b'Put away on shelf' in page.data)==local
    amount=1 if serial else 2
    b=state(app)['rows'][0]
    assert (b['on_hand'],b['reserved'],b['available'])==(amount,0 if local else amount,amount if local else 0)
    assert not rows(app,'SELECT * FROM fulfillment_records')
    if local:
        with connect(app.config['DATABASE']) as db:
            receive(db,1,tid,1,'2030-01-02',code if serial else None)
            p=progress(db,1,db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone())
            assert p['stored']==amount and p['departed']==0
            assert p['closed']==(not serial)
        assert len(rows(app,"SELECT * FROM auth_events WHERE action='inventory_released'"))==1


def test_warehouse_classification_and_request_validation(app):
 from test_intake import receive
 from productionrunner.local_stock import destination_types
 c=app.test_client();ids=destinations(app,c)
 assert post(c,'/admin/destination-type',destination_id=str(ids[1]),kind='warehouse').status_code==302
 assert post(c,'/admin/destination-type',destination_id=str(ids[0]),kind='customer').status_code==409
 assert post(c,'/admin/destination-type',destination_id='99999',kind='warehouse').status_code==404
 assert post(c,'/admin/shipping',action='destination',name='Customer A',address='Customer address',reason='Setup',destination_kind='customer').status_code==302
 customer=rows(app,"SELECT id FROM shipping_destinations WHERE name='Customer A'")[0][0]
 with connect(app.config['DATABASE']) as db:
  assert destination_types(db,1)[ids[1]]=='warehouse'
  assert destination_types(db,2)=={}
 sign_in(c,'planner')
 assert post(c,'/admin/destination-type',destination_id=str(ids[1]),kind='customer').status_code==403
 assert receive(c,delivery_kind='warehouse',delivery_destination_id='').status_code==400
 assert receive(c,delivery_kind='warehouse',delivery_destination_id=str(customer)).status_code==400
 assert receive(c,delivery_kind='warehouse',delivery_destination_id=str(ids[1]),destination='').status_code==302
 assert receive(c,source='smartsheet',delivery_kind='customer',delivery_destination_id='',destination='New recipient').status_code==302


def test_browser_delivery_type_follows_source(app):
 import os,subprocess
 if os.environ.get('PR_BROWSER_TESTS')!='1':pytest.skip('Opt-in browser test')
 from threading import Thread
 from werkzeug.serving import make_server
 c=app.test_client();ids=destinations(app,c)
 assert post(c,'/admin/destination-type',destination_id=str(ids[1]),kind='warehouse').status_code==302
 assert post(c,'/admin/erp',action='source_defaults',version='0',delivery_erp='warehouse',delivery_smartsheet='customer',reason='Organization delivery defaults').status_code==302
 sign_in(c,'planner')
 server=make_server('127.0.0.1',0,app,threaded=True);worker=Thread(target=server.serve_forever,daemon=True);worker.start()
 try:
  r=subprocess.run(['node','tests/browser/delivery-types.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,warehouse=ids[1])),capture_output=True,text=True,timeout=60)
  assert r.returncode==0,r.stdout+r.stderr
 finally:server.shutdown();worker.join(timeout=5);server.server_close()


@pytest.mark.parametrize('local',[True,False])
def test_local_stock_plan_needs_no_packing_or_shipping(app,local):
 from test_request_job_plan import setup,payload
 from test_intake import receive,decision,convert
 from productionrunner.release_readiness import ticket_checks
 c,plan=setup(app);ids=destinations(app,c);assert enable(app).status_code==302
 for stage in ('packing','shipping'):plan[stage]=dict(station_id=0,criteria='')
 sign_in(c,'planner')
 r=receive(c,delivery_destination_id=str(ids[0 if local else 1]),**payload(plan))
 assert r.status_code==302,r.data
 rid=r.location.split('/')[-1]
 r=decision(app,c,rid)
 assert r.status_code==(302 if local else 409),r.data
 if not local:return
 r=convert(app,c,rid);assert r.status_code==302,r.data
 tid=r.location.split('/')[-1]
 for path in (f'/tickets/{tid}',f'/tickets/{tid}/plan'):
  page=c.get(path);assert page.status_code==200,page.data
  assert b'name="packing_station"' not in page.data
  assert b'Pack with related jobs' not in page.data
  assert b'Packing, ERP checkpoints' not in page.data
 with app.test_request_context(),connect(app.config['DATABASE']) as db:
  checks=ticket_checks(db,1,db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone())
  assert not any(x['label'].startswith(('Packing station','Shipping station')) for x in checks)


def test_request_keeps_history_but_workspace_uses_stock_destination(app,monkeypatch):
 from test_work_tracking import setup
 from test_job_workspace import view
 from productionrunner.local_stock import destinations
 from productionrunner import local_stock
 assert enable(app).status_code==302
 monkeypatch.setattr(local_stock,'request_choice',lambda *args:dict(destination_id=12,local=True,name='FLM'))
 c,tid,code,ops=setup(app)
 with connect(app.config['DATABASE']) as db:
  original=db.execute('SELECT destination FROM intake_requests WHERE tenant_id=1 AND ticket_id=?',(tid,)).fetchone()[0]
  assert destinations(db,1)[tid]['name']=='FLM'
  assert tid not in destinations(db,2)
 assert view(app,tid)['source']['destination']=='FLM · Local Stock'
 with connect(app.config['DATABASE']) as db:
  assert db.execute('SELECT destination FROM intake_requests WHERE tenant_id=1 AND ticket_id=?',(tid,)).fetchone()[0]==original


def test_shelf_lot_handoff_and_progress(app,monkeypatch):
    from test_lots import setup,accept
    from productionrunner import local_stock
    assert enable(app).status_code==302
    monkeypatch.setattr(local_stock,'request_choice',lambda *args:dict(local=True,name='FLM',destination_id=1))
    c,tid,units,ops=setup(app,total=100)
    accept(app,c,units[0]['id'],ops)
    sign_in(c,'planner')
    printed=c.get('/units/'+units[0]['id']+'/traveler')
    assert b'Put away on shelf' in printed.data and b'Shipping ' not in printed.data
    for suffix in ('lots','progress','plan'):
        page=c.get(f'/tickets/{tid}/{suffix}')
        assert page.status_code==200
        assert b'Packing / shipping' not in page.data
        assert b'Packing &amp; delivery' not in page.data
        assert b'Packing &amp; shipment details' not in page.data
        assert b'Shipping / physical departure' not in page.data
        if suffix=='lots':
            assert b'Shelf' in page.data and b'In stock' in page.data
        if suffix=='progress':
            assert b'Left to stock' in page.data and b'50 received into shelf stock' in page.data


def test_local_stock_short_close(app,monkeypatch):
    from test_lots import setup,complete,tv,uv,stats
    from test_overlap import ready
    from productionrunner import local_stock
    from productionrunner.fulfillment import progress_many
    from test_job_workspace import view
    from test_inventory import state
    assert enable(app).status_code==302
    monkeypatch.setattr(local_stock,'request_choice',lambda *args:dict(local=True,name='FLM',destination_id=1))
    c,tid,units,ops=setup(app,size=100,total=100)
    uid=units[0]['id']
    path=f'/tickets/{tid}/close-stock-short'
    def close(**changes):
        return post(c,path,**(dict(version=tv(app,tid),short='2',short_reason='Material shortage')|changes))
    assert close().status_code==409
    sign_in(c,'operator')
    assert complete(app,c,uid,ops[0]).status_code==302
    assert ready(app,c,uid,ops[1],98).status_code==302
    child=rows(app,'SELECT unit_id FROM production_lots WHERE parent_id=?',(uid,))[0][0]
    sign_in(c,'inspector')
    assert post(c,f'/units/{child}/inspect',version=uv(app,child),result='pass',notes='Verified',inspected_quantity='98').status_code==302
    sign_in(c,'operator')
    assert close().status_code==403
    sign_in(c,'planner')
    assert b'Reason for shortfall' in c.get(f'/tickets/{tid}/lots').data
    assert close(short_reason='').status_code==400
    assert close(short_reason='Other',short_note='   ').status_code==400
    assert close(short='3').status_code==409
    assert close(version='-1').status_code==409
    assert not stats(app,tid)['closed']
    assert close(short_reason='Other',short_note='Sheet exhausted').status_code==302
    assert close().status_code==409
    data=stats(app,tid)
    assert data['closed'] and data['remaining']==0 and data['short']==2 and data['stored']==98
    assert data['departed']==data['packed']==0
    assert state(app)['rows'][0]['on_hand']==98
    with connect(app.config['DATABASE']) as db:
        ticket=db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone()
        assert ticket['quantity']==100 and progress_many(db,1,[ticket])[tid]==data
    assert view(app,tid)['summary']['consistent']
    sign_in(c,'operator')
    assert tid.encode() not in c.get('/').data
    assert b'98 in stock' in c.get('/?status=short').data
    sign_in(c,'planner')
    page=c.get(f'/tickets/{tid}/lots')
    assert b'Closed short' in page.data and b'Sheet exhausted' in page.data and b'Reason for shortfall' not in page.data
    sign_in(c,'operator')
    assert complete(app,c,uid,ops[1]).status_code==409
    assert b'Closed short' in c.get('/units/'+uid).data


def test_shipping_orders_cannot_close_as_local_stock(app):
    from test_lots import setup,tv
    c,tid,units,ops=setup(app,total=100)
    assert post(c,f'/tickets/{tid}/close-stock-short',version=tv(app,tid),short='100',short_reason='Equipment issue').status_code==409


def test_stock_batch_partial_close_requires_stopped_work(app,monkeypatch):
    from test_work_tracking import setup,act,advance
    from test_quality_levels import change
    from test_lots import tv,stats
    from test_overlap import ready
    from productionrunner import local_stock
    assert enable(app).status_code==302
    monkeypatch.setattr(local_stock,'request_choice',lambda *args:dict(local=True,name='FLM',destination_id=1))
    c,tid,code,ops=setup(app)
    sign_in(c,'admin')
    assert change(app,c,tid,'none').status_code==302
    assert b'Producing fewer pieces?' in c.get('/tickets/'+tid).data
    assert post(c,f'/tickets/{tid}/allow-partials',version=tv(app,tid)).status_code==302
    uid=rows(app,'SELECT unit_id FROM production_lots')[0][0]
    sign_in(c,'operator')
    for op in ops:
        assert act(app,c,uid,'start').status_code==302
        advance(app,1)
        assert ready(app,c,uid,op,2 if op==ops[0] else 1).status_code==302
    assert stats(app,tid)['stored']==1
    def close():
        sign_in(c,'admin')
        return post(c,f'/tickets/{tid}/close-stock-short',version=tv(app,tid),short='1',short_reason='Equipment issue')
    assert close().status_code==409
    sign_in(c,'operator')
    advance(app,1)
    assert act(app,c,uid,'stop').status_code==302
    assert close().status_code==302
    assert stats(app,tid)['closed']
    sign_in(c,'operator')
    assert b'Closed short' in c.get('/work/'+uid,follow_redirects=True).data


def test_stock_close_blocked_by_hold_or_pending_inspection(app,monkeypatch):
    from productionrunner import local_stock
    from test_lots import setup,accept,action,complete,tv
    assert enable(app).status_code==302
    monkeypatch.setattr(local_stock,'request_choice',lambda *args:dict(local=True,name='FLM',destination_id=1))
    c,tid,units,ops=setup(app,total=100)
    accept(app,c,units[0]['id'],ops)
    uid=units[1]['id']
    sign_in(c,'operator')
    for op in ops:
        assert complete(app,c,uid,op).status_code==302
    def blocked():
        sign_in(c,'planner')
        r=post(c,f'/tickets/{tid}/close-stock-short',version=tv(app,tid),short='50',short_reason='Equipment issue')
        assert r.status_code==409 and b'Resolve holds and pending inspections' in r.data
    blocked()
    sign_in(c,'operator')
    assert action(app,c,uid,'hold').status_code==302
    blocked()
