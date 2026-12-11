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
    for path in ['/', '/requests?view=all']:
        page=c.get(path).data
        assert b'class="closed-job"' in page and b'>Closed</span>' in page
    with connect(app.config['DATABASE']) as db:
        rec=db.execute("SELECT * FROM fulfillment_records WHERE kind='depart' ORDER BY id DESC LIMIT 1").fetchone()
        db.execute("INSERT INTO fulfillment_reversals(tenant_id,ticket_id,record_id,kind,actor_id,reason,created_at) VALUES(1,?,?,'depart',?,'Correction','2026-12-04')",(tid,rec['id'],rec['actor_id']))
    for path in ['/', '/requests?view=all']:assert b'class="closed-job"' not in c.get(path).data
    rid=rows(app,'SELECT id FROM intake_requests WHERE ticket_id=?',(tid,))[0][0]
    page=c.get('/requests/'+rid).data
    assert b'<details class="card"><summary>Request history</summary>' in page
