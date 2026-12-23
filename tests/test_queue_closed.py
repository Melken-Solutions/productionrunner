from test_workflow import app,post,rows,sign_in
from test_fulfillment import accepted,move
from productionrunner.database import connect


def test_closed_rows_follow_departure_not_acceptance_or_partial(app):
    c,tid=accepted(app)
    assert b'class="closed-job"' not in c.get('/').data
    assert move(app,c,tid,'pack',quantity='2').status_code==302
    assert move(app,c,tid,'depart',quantity='1').status_code==302
    assert b'class="closed-job"' not in c.get('/requests?view=all').data
    assert move(app,c,tid,'depart',quantity='1').status_code==302
    assert ('href="/tickets/'+tid+'"').encode() not in c.get('/').data
    for path in ['/?show_completed=yes', '/requests?view=all']:
        page=c.get(path).data
        assert b'class="closed-job"' in page and b'>Closed</span>' in page
    with connect(app.config['DATABASE']) as db:
        rec=db.execute("SELECT * FROM fulfillment_records WHERE kind='depart' ORDER BY id DESC LIMIT 1").fetchone()
        db.execute("INSERT INTO fulfillment_reversals(tenant_id,ticket_id,record_id,kind,actor_id,reason,created_at) VALUES(1,?,?,'depart',?,'Correction','2026-12-04')",(tid,rec['id'],rec['actor_id']))
    for path in ['/', '/requests?view=all']:assert b'class="closed-job"' not in c.get(path).data
    rid=rows(app,'SELECT id FROM intake_requests WHERE ticket_id=?',(tid,))[0][0]
    page=c.get('/requests/'+rid).data
    assert b'<details class="card"><summary>Request history</summary>' in page


def test_local_stock_completed_hidden_but_partial_stock_stays_visible(app):
    import json
    from productionrunner.work_queue import select
    c,tid=accepted(app)
    def visible():
        with connect(app.config['DATABASE']) as db:
            return [t['id'] for t in select(db,1,{})['tickets']]
    assert tid in visible()  # Accepted but still owed is not completed.
    with connect(app.config['DATABASE']) as db:
        user=db.execute("SELECT id FROM users WHERE username='planner'").fetchone()[0]
        for amount in (1,):
            db.execute("INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(1,?,'inventory_released','test',?,'2026-12-17')",(user,json.dumps(dict(ticket_id=tid,quantity=amount,unit_ids=[]))))
    assert tid in visible()
    with connect(app.config['DATABASE']) as db:
        db.execute("INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(1,?,'inventory_released','test',?,'2026-12-17')",(user,json.dumps(dict(ticket_id=tid,quantity=1,unit_ids=[]))))
        assert tid not in [t['id'] for t in select(db,1,{})['tickets']]
        assert tid in [t['id'] for t in select(db,1,{'show_completed':'yes'})['tickets']]
        assert select(db,2,{'show_completed':'yes'})['tickets']==[]
    page=c.get('/?show_completed=yes').data
    assert b'name="show_completed" value="yes" checked' in page
    assert b'Completed jobs hidden' in c.get('/').data
