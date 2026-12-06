import json
from test_workflow import app,post,rows,sign_in


def setup(app):
    c=app.test_client();sign_in(c,'admin')
    for name in ('Assembly','Packing'):assert post(c,'/admin/stations',name=name,reason='Test setup').status_code==302
    stations=rows(app,'SELECT id FROM stations ORDER BY id')
    sign_in(c,'planner')
    op=app.test_client();sign_in(op,'operator')
    return c,op,[r[0] for r in stations]


def choose(c,sid):
    with c.session_transaction() as s:s['shop_station_1']=str(sid)


def test_station_send_notification_quick_reply_shift_and_receipts(app):
    c,op,stations=setup(app);choose(op,stations[0])
    assert b'Send to floor' in c.get('/messages').data
    r=post(c,'/messages/new',station=str(stations[0]),snippet_id='builtin:status-update');assert r.status_code==302
    assert not rows(app,'SELECT * FROM tickets')
    assert op.get('/messages/unread').json['count']==1
    choose(op,stations[1]);assert op.get('/messages/unread').json['count']==0
    assert op.get(r.location).status_code==403
    choose(op,stations[0]);page=op.get(r.location);assert b'Working on it' in page.data
    assert op.get('/messages/unread').json['count']==0
    assert post(op,r.location,version='1',action='seen').status_code==302
    assert c.get('/messages/unread').json['count']==1
    assert b'operator' in c.get(r.location).data
    assert rows(app,'SELECT body FROM job_messages ORDER BY id DESC')[0][0].startswith('Seen')
    assert post(op,r.location,version='1',action='working').status_code==409
    assert post(op,r.location,version='2',action='working').status_code==302
    choose(op,stations[1]);assert op.get(r.location).status_code==200  # participant keeps context
    runner=app.test_cli_runner();runner.invoke(args=['set-membership','inspector','--tenant','alpha','--roles','operator,inspector'])
    relief=app.test_client();sign_in(relief,'inspector');choose(relief,stations[0])
    assert relief.get('/messages/unread').json['count']==1
    assert post(relief,r.location,version='3',action='resolved_here').status_code==302
    assert rows(app,'SELECT status FROM job_threads')[0][0]=='new'
    assert post(c,r.location,version='4',action='resolve').status_code==302


def test_job_messages_reach_route_and_final_stage_stations(app):
    from test_request_job_plan import setup as plan_setup,payload
    from test_intake import receive,decision,convert
    c,plan=plan_setup(app)
    rid=receive(c,**payload(plan)).location.split('/')[-1];assert decision(app,c,rid).status_code==302
    tid=convert(app,c,rid).location.split('/')[-1]
    original=dict(rows(app,'SELECT * FROM tickets')[0])
    r=post(c,'/messages/new',ticket_id=tid,snippet_id='builtin:job-ready');assert r.status_code==302
    op=app.test_client();sign_in(op,'operator')
    for sid in (plan['steps'][0]['station_id'],plan['packing']['station_id']):
        choose(op,sid);assert op.get('/messages/unread').json['count']==1
    assert post(op,r.location,version='1',action='clarify').status_code==302
    assert dict(rows(app,'SELECT * FROM tickets')[0])==original


def test_destination_role_tenant_and_database_guards(app):
    c,op,stations=setup(app)
    assert post(op,'/messages/new',station=str(stations[0]),snippet_id='builtin:checking').status_code==403
    assert post(c,'/messages/new',snippet_id='builtin:checking').status_code==400
    assert post(c,'/messages/new',station='999',snippet_id='builtin:checking').status_code==400
    assert c.post('/messages/new',data=dict(station=str(stations[0]),snippet_id='builtin:checking')).status_code==400
    r=post(c,'/messages/new',station=str(stations[0]),snippet_id='other',note='<script>bad</script>');assert r.status_code==302
    assert b'&lt;script&gt;' in c.get(r.location).data
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner'])
    sign_in(c,'planner',tenant='beta')
    assert c.get(r.location).status_code==404
    assert c.get('/messages/unread').json['count']==0
    assert post(c,'/messages/new',station=str(stations[0]),snippet_id='builtin:checking').status_code==400


def test_sqlite_upgrade_keeps_conversation_history(app):
    import sqlite3,pytest
    from pathlib import Path
    from productionrunner.database import is_postgres
    from productionrunner.tenancy import migrate_station_messages
    from test_request_job_plan import setup as plan_setup,payload
    from test_intake import receive,decision,convert
    if is_postgres(app.config['DATABASE']):pytest.skip('SQLite migration only')
    c,plan=plan_setup(app)
    rid=receive(c,**payload(plan)).location.split('/')[-1];decision(app,c,rid)
    tid=convert(app,c,rid).location.split('/')[-1]
    r=post(c,'/messages/new',ticket_id=tid,snippet_id='builtin:job-ready');assert r.status_code==302
    tables=('job_threads','job_messages','job_message_reads')
    with sqlite3.connect(app.config['DATABASE']) as db:
        expected={t:db.execute('SELECT * FROM '+t).fetchall() for t in tables}
        db.execute('PRAGMA legacy_alter_table=ON')
        for t in tables:
            definition=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()[0]
            objects=[r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('trigger','index') AND sql IS NOT NULL",(t,))]
            import re
            definition=re.sub(r'(ticket_id TEXT)(?! NOT NULL)',r'\1 NOT NULL',definition)
            db.execute(definition.replace(t,t+'_old',1));db.execute(f'INSERT INTO {t}_old SELECT * FROM {t}')
            db.execute('DROP TABLE '+t);db.execute(f'ALTER TABLE {t}_old RENAME TO {t}')
            for sql in objects:db.execute(sql)
        db.commit()
        assert any(r[1]=='ticket_id' and r[3] for r in db.execute('PRAGMA table_info(job_threads)'))
        migrate_station_messages(db,Path('productionrunner/schema.sql').read_text())
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        for t in tables:assert db.execute('SELECT * FROM '+t).fetchall()==expected[t]
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE job_messages SET body='changed'")
    assert post(c,'/messages/new',station=str(plan['packing']['station_id']),snippet_id='builtin:status-update').status_code==302


def test_live_activity_is_scoped_and_read_receipts_never_move_back(app):
    c,op,stations=setup(app);choose(op,stations[0])
    r=post(c,'/messages/new',station=str(stations[0]),snippet_id='builtin:status-update')
    feed=r.location+'/activity';read=r.location+'/read'
    data=op.get(feed).json
    assert data['version']==1 and 'Please send an update' in data['html']
    assert op.get('/messages/unread').json['count']==1  # fetching is not reading
    first=data['latest']
    assert post(op,read,last=str(first)).status_code==204
    assert op.get('/messages/unread').json['count']==0
    assert post(c,r.location,version='1',action='reply',snippet_id='builtin:contact-me').status_code==302
    latest=op.get(feed).json
    assert latest['version']==2 and latest['latest']>first
    assert post(op,read,last=str(latest['latest'])).status_code==204
    assert post(op,read,last=str(first)).status_code==204
    assert op.get('/messages/unread').json['count']==0
    assert post(op,read,last='99999').status_code==400
    assert op.post(read,data={'last':str(first)}).status_code==400
    choose(op,stations[1]);assert op.get(feed).status_code==403
    assert post(op,read,last=str(first)).status_code==403
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner'])
    sign_in(c,'planner',tenant='beta');assert c.get(feed).status_code==404


def test_contextual_packing_choices_and_existing_job_threads(app):
    from test_request_job_plan import setup as plan_setup,payload
    from test_intake import receive,decision,convert
    c,plan=plan_setup(app)
    rid=receive(c,**payload(plan)).location.split('/')[-1];decision(app,c,rid)
    tid=convert(app,c,rid).location.split('/')[-1]
    r=post(c,'/messages/new',ticket_id=tid,snippet_id='builtin:job-ready')
    op=app.test_client();sign_in(op,'operator');choose(op,plan['packing']['station_id'])
    page=op.get(f'/tickets/{tid}/messages/new?context=packing')
    assert b'data-snippet-choice="builtin:need-labels"' in page.data
    assert b'Open conversations for this job (1)' in page.data
    assert r.location.encode() in page.data
    assert post(op,f'/tickets/{tid}/messages/new',snippet_id='builtin:need-labels').status_code==302
