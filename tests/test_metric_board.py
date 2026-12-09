from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from test_workflow import app,post,rows,sign_in
from productionrunner.metric_board import periods,totals
from productionrunner.database import connect


def test_period_boundaries_week_month_year_and_dst():
    spans={label:(a,b) for label,a,b in periods(datetime(2027,1,1,15,tzinfo=timezone.utc),ZoneInfo('America/New_York'))}
    assert spans['This week'][0].isoformat()=='2026-12-28T05:00:00+00:00'
    assert spans['Last month'][0].isoformat()=='2026-12-01T05:00:00+00:00'
    assert spans['Last month'][1]==spans['This year'][0]
    spans={label:(a,b) for label,a,b in periods(datetime(2026,3,9,15,tzinfo=timezone.utc),ZoneInfo('America/New_York'))}
    assert (spans['Last week'][1]-spans['Last week'][0]).total_seconds()==167*3600


def test_board_counts_accepted_not_operations_and_scopes_tenant(app):
    from test_lots import setup,accept
    c,tid,units,ops=setup(app,total=100,size=50)
    accept(app,c,units[0]['id'],ops)
    with connect(app.config['DATABASE']) as db:
        result=totals(db,1,datetime.now(timezone.utc),ZoneInfo('UTC'))
        assert result[-1]['produced']==50 and result[-1]['stock']==0
        assert all(r['produced']==0 for r in totals(db,2,datetime.now(timezone.utc),ZoneInfo('UTC')))
    response=c.get('/tv/metrics/data?tz=America/New_York')
    assert response.status_code==200 and response.headers['Cache-Control']=='no-store'
    assert response.json['periods'][-1]['produced']==50
    assert 'ticket_id' not in response.text and 'username' not in response.text
    assert c.get('/tv/metrics/data?tz=invalid').status_code==400


def test_stock_departures_are_separate(app):
    from test_stock_orders import create
    from test_fulfillment import move
    c=app.test_client();response,_=create(app,c)
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    sign_in(c,'operator')
    assert post(c,response.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==302
    assert move(app,c,tid,'pack',quantity='3').status_code==302
    assert move(app,c,tid,'depart',quantity='2').status_code==302
    data=c.get('/tv/metrics/data').json['periods'][-1]
    assert (data['produced'],data['stock'],data['shipped'])==(0,2,2)


def test_paired_metric_board_remote_switch_and_revocation(app):
    from test_tv_devices import pair
    tv,admin,d=pair(app)
    path='/admin/tv-devices/'+d['id']
    assert tv.get('/tv/metrics').location=='/tv/board'
    assert post(admin,path,action='save',version='1',name='Results',station='metrics').status_code==302
    assert tv.get('/tv/board').location=='/tv/metrics'
    assert tv.get('/tv/metrics').status_code==200
    assert tv.get('/tv/metrics/data?seen_version=2').json['device']['version']==2
    assert rows(app,'SELECT applied_version FROM tv_devices')[0][0]==2
    assert b'Team results' in admin.get('/admin/tv-devices').data
    assert post(admin,path,action='save',version='2',name='Queue',station='').status_code==302
    assert tv.get('/tv/metrics/data').json['redirect']=='/tv/board'
    assert post(admin,path,action='revoke',version='3').status_code==302
    assert tv.get('/tv/metrics/data').status_code==302
    assert app.test_client().get('/tv/metrics').status_code==302
