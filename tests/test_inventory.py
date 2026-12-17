import json
from concurrent.futures import ThreadPoolExecutor
from test_workflow import app,sign_in,post,rows
from test_parts import add_part
from productionrunner.database import connect
from productionrunner.inventory import snapshot


def state(app):
    with connect(app.config['DATABASE']) as db:return snapshot(db,1)


def action(app,c,kind,**fields):
    c.get('/inventory')
    with c.session_transaction() as s:token=s['inventory_token']
    return post(c,'/inventory',token=token,version=str(state(app)['version']),action=kind,**fields)


def enable(app):
    if not rows(app,"SELECT id FROM developer_accounts WHERE username='inventory-platform'"):
        result=app.test_cli_runner().invoke(args=['add-developer','inventory-platform','--password','inventory-platform-password','--reason','Test activation'])
        assert result.exit_code==0
    client=app.test_client();client.get('/developer/login')
    assert post(client,'/developer/login',username='inventory-platform',password='inventory-platform-password').status_code==302
    return post(client,'/developer/organizations/1/inventory/enable',confirm='yes')


def setup(app):
    c=app.test_client();sign_in(c,'admin')
    part=add_part(c).location.split('/')[-1]
    assert enable(app).status_code==302
    return c,part


def stock(c,pid,amount,**extra):
    c.get('/stock/new')
    with c.session_transaction() as s:token=s['stock_token']
    return post(c,'/stock/new',token=token,part_id=pid,quantity=str(amount),source='erp',source_reference='SO-123',destination='Customer',approved_stock='yes',**extra)


def test_opening_reserve_pack_partial_ship_and_reverse(app):
    c,pid=setup(app)
    assert action(app,c,'adjust',part_id=pid,quantity='10',reason='Opening balance').status_code==302
    r=stock(c,pid,5);assert r.status_code==302,r.data
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    b=state(app)['rows'][0];assert (b['on_hand'],b['reserved'],b['available'])==(10,5,5)
    assert b'5 pieces' in c.get(r.location).data or b'5 reserved' in c.get(r.location).data
    assert stock(c,pid,6).status_code==409
    assert len(rows(app,'SELECT * FROM tickets'))==1
    sign_in(c,'operator');assert post(c,r.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==302
    from test_fulfillment import move,version
    assert move(app,c,tid,'pack',quantity='5').status_code==302
    assert state(app)['rows'][0]['on_hand']==10
    assert move(app,c,tid,'depart',quantity='3').status_code==302
    b=state(app)['rows'][0];assert (b['on_hand'],b['reserved'],b['available'])==(7,2,5)
    ident=rows(app,"SELECT id FROM fulfillment_records WHERE kind='depart'")[0][0]
    sign_in(c,'admin')
    assert post(c,f'/tickets/{tid}/delivery/records/{ident}/reverse',version=version(app,tid),reason='Recorded departure by mistake',confirm='yes').status_code==302
    b=state(app)['rows'][0];assert (b['on_hand'],b['reserved'],b['available'])==(10,5,5)
    assert action(app,c,'adjust',part_id=pid,quantity='-6',reason='Count correction').status_code==409
    assert action(app,c,'adjust',part_id=pid,quantity='-2',reason='Damage / scrap').status_code==302
    assert state(app)['rows'][0]['on_hand']==8


def test_production_receipt_once_release_and_stock_shipment(app):
    from test_work_tracking import setup as production,act,advance,finish
    from test_quality_levels import change
    c,tid,code,ops=production(app)
    sign_in(c,'admin');pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    assert enable(app).status_code==302
    assert change(app,c,tid,'none').status_code==302
    sign_in(c,'operator')
    for op in ops:
        assert act(app,c,code,'start').status_code==302
        advance(app,1);assert finish(app,c,code,op).status_code==302
    b=state(app)['rows'][0];assert (b['on_hand'],b['reserved'],b['available'])==(2,2,0)
    assert sum(r['delta'] for r in state(app)['history'])==2
    sign_in(c,'admin');assert action(app,c,'release',ticket_id=tid,quantity='2').status_code==302
    assert state(app)['rows'][0]['available']==2
    from productionrunner.fulfillment import progress
    with connect(app.config['DATABASE']) as db:
        delivery=progress(db,1,db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone())
        assert delivery['closed'] and delivery['stored']==2 and delivery['departed']==0
    assert action(app,c,'release',ticket_id=tid,quantity='2').status_code==409
    r=stock(c,pid,2);assert r.status_code==302,r.data
    stock_tid=rows(app,'SELECT id FROM tickets WHERE id!=?',(tid,))[0][0]
    sign_in(c,'operator');assert post(c,r.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==302
    from test_fulfillment import move
    assert move(app,c,stock_tid,'pack',quantity='2').status_code==302
    assert move(app,c,stock_tid,'depart',quantity='2').status_code==302
    assert state(app)['rows'][0]['on_hand']==0
    # The original traveler cannot ship the same two pieces again.
    assert move(app,c,tid,'pack',quantity='2').status_code in {302,409}
    assert move(app,c,tid,'depart',quantity='2').status_code==409
    sign_in(c,'admin')
    assert b'inventory ledger' in c.get('/tickets/'+tid+'/delete').data


def test_inventory_permissions_idempotency_and_no_historical_guess(app):
    from test_fulfillment import accepted
    c,tid=accepted(app)
    sign_in(c,'admin');pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    assert enable(app).status_code==302
    assert sum(r['delta'] for r in state(app)['history'])==0
    assert action(app,c,'release',ticket_id=tid,quantity='2').status_code==409
    c.get('/inventory')
    with c.session_transaction() as s:token=s['inventory_token']
    data=dict(token=token,version=str(state(app)['version']),action='adjust',part_id=pid,quantity='9',reason='Opening balance')
    assert post(c,'/inventory',**data).status_code==302
    assert post(c,'/inventory',**data).status_code==302
    assert state(app)['rows'][0]['on_hand']==9
    sign_in(c,'operator');assert action(app,c,'adjust',part_id=pid,quantity='1',reason='Opening balance').status_code==403
    with connect(app.config['DATABASE']) as db:assert snapshot(db,2)['enabled'] is False


def test_concurrent_stock_requests_cannot_oversell(app):
    c,pid=setup(app)
    assert action(app,c,'adjust',part_id=pid,quantity='5',reason='Opening balance').status_code==302
    clients=[app.test_client(),app.test_client()]
    for client in clients:sign_in(client,'planner')
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda client:stock(client,pid,4).status_code,clients))
    assert sorted(results)==[302,409]
    assert state(app)['rows'][0]['available']==1


def test_finish_balances_are_separate_and_visible_when_planning(app):
    from test_finish_profiles import profile,latest
    c,pid=setup(app)
    satin,_=profile(app,c)
    assert post(c,'/admin/finish-profiles',label='Brass',version='0',active='1',reason='Approved').status_code==302
    brass=latest(app,'finish_profile_saved')
    for finish,qty in [(satin,10),(brass,3)]:
        assert action(app,c,'adjust',part_id=pid,variant_id=finish['id'],variant_version=finish['version'],quantity=str(qty),reason='Opening balance').status_code==302
    assert stock(c,pid,4,variant_id=brass['id'],variant_version=brass['version']).status_code==409
    assert stock(c,pid,4,variant_id=satin['id'],variant_version=satin['version']).status_code==302
    assert {r['finish']:r['available'] for r in state(app)['rows']}=={'Shared satin':6,'Brass':3}
    assert b'"available": 6' in c.get('/stock/new').data


def test_partial_lots_received_into_stock_keep_counts_and_exact_travelers(app):
    from test_overlap import setup as production,ready
    from test_quality_levels import change
    from productionrunner.fulfillment import progress
    c,tid,uid,ops=production(app)
    sign_in(c,'admin');assert enable(app).status_code==302
    assert change(app,c,tid,'none').status_code==302
    sign_in(c,'operator')
    assert ready(app,c,uid,ops[0],100,verification_result='').status_code==302
    assert ready(app,c,uid,ops[1],25,verification_result='').status_code==302
    sign_in(c,'admin');assert action(app,c,'release',ticket_id=tid,quantity='10').status_code==409
    assert action(app,c,'release',ticket_id=tid,quantity='25').status_code==302
    sign_in(c,'operator');assert ready(app,c,uid,ops[1],75,verification_result='').status_code==302
    sign_in(c,'admin');assert action(app,c,'release',ticket_id=tid,quantity='75').status_code==302
    b=state(app)['rows'][0];assert (b['on_hand'],b['available'])==(100,100)
    with connect(app.config['DATABASE']) as db:
        delivery=progress(db,1,db.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone())
        assert delivery['closed'] and delivery['stored']==100 and delivery['departed']==0
    assert b'Quantity reconciliation needed' not in c.get('/tickets/'+tid+'/progress').data


import os,pytest
@pytest.mark.skipif(os.environ.get('PR_BROWSER_TESTS')!='1',reason='Opt-in browser test')
def test_tablet_inventory_adjustment_and_stock_availability(app):
    import subprocess
    from threading import Thread
    from werkzeug.serving import make_server
    c,pid=setup(app)
    server=make_server('127.0.0.1',0,app,threaded=True);worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        r=subprocess.run(['node','tests/browser/inventory.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,part=pid)),capture_output=True,text=True,timeout=90)
        assert r.returncode==0,r.stdout+r.stderr
        assert state(app)['rows'][0]['available']==12
    finally:server.shutdown();worker.join(timeout=5);server.server_close()


def test_full_qc_receives_only_after_acceptance_and_keeps_business_gate(app):
    from test_work_tracking import setup as production,act,finish,advance
    from test_fulfillment import checkpoint,version
    c,tid,code,ops=production(app)
    sign_in(c,'admin');assert enable(app).status_code==302
    sign_in(c,'operator')
    for op in ops:
        assert act(app,c,code,'start').status_code==302
        advance(app,1);assert finish(app,c,code,op).status_code==302
    assert not state(app)['rows']
    sign_in(c,'inspector')
    assert post(c,f'/tickets/{tid}/inspect',version=version(app,tid),result='pass',notes='Approved').status_code==302
    assert state(app)['rows'][0]['on_hand']==2
    sign_in(c,'admin');assert checkpoint(app,c,tid).status_code==302
    assert action(app,c,'release',ticket_id=tid,quantity='2').status_code==409
    assert state(app)['rows'][0]['available']==0


def test_legacy_departure_cannot_rewrite_opening_count(app):
    from test_fulfillment import accepted,move,version
    c,tid=accepted(app)
    assert move(app,c,tid,'pack',quantity='2').status_code==302
    assert move(app,c,tid,'depart',quantity='2').status_code==302
    ident=rows(app,"SELECT id FROM fulfillment_records WHERE kind='depart'")[0][0]
    sign_in(c,'admin');assert enable(app).status_code==302
    assert post(c,f'/tickets/{tid}/delivery/records/{ident}/reverse',version=version(app,tid),reason='Legacy correction',confirm='yes').status_code==409
    assert not state(app)['rows']


def test_incremental_total_counts_and_stale_count_protection(app):
    from productionrunner.inventory import count_version
    c,pid=setup(app)
    assert not state(app)['rows']
    assert action(app,c,'adjust',part_id=pid,quantity='24',entry_mode='count',count_version=count_version(state(app))).status_code==302
    assert state(app)['rows'][0]['on_hand']==24
    # A second count is a replacement total, not another receipt of 20.
    assert action(app,c,'adjust',part_id=pid,quantity='20',entry_mode='count',count_version=count_version(state(app))).status_code==302
    assert state(app)['rows'][0]['on_hand']==20
    stale=count_version(state(app))
    assert stock(c,pid,5).status_code==302
    assert action(app,c,'adjust',part_id=pid,quantity='22',entry_mode='count',count_version=stale).status_code==409
    assert action(app,c,'adjust',part_id=pid,quantity='4',entry_mode='count',count_version=count_version(state(app))).status_code==409
    assert action(app,c,'adjust',part_id=pid,quantity='22',entry_mode='count',count_version=count_version(state(app))).status_code==302
    assert state(app)['rows'][0]['available']==17
    details=[json.loads(r[0]) for r in rows(app,"SELECT detail FROM auth_events WHERE action='inventory_adjusted'")]
    assert [r['delta'] for r in details]==[24,-4,2]
    assert details[-1]['counted']==22


def test_count_zero_and_repeat_count_do_not_add_stock(app):
    from productionrunner.inventory import count_version
    c,pid=setup(app)
    for count in ('0','5','5','0'):
        assert action(app,c,'adjust',part_id=pid,quantity=count,entry_mode='count',count_version=count_version(state(app))).status_code==302
        assert state(app)['rows'][0]['on_hand']==int(count)
