import json
from test_workflow import app,post,rows,sign_in
from test_fulfillment import accepted,move,version,checkpoint
from productionrunner.database import connect
from productionrunner.fulfillment import departure_checks


def packed(app):
    c,tid=accepted(app);assert move(app,c,tid,'pack',quantity='2').status_code==302
    return c,tid


def fields(app,tid):
    with connect(app.config['DATABASE']) as conn:plan,checks=departure_checks(conn,1,tid)
    return dict(version=version(app,tid),touch_departure='yes',departure_plan_id=str(plan['id'] if plan else 0),quantity='1',confirm='yes',method='external',destination_id='other',destination='Customer receiving',reference='DEL-101',**{f'departure_check_{i}':'pass' for i in range(len(checks))})


def test_touch_departure_checks_audit_and_partial_quantities(app):
    c,tid=packed(app);assert c.get('/departure/'+tid).status_code==200
    data=fields(app,tid)
    assert post(c,f'/tickets/{tid}/delivery/depart',**(data|dict(departure_check_0='fail'))).status_code==400
    assert post(c,f'/tickets/{tid}/delivery/depart',**(data|dict(reference=''))).status_code==400
    assert post(c,f'/tickets/{tid}/delivery/depart',**(data|dict(quantity='3'))).status_code==409
    assert post(c,f'/tickets/{tid}/delivery/depart',**data).status_code==302
    assert post(c,f'/tickets/{tid}/delivery/depart',**data).status_code==409
    record=rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'")[0]
    assert record['quantity']==1 and record['reference']=='DEL-101' and record['actor_id']
    evidence=json.loads(rows(app,"SELECT detail FROM events WHERE action='departure_checks_recorded'")[0][0])
    assert evidence['notes']=='' and len(evidence['checks'])==4
    assert not rows(app,"SELECT * FROM events WHERE action='delivery_closed'")


def test_selected_destination_is_resolved_server_side_and_checkpoints_hold(app):
    c,tid=packed(app)
    with connect(app.config['DATABASE']) as conn:
        dest=conn.execute("INSERT INTO shipping_destinations(tenant_id,name,address) VALUES(1,'Warehouse','123 Main St')").lastrowid
    data=fields(app,tid)|dict(destination_id=str(dest),destination='')
    assert post(c,f'/tickets/{tid}/delivery/depart',**(data|dict(destination_id='999999'))).status_code==400
    sign_in(c,'planner');assert checkpoint(app,c,tid,stage='depart').status_code==302
    sign_in(c,'operator')
    assert post(c,f'/tickets/{tid}/delivery/depart',**(data|dict(version=version(app,tid)))).status_code==409
    assert not rows(app,"SELECT * FROM events WHERE action='departure_checks_recorded'")


def test_selected_destination_captures_address_without_typing(app):
    c,tid=packed(app)
    with connect(app.config['DATABASE']) as conn:
        dest=conn.execute("INSERT INTO shipping_destinations(tenant_id,name,address) VALUES(1,'Warehouse','123 Main St')").lastrowid
    assert post(c,f'/tickets/{tid}/delivery/depart',**(fields(app,tid)|dict(destination_id=str(dest),destination=''))).status_code==302
    assert rows(app,"SELECT destination FROM fulfillment_records WHERE kind='depart'")[0][0]=='Warehouse — 123 Main St'
