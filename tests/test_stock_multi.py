import json
import pytest
from test_workflow import app,sign_in,post,rows
from test_parts import add_part


def setup(app):
    c=app.test_client();sign_in(c,'admin')
    ids=[add_part(c,pn=pn).location.split('/')[-1] for pn in ('STOCK-A','STOCK-B')]
    assert post(c,'/admin/shipping',action='destination',name='Customer A',address='123 Main Street',reason='Test').status_code==302
    sign_in(c,'planner');c.get('/stock/new')
    with c.session_transaction() as session:token=session['stock_token']
    data=dict(token=token,part_id=ids,quantity=['5','8'],variant_id=['',''],variant_version=['',''],source='erp',source_reference='SO-MULTI',destination_id='1',approved_stock='yes')
    return c,ids,data


def picks(app):
    tickets=rows(app,'SELECT id,version FROM tickets ORDER BY id')
    return dict(job=[t[0] for t in tickets],confirm='yes',**{'version_'+t[0]:str(t[1]) for t in tickets})


def test_multi_stock_pick_pack_ship_and_retry(app):
    c,ids,data=setup(app)
    r=post(c,'/stock/new',**data);assert r.status_code==302
    assert '/stock/pick-list/' in r.location
    assert post(c,'/stock/new',**data).location==r.location
    assert len(rows(app,'SELECT id FROM tickets'))==2
    assert [t[0] for t in rows(app,'SELECT quantity FROM tickets ORDER BY id')]==[5,8]
    assert len(rows(app,'SELECT * FROM shipping_plans WHERE destination_id=1'))==2
    assert not rows(app,'SELECT * FROM operations')
    sign_in(c,'operator')
    assert b'Select all ready picks' in c.get(r.location).data
    assert b'Open shared pick list' in c.get('/stock').data
    old=picks(app)
    picked=post(c,r.location,**old);assert picked.status_code==302
    assert picked.location.startswith('/pack-together/')
    assert post(c,r.location,**old).status_code==409
    assert len(rows(app,"SELECT id FROM events WHERE action='stock_pick_verified'"))==2
    from test_group_fulfillment import move
    gid=int(picked.location.split('/')[-1])
    assert move(app,c,gid,'pack').status_code==302
    assert move(app,c,gid,'depart').status_code==302
    assert sum(r[0] for r in rows(app,"SELECT quantity FROM fulfillment_records WHERE kind='depart'"))==13
    assert not rows(app,'SELECT * FROM inspections')
    assert b'No open stock orders' in c.get('/stock').data


@pytest.mark.parametrize('overrides',[
    {'quantity':['5','0']},{'part_id':['missing','missing2']},
    {'destination_id':'999'},{'destination_id':''},{'quantity':['5']},
    {'variant_id':['','bad']},{'approved_stock':''},
])
def test_bad_multi_line_rolls_back_entire_request(app,overrides):
    c,ids,data=setup(app)
    assert post(c,'/stock/new',**(data|overrides)).status_code==400
    assert not rows(app,'SELECT * FROM tickets')
    assert not rows(app,'SELECT * FROM intake_requests')
    assert not rows(app,"SELECT * FROM auth_events WHERE action='pack_group_created'")


def test_duplicate_part_finish_and_atomic_stale_pick(app):
    c,ids,data=setup(app)
    assert post(c,'/stock/new',**(data|dict(part_id=[ids[0],ids[0]]))).status_code==400
    assert not rows(app,'SELECT * FROM tickets')
    r=post(c,'/stock/new',**data);assert r.status_code==302
    sign_in(c,'operator');payload=picks(app)
    payload['version_'+payload['job'][-1]]='-1'
    assert post(c,r.location,**payload).status_code==409
    assert not rows(app,"SELECT * FROM events WHERE action='stock_pick_verified'")
    payload=picks(app);payload['job']=payload['job'][:1]
    assert post(c,r.location,**payload).location==r.location
    assert len(rows(app,"SELECT * FROM events WHERE action='stock_pick_verified'"))==1
    payload=picks(app);payload['job']=payload['job'][1:]
    assert post(c,r.location,**payload).location.startswith('/pack-together/')


def test_multi_role_tenant_and_selection_guards(app):
    c,ids,data=setup(app)
    sign_in(c,'operator');assert post(c,'/stock/new',**data).status_code==403
    sign_in(c,'planner');c.get('/stock/new')
    with c.session_transaction() as session:data['token']=session['stock_token']
    r=post(c,'/stock/new',**data);assert r.status_code==302
    payload=picks(app)
    assert post(c,r.location,**(payload|dict(job=['unknown']))).status_code==400
    assert post(c,r.location,**(payload|dict(confirm=''))).status_code==400
    assert c.post(r.location,data=payload).status_code==400
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','operator','--tenant','beta','--roles','operator']).exit_code==0
    sign_in(c,'operator',tenant='beta')
    assert c.get(r.location).status_code==404
    assert post(c,r.location,**payload).status_code==404


def test_multi_finishes_preserve_per_line_snapshot(app):
    from test_part_variants import setup as variants
    c,pid,mid,fields,v=variants(app)
    other=add_part(c,pn='SECOND').location.split('/')[-1]
    sign_in(c,'admin');assert post(c,'/admin/shipping',action='destination',name='Customer A',address='123 Main Street',reason='Test').status_code==302
    sign_in(c,'planner');c.get('/stock/new')
    with c.session_transaction() as session:token=session['stock_token']
    data=dict(token=token,part_id=[pid,other],quantity=['2','3'],variant_id=[v['id'],''],variant_version=[str(v['version']),''],source='erp',source_reference='SO-FINISH',destination_id='1',approved_stock='yes')
    r=post(c,'/stock/new',**data);assert r.status_code==302
    assert b'Black' in c.get(r.location).data
    sign_in(c,'operator');assert post(c,r.location,**picks(app)).status_code==302
    details=[json.loads(r[0]) for r in rows(app,"SELECT detail FROM events WHERE action='stock_pick_verified' ORDER BY id")]
    assert details[0]['variant']['label']=='Black' and details[1]['variant'] is None


@pytest.mark.parametrize('purpose',['order','stock'])
def test_planner_creates_inline_ship_to_once(app,purpose):
    c,ids,data=setup(app)
    data.update(destination_id='new',destination_name='New customer',destination_address='42 Shipping Lane',purpose=purpose)
    r=post(c,'/stock/new',**data)
    assert r.status_code==302
    assert post(c,'/stock/new',**data).location==r.location
    assert len(rows(app,"SELECT id FROM shipping_destinations WHERE name='New customer'"))==1
    assert len(rows(app,"SELECT id FROM shipping_events WHERE action='destination_created' AND detail LIKE '%42 Shipping Lane%'"))==1
    assert [r[0] for r in rows(app,'SELECT purpose FROM shipping_plans')]==[purpose,purpose]
    c.get('/stock/new')
    with c.session_transaction() as session:data['token']=session['stock_token']
    assert post(c,'/stock/new',**data).status_code==302
    assert len(rows(app,"SELECT id FROM shipping_destinations WHERE name='New customer'"))==1


def test_inline_destination_atomic_validation(app):
    c,ids,data=setup(app)
    data.update(destination_id='new',destination_name='New customer',destination_address='42 Shipping Lane')
    assert post(c,'/stock/new',**(data|dict(part_id=[ids[0],'missing']))).status_code==400
    assert len(rows(app,'SELECT id FROM shipping_destinations'))==1
    assert not rows(app,'SELECT id FROM tickets')
    for overrides in [dict(destination_address=''),dict(destination_name=''),dict(purpose='invalid')]:
        assert post(c,'/stock/new',**(data|overrides)).status_code==400
    assert len(rows(app,'SELECT id FROM shipping_destinations'))==1


def test_inline_destination_preserves_previous_address(app):
    c,ids,data=setup(app)
    data.update(destination_id='new',destination_name='Customer A',destination_address='Different address')
    assert post(c,'/stock/new',**data).status_code==302
    assert rows(app,'SELECT address FROM shipping_destinations WHERE id=1')[0][0]=='123 Main Street'
    assert len(rows(app,'SELECT id FROM shipping_destinations'))==2
