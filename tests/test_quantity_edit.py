from test_workflow import app,post,sign_in,rows,create_ticket,complete_route


def test_quantity_edit_audit_and_stale_guard(app):
    c=app.test_client();sign_in(c,'planner');path=create_ticket(c).location
    assert c.get(path+'/quantity').status_code==200
    data=dict(version='1',quantity='46',reason='Entry correction',confirm='yes')
    assert post(c,path+'/quantity',**data).status_code==302
    assert rows(app,'SELECT quantity FROM tickets')[0][0]==46
    req=rows(app,'SELECT * FROM intake_requests')[0]
    assert req['quantity']==2
    assert len(rows(app,"SELECT * FROM intake_events WHERE action='quantity_corrected'"))==1
    assert b'Current traveler quantity: 46' in c.get('/requests/'+req['id']).data
    assert len(rows(app,"SELECT * FROM events WHERE action='quantity_corrected'"))==1
    assert post(c,path+'/quantity',**data).status_code==409
    sign_in(c,'operator');assert c.get(path+'/quantity').status_code==403


def test_started_work_cannot_be_rewritten(app):
    c=app.test_client();sign_in(c,'planner');path=create_ticket(c).location
    complete_route(app,c,path);sign_in(c,'planner')
    assert post(c,path+'/quantity',version='3',quantity='44',reason='Entry correction',confirm='yes').status_code==409
    assert rows(app,'SELECT quantity FROM tickets')[0][0]==2


def test_serial_lots_cannot_be_resized_by_quantity_edit(app):
    from test_lots import setup,tv
    c,tid,units,ops=setup(app,total=100)
    assert post(c,f'/tickets/{tid}/quantity',version=tv(app,tid),quantity='46',reason='Entry correction',confirm='yes').status_code==409
    assert rows(app,'SELECT quantity FROM tickets')[0][0]==100
