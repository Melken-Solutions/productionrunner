import pytest
from test_workflow import app,sign_in,post,rows
from test_priority import setup_queue,priority


def bulk(app,c,ids,**kwargs):
    data=dict(job=ids,priority='2',return_to='/requests?view=all&sort=oldest')
    for tid in ids:data['version_'+tid]=str(rows(app,'SELECT version FROM tickets WHERE id=?',(tid,))[0][0])
    data.update(kwargs)
    return post(c,'/tickets/bulk-hot',**data)


def test_bulk_changes_audit_age_and_noop(app):
    c,ids=setup_queue(app)
    assert priority(c,ids[0],'1').status_code==302
    since=rows(app,'SELECT hot_since FROM ticket_priorities')[0][0]
    r=bulk(app,c,ids)
    assert r.status_code==302 and r.location=='/requests?view=all&sort=oldest'
    assert len(rows(app,'SELECT * FROM ticket_priorities WHERE priority=2'))==3
    assert rows(app,'SELECT hot_since FROM ticket_priorities WHERE ticket_id=?',(ids[0],))[0][0]==since
    assert len(rows(app,"SELECT * FROM events WHERE action='priority_changed'"))==4
    assert bulk(app,c,ids).status_code==302
    assert len(rows(app,"SELECT * FROM events WHERE action='priority_changed'"))==4
    assert b'3 selected jobs are HOT 2' in c.get(r.location).data


def test_bulk_atomic_stale_and_permissions(app):
    c,ids=setup_queue(app)
    assert bulk(app,c,ids,**{'version_'+ids[-1]:'0'}).status_code==409
    assert not rows(app,'SELECT * FROM ticket_priorities')
    sign_in(c,'operator');assert bulk(app,c,ids).status_code==403
    assert b'Mark multiple jobs HOT' not in c.get('/').data
    sign_in(c,'admin')
    assert c.post('/tickets/bulk-hot',data={'job':ids}).status_code==400
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    assert runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin']).exit_code==0
    sign_in(c,'admin','beta');assert bulk(app,c,ids).status_code==409
    assert not rows(app,'SELECT * FROM ticket_priorities')


@pytest.mark.parametrize('values',[[],['x']*101,['x','x']])
def test_bulk_bounds(app,values):
    c,ids=setup_queue(app)
    assert post(c,'/tickets/bulk-hot',job=values,priority='1').status_code==400


def test_closed_cancelled_and_bad_rank(app):
    from test_fulfillment import accepted,move
    c,tid=accepted(app)
    assert move(app,c,tid,'pack',quantity='2').status_code==302
    assert move(app,c,tid,'depart',quantity='2').status_code==302
    sign_in(c,'planner');assert bulk(app,c,[tid]).status_code==409
    assert b'Select '+tid.encode()+b' for HOT' not in c.get('/').data
    c,ids=setup_queue(app);sign_in(c,'admin')
    assert post(c,f'/tickets/{ids[0]}/cancel',version='1',reason='Test',confirm='yes').status_code==302
    assert bulk(app,c,ids).status_code==409
    assert bulk(app,c,[ids[1]],priority='0').status_code==400
    r=bulk(app,c,[ids[1]],return_to='https://example.com');assert r.location=='/'


def test_bulk_released_jobs_emit_alerts_once(app):
    from test_dispatch import setup_job,assign,release
    c,path,ops=setup_job(app)
    station=rows(app,'SELECT id FROM stations ORDER BY id')[0][0]
    for op in ops:assert assign(app,c,path,op,station).status_code==302
    assert release(app,c,path).status_code==302
    tid=path.split('/')[-1]
    assert bulk(app,c,[tid]).status_code==302
    assert len(rows(app,"SELECT * FROM events WHERE action='hot_job_alert'"))==1
    assert bulk(app,c,[tid],priority='1').status_code==302
    assert len(rows(app,"SELECT * FROM events WHERE action='hot_job_alert'"))==1
