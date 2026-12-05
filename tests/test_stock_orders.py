import json
from test_workflow import app,sign_in,post,rows
from test_parts import add_part


def create(app,c,**kw):
    sign_in(c,'planner');pid=add_part(c).location.split('/')[-1]
    assert c.get('/stock/new').status_code==200
    with c.session_transaction() as session:token=session['stock_token']
    data=dict(token=token,part_id=pid,quantity='5',source='erp',source_reference='SO-123',destination='Warehouse A',approved_stock='yes')|kw
    return post(c,'/stock/new',**data),data


def test_stock_pick_pack_ship_without_production(app):
    c=app.test_client();response,data=create(app,c);assert response.status_code==302
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    assert post(c,'/stock/new',**data).location==response.location
    assert len(rows(app,'SELECT * FROM tickets'))==1
    assert not rows(app,'SELECT * FROM operations')
    sign_in(c,'operator')
    assert post(c,f'/tickets/{tid}/delivery/pack',version='1',quantity='5',notes='Packed',confirm='yes').status_code==409
    assert post(c,response.location,version='1',identity='yes',quantity='yes').status_code==400
    assert post(c,response.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==302
    assert not rows(app,'SELECT * FROM inspections')
    assert not rows(app,'SELECT * FROM operations')
    assert post(c,response.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==409
    from test_fulfillment import move
    assert move(app,c,tid,'pack',quantity='5').status_code==302
    assert move(app,c,tid,'depart',quantity='5').status_code==302
    from productionrunner.quantity_reports import records
    from productionrunner.database import connect
    with connect(app.config['DATABASE']) as conn:
        assert not records(conn,1,'accepted','2000-01-01','2100-01-01')
    assert b'No open stock orders' in c.get('/stock').data


def test_stock_permissions_and_tv_reference(app):
    c=app.test_client();r,data=create(app,c);assert r.status_code==302
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    feed=c.get('/tv/data').get_json();row=next(x for x in feed['rows'] if x['ticket_id']==tid)
    assert row['source_reference']=='SO-123' and row['destination']=='Warehouse A'
    assert 'Stock pick' in row['operation'] and row['inspection']==0
    sign_in(c,'operator');assert c.get('/stock/new').status_code==403
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','operator','--tenant','beta','--roles','operator'])
    sign_in(c,'operator',tenant='beta');assert c.get(r.location).status_code==404
    assert tid.encode() not in c.get('/tv/data').data


def test_stock_station_tv_and_operator_handoff(app):
    from productionrunner.database import connect
    with connect(app.config['DATABASE']) as conn:
        sid=conn.execute("INSERT INTO stations(tenant_id,name) VALUES(1,'Packing')").lastrowid
        other=conn.execute("INSERT INTO stations(tenant_id,name) VALUES(1,'Laser')").lastrowid
    c=app.test_client();response,data=create(app,c,station_id=str(sid));assert response.status_code==302
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    feed=c.get('/tv/data?station='+str(sid)).get_json()
    assert any(x['ticket_id']==tid and x['source_reference']=='SO-123' for x in feed['rows'])
    assert not any(x['ticket_id']==tid for x in c.get('/tv/data?station='+str(other)).get_json()['rows'])
    sign_in(c,'operator');assert c.get('/work/'+tid).location==response.location
    assert b'Stock picks' in c.get('/today').data
