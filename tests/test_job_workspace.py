from test_workflow import app, post, rows, sign_in, prepared
from test_lots import setup, accept, move, complete
from productionrunner.database import connect
from productionrunner.job_workspace import overview


def view(app,tid,username='planner',roles=('planner',),station=None):
    with app.test_request_context(),connect(app.config['DATABASE']) as db:
        ticket=db.execute('SELECT * FROM tickets WHERE tenant_id=1 AND id=?',(tid,)).fetchone()
        user=db.execute('SELECT id FROM users WHERE username=?',(username,)).fetchone()[0]
        return overview(db,1,ticket,user,roles,station)


def test_partial_job_counts_and_planner_links(app):
    c,tid,units,ops=setup(app,total=580)
    accept(app,c,units[0]['id'],ops);sign_in(c,'operator')
    assert move(app,c,tid,units[0]['id'],'pack').status_code==302
    assert move(app,c,tid,units[0]['id'],'depart').status_code==302
    for unit in units[1:3]:assert complete(app,c,unit['id'],ops[0]).status_code==302
    result=view(app,tid)
    assert result['summary']['ordered']==580
    assert result['summary']['shipped']==50
    assert result['summary']['underway']==100
    assert result['remaining']==530 and result['summary']['consistent']
    assert result['action']['url']==f'/tickets/{tid}/progress'
    sign_in(c,'planner');page=c.get(f'/tickets/{tid}',follow_redirects=True)
    assert page.status_code==200 and b'aria-label="Job overview"' in page.data
    panel=page.data.split(b'aria-label="Job overview"')[1].split(b'</section>')[0]
    assert b'Outside processing' not in panel
    assert b'Messages' in panel


def test_operator_next_task_follows_selected_station(app):
    c,tid,units,ops=setup(app,total=100)
    stations=rows(app,'SELECT station_id FROM operation_assignments ORDER BY operation_id')
    laser,drill=stations[0][0],stations[1][0]
    assert view(app,tid,'operator',('operator',),laser)['action']['url']==f"/shop-floor/work/{units[0]['id']}"
    assert view(app,tid,'operator',('operator',),drill)['action']['label']=='View station queue'
    sign_in(c,'operator');assert complete(app,c,units[0]['id'],ops[0]).status_code==302
    assert view(app,tid,'operator',('operator',),drill)['action']['url']==f"/shop-floor/work/{units[0]['id']}"
    assert view(app,tid,'admin',('admin',),laser)['action']['label']=='Review job progress'


def test_inspection_action_preserves_independence(app):
    c,tid,units,ops=setup(app,total=50)
    sign_in(c,'operator')
    for op in ops:assert complete(app,c,units[0]['id'],op).status_code==302
    assert view(app,tid,'operator',('operator','inspector'))['action'] is None
    result=view(app,tid,'inspector',('inspector',))
    assert result['action']['url']==f"/inspection/{units[0]['id']}"


def test_stock_pick_pack_and_closed_job(app):
    from test_stock_orders import create
    from test_fulfillment import move as stock_move
    c=app.test_client();response,_=create(app,c)
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    assert view(app,tid)['action']['label']=='Verify stock pick'
    sign_in(c,'operator')
    assert post(c,response.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==302
    assert view(app,tid)['action']['label']=='Pack job'
    assert stock_move(app,c,tid,'pack',quantity='5').status_code==302
    assert view(app,tid)['action']['label']=='Review departure'
    assert stock_move(app,c,tid,'depart',quantity='5').status_code==302
    result=view(app,tid)
    assert result['status']=='Closed' and result['action'] is None


def test_job_messages_filter_and_foreign_job(app):
    c,path=prepared(app);tid=path.split('/')[-1]
    post(c,path+'/messages/new',snippet_id='builtin:need-help')
    page=c.get('/messages?ticket='+tid)
    assert page.status_code==200 and tid.encode() in page.data
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner']).exit_code==0
    sign_in(c,'planner',tenant='beta')
    assert c.get('/messages?ticket='+tid).status_code==404
    assert c.get(path).status_code==404


def test_ticket_audit_is_collapsed(app):
    c,path=prepared(app)
    page=c.get(path)
    assert page.status_code==200
    assert b'<details class="card"><summary>Audit history' in page.data
