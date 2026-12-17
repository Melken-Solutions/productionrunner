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
