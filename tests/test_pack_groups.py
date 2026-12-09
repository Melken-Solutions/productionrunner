import pytest
from test_workflow import app, sign_in, post, rows
from test_fulfillment import accepted, move
from test_shipping import box, action, upload, depart


def setup_group(app, quantity=1):
    c,a=accepted(app);_,b=accepted(app)
    sign_in(c,'admin')
    assert post(c,'/admin/shipping',action='destination',name='Customer A',address='123 Test Road',reason='Test setup').status_code==302
    for tid in (a,b):
        assert post(c,f'/tickets/{tid}/shipping',destination_id='1',purpose='order',method='fedex',label_owner='planner',reason='Reviewed request').status_code==302
    data={'name':'SO cousins','job':[a,b]}
    for tid in (a,b):
        data['version_'+tid]=str(rows(app,'SELECT version FROM tickets WHERE id=?',(tid,))[0][0])
        data['quantity_'+tid]=str(quantity)
    return c,a,b,data


def test_group_manifest_and_floor_notice(app):
    c,a,b,data=setup_group(app)
    r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    assert b'Waiting for 2' in c.get(r.location).data
    assert b'SO cousins' in c.get('/tv/data').data
    sign_in(c,'operator')
    assert b'Pack together' in c.get(f'/packing/{a}').data
    ba=box(app,c,a)
    assert move(app,c,a,'depart').status_code==409
    assert post(c,'/shipping',box_id=str(ba)).status_code==302
    assert action(app,c,1,'request').status_code==302
    sign_in(c,'planner');assert upload(app,c,1).status_code==302
    assert depart(app,c,1).status_code==409
    assert not rows(app,"SELECT id FROM fulfillment_records WHERE kind='depart'")
    sign_in(c,'operator');bb=box(app,c,b)
    assert depart(app,c,1).status_code==409  # Both packed, but missing from manifest.
    sign_in(c,'planner');assert action(app,c,1,'reopen',reason='Add cousin').status_code==302
    assert action(app,c,1,'add',box_id=str(bb)).status_code==302
    assert action(app,c,1,'request').status_code==302
    assert upload(app,c,1).status_code==302
    assert depart(app,c,1).status_code==302
    assert b'All grouped quantities have departed' in c.get(r.location).data
    assert len(rows(app,"SELECT id FROM fulfillment_records WHERE kind='depart'"))==2
    # Each order still has one unshipped piece: group targets need not be the whole order.
    assert all(x[0]==1 for x in rows(app,"SELECT SUM(quantity) FROM fulfillment_records WHERE kind='depart' GROUP BY ticket_id"))


def test_permissions_release_and_audit(app):
    c,a,b,data=setup_group(app)
    sign_in(c,'operator');assert post(c,f'/tickets/{a}/pack-together',**data).status_code==403
    sign_in(c,'planner');r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==409
    sign_in(c,'operator');assert post(c,r.location+'/release',reason='Urgent delivery approved').status_code==403
    sign_in(c,'planner');assert post(c,r.location+'/release',reason='anything').status_code==400
    assert post(c,r.location+'/release',reason='Customer approved partial shipment').status_code==302
    assert post(c,r.location+'/release',reason='Customer approved partial shipment').status_code==409
    assert len(rows(app,"SELECT id FROM events WHERE action='pack_together_released'"))==2
    sign_in(c,'operator');assert move(app,c,a,'pack').status_code==302
    assert move(app,c,a,'depart').status_code==302


def test_destination_quantity_stale_and_tenant_validation(app):
    c,a,b,data=setup_group(app)
    data['quantity_'+a]='3'
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==400
    data['quantity_'+a]='1';data['version_'+a]='-1'
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==409
    data['version_'+a]=str(rows(app,'SELECT version FROM tickets WHERE id=?',(a,))[0][0])
    assert post(c,'/admin/shipping',action='destination',name='Different',address='Other Road',reason='Test setup').status_code==302
    assert post(c,f'/tickets/{b}/shipping',destination_id='2',purpose='order',method='fedex',label_owner='planner',reason='Different destination').status_code==302
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==409
    assert not rows(app,"SELECT id FROM auth_events WHERE action='pack_group_created'")


def test_tenant_isolation_and_group_change_guards(app):
    c,a,b,data=setup_group(app)
    r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    assert post(c,f'/tickets/{a}/shipping',destination_id='1',purpose='order',method='fedex',label_owner='planner',reason='Change').status_code==409
    assert b'pack-together audit record' in c.get(f'/tickets/{a}/delete').data
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner']).exit_code==0
    sign_in(c,'planner',tenant='beta')
    assert c.get(r.location).status_code==404
    assert c.get(f'/tickets/{a}/pack-together').status_code==404
    assert post(c,r.location+'/release',reason='Grouping correction').status_code==404
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==404


def test_cancelled_sibling_needs_planner_attention(app):
    from test_workflow import create_ticket
    c,a,unused,data=setup_group(app)
    sign_in(c,'planner');b=create_ticket(c).location.split('/')[-1]
    assert post(c,f'/tickets/{b}/shipping',destination_id='1',purpose='order',method='fedex',label_owner='planner',reason='Reviewed request').status_code==302
    data['job']=[a,b];data['quantity_'+b]='1'
    data['version_'+b]=str(rows(app,'SELECT version FROM tickets WHERE id=?',(b,))[0][0])
    r=post(c,f'/tickets/{a}/pack-together',**data);assert r.status_code==302
    sign_in(c,'admin')
    assert post(c,f'/tickets/{b}/cancel',version=str(rows(app,'SELECT version FROM tickets WHERE id=?',(b,))[0][0]),reason='Customer cancelled',confirm='yes').status_code==302
    assert b'Needs planner attention' in c.get(r.location).data
    assert move(app,c,a,'pack').status_code==302
    assert move(app,c,a,'depart').status_code==409


def setup_missing_plans(app):
    from productionrunner.database import connect
    c,a,b,data=setup_group(app)
    with connect(app.config['DATABASE']) as conn:
        conn.execute('DELETE FROM shipping_plans WHERE tenant_id=1')
        conn.commit()
    return c,a,b,data


def test_group_creates_missing_shipping_plans_atomically(app):
    c,a,b,data=setup_missing_plans(app)
    sign_in(c,'planner')
    data.update(destination_id='1',purpose='order',method='fedex',label_owner='planner')
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==302
    plans=rows(app,'SELECT * FROM shipping_plans')
    assert len(plans)==2
    assert all(p['destination_id']==1 and p['method']=='fedex' for p in plans)
    assert len(rows(app,"SELECT id FROM events WHERE action='shipping_plan_saved' AND detail LIKE '%Pack-together planning%'"))==2
    assert b'Plan pack-together shipment' in c.get(f'/tickets/{a}/plan').data


def test_new_destination_admin_only_and_failed_group_rolls_back(app):
    c,a,b,data=setup_missing_plans(app)
    data.update(destination_id='new',destination_name='New customer',destination_address='456 Customer Lane',purpose='order',method='parcel',label_owner='planner')
    sign_in(c,'planner')
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==403
    sign_in(c,'admin')
    data['quantity_'+b]='9999'
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==400
    assert len(rows(app,'SELECT id FROM shipping_destinations'))==1
    assert not rows(app,'SELECT * FROM shipping_plans')
    data['quantity_'+b]='1'
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==302
    assert len(rows(app,'SELECT id FROM shipping_destinations'))==2
    assert len(rows(app,'SELECT * FROM shipping_plans'))==2


def test_existing_plan_conflict_does_not_partially_create_plans(app):
    c,a,b,data=setup_missing_plans(app)
    assert post(c,f'/tickets/{b}/shipping',destination_id='1',purpose='stock',method='ltl',label_owner='planner',reason='Existing instructions').status_code==302
    data.update(destination_id='1',purpose='order',method='fedex',label_owner='planner')
    r=post(c,f'/tickets/{a}/pack-together',**data)
    assert r.status_code==409
    assert b'existing plans are not overwritten' in r.data
    assert len(rows(app,'SELECT * FROM shipping_plans'))==1
    assert not rows(app,"SELECT id FROM events WHERE action='shipping_plan_saved' AND detail LIKE '%Pack-together planning%'")
    data['method']='ltl'
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==302
    assert rows(app,'SELECT purpose FROM shipping_plans WHERE ticket_id=?',(b,))[0][0]=='stock'


def test_group_rejects_missing_or_foreign_destination(app):
    c,a,b,data=setup_missing_plans(app)
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==400
    data.update(destination_id='999',purpose='order',method='parcel',label_owner='planner')
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==400
    assert not rows(app,'SELECT * FROM shipping_plans')


def test_group_reuses_saved_destination_without_second_picker(app):
    c,a,b,data=setup_group(app)
    page=c.get(f'/tickets/{a}/pack-together')
    assert page.status_code==200
    assert b'Ship to Customer A' in page.data and b'123 Test Road' in page.data
    assert b'<select name="destination_id"' not in page.data
    assert b'<input type="hidden" name="destination_id" value="1">' in page.data
    data.update(destination_id='1',purpose='order',method='fedex',label_owner='planner')
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==302
    assert len(rows(app,'SELECT * FROM shipping_destinations'))==1


def test_group_saved_destination_carries_to_unplanned_sibling(app):
    from productionrunner.database import connect
    c,a,b,data=setup_group(app)
    with connect(app.config['DATABASE']) as conn:
        conn.execute('DELETE FROM shipping_plans WHERE tenant_id=1 AND ticket_id=?',(b,))
    data.update(destination_id='1',purpose='order',method='fedex',label_owner='planner')
    assert post(c,f'/tickets/{a}/pack-together',**data).status_code==302
    assert rows(app,'SELECT destination_id FROM shipping_plans WHERE ticket_id=?',(b,))[0][0]==1


def test_group_only_prompts_for_destination_when_no_saved_plan(app):
    c,a,b,data=setup_missing_plans(app)
    page=c.get(f'/tickets/{a}/pack-together')
    assert page.status_code==200
    assert page.data.count(b'<select name="destination_id"')==1


def edit_data(app, gid, tids, quantity=1):
    import json
    events=rows(app,"SELECT id,detail FROM auth_events WHERE action IN ('pack_group_created','pack_group_updated') ORDER BY id")
    version=next(r[0] for r in reversed(events) if r[0]==gid or json.loads(r[1]).get('group_id')==gid)
    data=dict(name='Updated shipment',group_version=str(version),job=tids)
    for t in rows(app,'SELECT id,version FROM tickets'):
        data['version_'+t[0]]=str(t[1]);data['quantity_'+t[0]]=str(quantity)
    return data


def test_edit_group_add_remove_quantities_and_audit(app):
    import json
    c,a,b,data=setup_group(app)
    r=post(c,f'/tickets/{a}/pack-together',**data);gid=int(r.location.split('/')[-1])
    _,d=accepted(app);sign_in(c,'planner')
    page=c.get(r.location+'/edit')
    assert page.status_code==200 and b'Save group changes' in page.data
    assert b'Edit group' in c.get(r.location).data
    change=edit_data(app,gid,[a,b,d],2)
    assert post(c,r.location+'/edit',**change).status_code==302
    assert post(c,r.location+'/edit',**change).status_code==409
    assert rows(app,'SELECT destination_id FROM shipping_plans WHERE ticket_id=?',(d,))[0][0]==1
    change=edit_data(app,gid,[b,d])
    assert post(c,r.location+'/edit',**change).status_code==302
    payload=json.loads(rows(app,"SELECT detail FROM auth_events WHERE action='pack_group_updated' ORDER BY id DESC")[0][0])
    assert {m['ticket_id'] for m in payload['after']['members']}=={b,d}
    assert {m['ticket_id'] for m in payload['before']['members']}=={a,b,d}
    assert b'Updated shipment' in c.get(r.location).data
    sign_in(c,'admin')
    assert b'pack-together audit record' in c.get(f'/tickets/{a}/delete').data
    assert len(rows(app,"SELECT id FROM events WHERE ticket_id=? AND action='pack_together_updated'",(a,)))==2


def test_edit_group_preserves_packing(app):
    c,a,b,data=setup_group(app,quantity=2)
    r=post(c,f'/tickets/{a}/pack-together',**data);gid=int(r.location.split('/')[-1])
    assert move(app,c,a,'pack',quantity=2).status_code==302
    change=edit_data(app,gid,[a,b],1)
    assert post(c,r.location+'/edit',**change).status_code==409
    _,d=accepted(app);sign_in(c,'planner')
    change=edit_data(app,gid,[b,d])
    assert post(c,r.location+'/edit',**change).status_code==409
    change=edit_data(app,gid,[a,b,d],2)
    assert post(c,r.location+'/edit',**change).status_code==302
    assert len(rows(app,"SELECT id FROM fulfillment_records WHERE kind='pack' AND ticket_id=?",(a,)))==1


def test_edit_group_permissions_closed_and_atomic_validation(app):
    c,a,b,data=setup_group(app)
    r=post(c,f'/tickets/{a}/pack-together',**data);gid=int(r.location.split('/')[-1])
    change=edit_data(app,gid,[a,b])
    sign_in(c,'operator')
    assert c.get(r.location+'/edit').status_code==403
    assert post(c,r.location+'/edit',**change).status_code==403
    sign_in(c,'planner')
    change['job']=[a,'missing'];assert post(c,r.location+'/edit',**change).status_code==404
    assert not rows(app,"SELECT id FROM auth_events WHERE action='pack_group_updated'")
    change['job']=[a,b];change['version_'+b]='-1'
    assert post(c,r.location+'/edit',**change).status_code==409
    assert post(c,r.location+'/release',reason='Grouping correction').status_code==302
    assert post(c,r.location+'/edit',**edit_data(app,gid,[a,b])).status_code==409


def test_edit_group_requires_reopen_labels_and_tenant_scope(app):
    c,a,b,data=setup_group(app)
    r=post(c,f'/tickets/{a}/pack-together',**data);gid=int(r.location.split('/')[-1])
    ba=box(app,c,a)
    assert post(c,'/shipping',box_id=str(ba)).status_code==302
    assert action(app,c,1,'request').status_code==302
    change=edit_data(app,gid,[a,b])
    assert post(c,r.location+'/edit',**change).status_code==409
    assert action(app,c,1,'reopen',reason='Revise group').status_code==302
    assert post(c,r.location+'/edit',**edit_data(app,gid,[a,b])).status_code==302
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner']).exit_code==0
    sign_in(c,'planner',tenant='beta')
    assert c.get(r.location+'/edit').status_code==404
    assert post(c,r.location+'/edit',**change).status_code==404
