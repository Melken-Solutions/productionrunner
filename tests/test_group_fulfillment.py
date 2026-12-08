import json
from test_workflow import app,post,rows,sign_in
from test_pack_groups import setup_group
from productionrunner.database import connect
from productionrunner.pack_groups import groups
from productionrunner.group_fulfillment import workspace


def ready_group(app,quantity=1):
    c,a,b,data=setup_group(app,quantity)
    r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    gid=int(r.location.rsplit('/',1)[-1]);sign_in(c,'operator')
    return c,a,b,gid


def payload(app,gid,kind,chosen=None):
    with connect(app.config['DATABASE']) as conn:
        work=workspace(conn,1,groups(conn,1)[gid])
    data=dict(job=chosen if chosen is not None else [m['ticket_id'] for m in work['items'] if m['remaining']],confirm='yes',reference='SHIP-123',method='external')
    for m in work['items']:
        tid=m['ticket_id'];data['version_'+tid]=str(m['ticket']['version']);data['plan_'+tid]=str(m['plan_id'])
        data['quantity_'+tid]=str(m['pack_amount'] if kind=='pack' else m['remaining'])
        data['unit_'+tid]=[u['id'] for u in m['pack_units' if kind=='pack' else 'ship_units']]
    return data


def move(app,c,gid,kind,**overrides):
    data=payload(app,gid,kind);data.update(overrides)
    return post(c,f'/pack-together/{gid}/{kind}',**data)


def test_pack_and_ship_two_jobs_once_with_per_job_receipts(app):
    c,a,b,gid=ready_group(app)
    assert b'Pack selected jobs together' in c.get(f'/pack-together/{gid}').data
    old=payload(app,gid,'pack')
    assert post(c,f'/pack-together/{gid}/pack',**old).status_code==302
    assert len(rows(app,"SELECT * FROM fulfillment_records WHERE kind='pack'"))==2
    assert post(c,f'/pack-together/{gid}/pack',**old).status_code==409
    assert b'Confirm selected jobs shipped' in c.get(f'/pack-together/{gid}').data
    assert move(app,c,gid,'depart',job=[a]).status_code==409
    assert not rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'")
    ship_form=payload(app,gid,'depart')
    assert post(c,f'/pack-together/{gid}/depart',**ship_form).status_code==302
    assert post(c,f'/pack-together/{gid}/depart',**ship_form).status_code==409
    records=rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'")
    assert len(records)==2 and all(r['quantity']==1 and r['reference']=='SHIP-123' and r['actor_id']==2 for r in records)
    assert b'All grouped quantities have departed' in c.get(f'/pack-together/{gid}').data
    assert len(rows(app,"SELECT * FROM auth_events WHERE action='pack_group_movement'"))==2
    assert not rows(app,"SELECT * FROM events WHERE action='delivery_closed'")  # Partial group target, not whole orders.


def test_group_partial_packing_selection_stale_and_checkpoints_are_atomic(app):
    from test_fulfillment import checkpoint
    c,a,b,gid=ready_group(app)
    assert move(app,c,gid,'pack',**{'version_'+b:'0'}).status_code==409
    assert not rows(app,'SELECT * FROM fulfillment_records')
    sign_in(c,'planner');assert checkpoint(app,c,b).status_code==302
    sign_in(c,'operator');assert move(app,c,gid,'pack').status_code==409
    assert not rows(app,'SELECT * FROM fulfillment_records')
    assert not rows(app,"SELECT * FROM events WHERE action='packing_checks_recorded'")
    assert move(app,c,gid,'pack',job=[a]).status_code==302
    assert len(rows(app,'SELECT * FROM fulfillment_records'))==1
    assert move(app,c,gid,'depart').status_code==409


def test_group_roles_csrf_scope_and_released_group(app):
    c,a,b,gid=ready_group(app)
    assert c.post(f'/pack-together/{gid}/pack',data=payload(app,gid,'pack')).status_code==400
    sign_in(c,'viewer');assert move(app,c,gid,'pack').status_code==403
    assert b'Pack selected jobs together' not in c.get(f'/pack-together/{gid}').data
    sign_in(c,'planner')
    assert post(c,f'/pack-together/{gid}/release',reason='Grouping correction').status_code==302
    assert move(app,c,gid,'pack').status_code==409
    runner=app.test_cli_runner();assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner']).exit_code==0
    sign_in(c,'planner','beta');assert move(app,c,gid,'pack').status_code==404


def test_group_whole_travelers_keep_exact_unit_links(app):
    from test_serials import prepared_units,complete,inspect
    c,a,b,data=setup_group(app,2)
    c,tid,units,ops=prepared_units(app)
    for unit in units:
        sign_in(c,'operator')
        for i,op in enumerate(ops,1):assert complete(c,unit,op,i).status_code==302
        sign_in(c,'inspector');assert inspect(c,unit).status_code==302
    sign_in(c,'planner')
    assert post(c,f'/tickets/{tid}/shipping',destination_id='1',purpose='order',method='fedex',label_owner='planner',reason='Test').status_code==302
    data['job']=[a,tid];data['quantity_'+tid]='2';data['version_'+tid]=str(rows(app,'SELECT version FROM tickets WHERE id=?',(tid,))[0][0])
    r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    gid=int(r.location.rsplit('/',1)[-1]);sign_in(c,'operator')
    assert move(app,c,gid,'pack',**{'unit_'+tid:[units[0]['id']]}).status_code==409
    assert not rows(app,'SELECT * FROM fulfillment_records')
    assert move(app,c,gid,'pack').status_code==302
    assert move(app,c,gid,'depart').status_code==302
    assert len(rows(app,'SELECT * FROM fulfillment_unit_entries WHERE ticket_id=?',(tid,)))==4
    assert len(rows(app,"SELECT * FROM events WHERE action='delivery_closed'"))==2


def test_existing_manifest_group_checkboxes_preserve_label_and_selection_guards(app):
    from test_shipping import box,action,upload,depart
    c,a,b,gid=ready_group(app)
    ba=box(app,c,a);bb=box(app,c,b)
    assert post(c,'/shipping',box_id=str(ba)).status_code==302
    assert action(app,c,1,'add',box_id=str(bb)).status_code==302
    assert b'Shipment needs attention' in c.get(f'/pack-together/{gid}').data
    assert move(app,c,gid,'depart').status_code==409
    assert action(app,c,1,'request').status_code==302
    sign_in(c,'planner');assert upload(app,c,1).status_code==302
    sign_in(c,'operator')
    data=dict(pack_group=str(gid),job=[a],confirm='yes',notes='Physical dispatch',version=str(rows(app,'SELECT version FROM shipping_loads WHERE id=1')[0][0]))
    assert post(c,'/shipping/1/depart',**data).status_code==409
    assert not rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'")
    data['job']=[a,b]
    assert post(c,'/shipping/1/depart',**data).status_code==302
    assert len(rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'"))==2
    assert len(rows(app,"SELECT * FROM auth_events WHERE action='pack_group_movement'"))==1


def test_group_partial_production_lot_uses_piece_quantity_not_traveler_count(app):
    from test_lots import setup,accept
    c,a,b,data=setup_group(app)
    c,tid,units,ops=setup(app,size=50,total=100)
    ops=rows(app,'SELECT * FROM operations WHERE ticket_id=? ORDER BY sequence',(tid,))
    accept(app,c,units[0]['id'],ops)
    sign_in(c,'planner')
    assert post(c,f'/tickets/{tid}/shipping',destination_id='1',purpose='order',method='fedex',label_owner='planner',reason='Test').status_code==302
    data['job']=[a,tid];data['quantity_'+tid]='50';data['version_'+tid]=str(rows(app,'SELECT version FROM tickets WHERE id=?',(tid,))[0][0])
    r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    gid=int(r.location.rsplit('/',1)[-1]);sign_in(c,'operator')
    assert move(app,c,gid,'pack').status_code==302
    assert move(app,c,gid,'depart').status_code==302
    assert rows(app,"SELECT quantity FROM fulfillment_records WHERE ticket_id=? AND kind='depart'",(tid,))[0][0]==50
    assert len(rows(app,'SELECT * FROM fulfillment_unit_entries WHERE ticket_id=?',(tid,)))==2
    assert not rows(app,"SELECT * FROM events WHERE action='delivery_closed'")
