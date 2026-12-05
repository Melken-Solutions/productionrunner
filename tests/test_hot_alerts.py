import json
from test_workflow import app,sign_in,post,rows,create_ticket
from test_dispatch import setup_job,assign,release,version


def mark(app,c,path,rank='1',action='hot'):
    return post(c,path+'/priority',version=version(app,path),action=action,priority=rank)


def test_hot_release_station_target_and_acknowledgement(app):
    c,path,ops=setup_job(app)
    stations=rows(app,'SELECT id FROM stations ORDER BY id')
    for op in ops:assert assign(app,c,path,op,stations[0][0]).status_code==302
    assert mark(app,c,path).status_code==302
    assert not rows(app,"SELECT * FROM events WHERE action='hot_job_alert'")
    assert release(app,c,path).status_code==302
    feed=c.get('/hot-alerts?tv=1').json
    assert feed['alerts']==[] and not feed['chime']
    ident=feed['cursor'];assert ident>0
    assert len(c.get('/hot-alerts?tv=1&after=0').json['alerts'])==1
    assert c.get('/hot-alerts?tv=1&after='+str(ident)).json['alerts']==[]
    assert c.get('/hot-alerts?station='+str(stations[1][0])).json['alerts']==[]
    sign_in(c,'operator')
    feed=c.get('/hot-alerts?station='+str(stations[0][0])).json
    assert len(feed['alerts'])==1 and feed['alerts'][0]['priority']==1
    url='/hot-alerts/'+str(ident)+'/acknowledge'
    assert c.post(url).status_code==400
    assert post(c,url,station=str(stations[1][0])).status_code==404
    assert post(c,url,station=str(stations[0][0])).status_code==200
    assert post(c,url,station=str(stations[0][0])).status_code==200
    assert c.get('/hot-alerts?station='+str(stations[0][0])).json['alerts']==[]
    logs=rows(app,"SELECT * FROM events WHERE action='hot_alert_acknowledged'")
    assert len(logs)==1 and json.loads(logs[0]['detail'])['alert_id']==ident
    assert rows(app,'SELECT username FROM users WHERE id=?',(logs[0]['actor_id'],))[0][0]=='operator'
    assert not rows(app,'SELECT * FROM work_sessions')
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','operator','--tenant','beta','--roles','operator'])
    sign_in(c,'operator',tenant='beta');assert c.get('/hot-alerts').json['alerts']==[]
    assert post(c,url).status_code==404


def test_hot_priority_changes_and_display_permissions(app):
    c=app.test_client();sign_in(c,'planner');path=create_ticket(c).location
    assert mark(app,c,path).status_code==302
    assert len(rows(app,"SELECT * FROM events WHERE action='hot_job_alert'"))==1
    assert mark(app,c,path,rank='2').status_code==302
    assert len(rows(app,"SELECT * FROM events WHERE action='hot_job_alert'"))==1
    assert mark(app,c,path,action='normal').status_code==302
    assert c.get('/hot-alerts').json['alerts']==[]
    assert mark(app,c,path).status_code==302
    assert len(c.get('/hot-alerts').json['alerts'])==1
    from test_tv_settings import screen
    uid=screen(app,c)
    c.get('/login');assert post(c,'/login',tenant='alpha',username='shop-tv',password='screen-password-123',method='password').status_code==302
    assert c.get('/hot-alerts').status_code==200
    assert c.get('/hot-alerts').json['alerts']==[]
    ident=rows(app,"SELECT MAX(id) FROM events WHERE action='hot_job_alert'")[0][0]
    assert post(c,f'/hot-alerts/{ident}/acknowledge').status_code==403


def test_chime_setting_defaults_off_and_is_admin_controlled(app):
    from test_tv_settings import screen
    c=app.test_client();uid=screen(app,c)
    assert post(c,'/admin/tv-settings',screen=str(uid),version='0',hot_chime='yes').status_code==302
    assert c.get('/tv/data?screen='+str(uid)).json['settings']['hot_chime']
    c.get('/login');assert post(c,'/login',tenant='alpha',username='shop-tv',password='screen-password-123',method='password').status_code==302
    assert c.get('/hot-alerts').json['chime']
    assert post(c,'/admin/tv-settings',screen=str(uid),version='0',hot_chime='yes').status_code==403
