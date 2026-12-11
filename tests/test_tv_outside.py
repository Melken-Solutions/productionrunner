from test_workflow import app,sign_in,post
from test_outside_processing import ready,act,last


def test_outside_strip_full_batch_partial_return_and_inspection(app):
    c,path,ops=ready(app);tid=path.split('/')[-1]
    assert act(app,c,path,ops[0],'send',quantity='2').status_code==302
    sent=last(app,'send')
    feed=c.get('/tv/data').json
    row=next(r for r in feed['rows'] if r['ticket_id']==tid)
    assert row['outside_only'] and row['outside_quantity']==2
    assert feed['summary']['jobs']==1
    assert len(feed['outside'])==1 and feed['outside'][0]['quantity']==2
    assert feed['outside'][0]['overdue'] and feed['outside'][0]['vendor']=='Coating Shop'
    assert act(app,c,path,ops[0],'receive',shipment_id=sent,quantity='1').status_code==302
    feed=c.get('/tv/data').json;row=feed['rows'][0]
    assert not row['outside_only'] and row['outside_quantity']==1
    assert 'Outside inspection pending: 1' in row['floor_operation']
    assert 'At outside vendor' not in row['floor_operation']
    assert act(app,c,path,ops[0],'receive',shipment_id=sent,quantity='1').status_code==302
    feed=c.get('/tv/data').json
    assert not feed['outside'] and not feed['rows'][0]['outside_only']
    assert 'Outside inspection pending: 2' in feed['rows'][0]['floor_operation']


def test_outside_strip_serial_split_and_tenant_isolation(app):
    c,path,ops=ready(app,True);tid=path.split('/')[-1]
    assert act(app,c,path,ops[0],'send',serials='S1').status_code==302
    feed=c.get('/tv/data').json
    assert feed['outside'][0]['quantity']==1 and not feed['rows'][0]['outside_only']
    assert act(app,c,path,ops[0],'send',serials='S2').status_code==302
    feed=c.get('/tv/data').json
    assert feed['outside'][0]['quantity']==2 and feed['rows'][0]['outside_only']
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner']).exit_code==0
    sign_in(c,'planner',tenant='beta')
    assert c.get('/tv/data').json['outside']==[]
    assert tid.encode() not in c.get('/tv/data').data
