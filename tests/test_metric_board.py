from datetime import datetime,timezone,timedelta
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


def test_stock_receipts_are_not_shipments_or_new_production(app):
    import json
    from productionrunner.inventory import audit
    from test_fulfillment import accepted
    c,tid=accepted(app)
    with connect(app.config['DATABASE']) as db:
        receipt_at=db.execute("SELECT created_at FROM inspections WHERE ticket_id=? AND result='pass'",(tid,)).fetchone()[0]
        moment=datetime.fromisoformat(receipt_at)+timedelta(microseconds=1)
        before=totals(db,1,moment,ZoneInfo('UTC'))[-1]
        audit(db,1,1,'inventory_released',dict(ticket_id=tid,quantity=2,unit_ids=[]),receipt_at)
        after=totals(db,1,moment,ZoneInfo('UTC'))
        assert after[0]['received_stock']==2 and after[1]['received_stock']==0
        assert after[-1]['shipped']==0 and after[-1]['production_shipped']==0
        assert after[-1]['produced']==before['produced']
        assert totals(db,2,moment,ZoneInfo('UTC'))[-1]['received_stock']==0


def test_organization_board_settings_permissions_and_validation(app):
    from productionrunner.metric_board import settings
    c=app.test_client();sign_in(c,'operator')
    assert c.get('/admin/team-results').status_code==403
    sign_in(c,'admin');assert b'Received into local stock' in c.get('/admin/team-results').data
    payload=dict(version='0',columns=['produced','received_stock','production_shipped','stock'],periods=['This week','This month'])
    assert post(c,'/admin/team-results',**payload).status_code==302
    assert post(c,'/admin/team-results',**payload).status_code==409
    data=c.get('/tv/metrics/data').json
    assert len(data['periods'])==2
    assert [x['key'] for x in data['columns']]==['produced','received_stock','stock','production_shipped']
    with connect(app.config['DATABASE']) as db:
        assert settings(db,2)['columns']==['produced','stock','shipped']
    payload['version']=str(data['settings_version'])
    assert post(c,'/admin/team-results',**(payload|dict(columns=[]))).status_code==400
    assert post(c,'/admin/team-results',**(payload|dict(columns=['produced','received_stock','stock','production_shipped','shipped']))).status_code==400
    assert post(c,'/admin/team-results',**(payload|dict(periods=['invalid']))).status_code==400


def test_best_week_calendar_boundaries_ties_and_new_record(monkeypatch):
    from productionrunner import metric_board as board
    moment=datetime(2026,3,16,16,tzinfo=timezone.utc)
    entries=[dict(quantity=10,recorded_at='2026-03-02T12:00:00+00:00'),
             dict(quantity=10,recorded_at='2026-03-09T12:00:00+00:00'),
             dict(quantity=10,recorded_at='2026-03-16T13:00:00+00:00')]
    monkeypatch.setattr(board,'records',lambda *args:entries)
    result=board.best_week(None,1,moment,ZoneInfo('America/New_York'),'produced')
    assert (result['start'],result['end'],result['quantity'],result['new_record'])==('2026-03-02','2026-03-08',10,False)
    entries.append(dict(quantity=1,recorded_at='2026-03-16T14:00:00+00:00'))
    assert board.best_week(None,1,moment,ZoneInfo('America/New_York'),'produced')['new_record']
    # 00:30 UTC on Monday is still Sunday at FLM, even after DST starts.
    entries.append(dict(quantity=20,recorded_at='2026-03-16T00:30:00+00:00'))
    result=board.best_week(None,1,moment,ZoneInfo('America/New_York'),'produced')
    assert result['start']=='2026-03-09' and result['quantity']==30 and not result['new_record']
    assert board.best_week(None,1,moment,ZoneInfo('UTC'),'produced')['new_record']
    entries[:]=[dict(quantity=3,recorded_at='2026-03-16T14:00:00+00:00')]
    assert board.best_week(None,1,moment,ZoneInfo('UTC'),'produced')['quantity'] is None
    assert board.best_week(None,1,moment,ZoneInfo('UTC'),'') is None


def test_best_week_receipts_and_tenant_scope(app):
    from productionrunner.metric_board import best_week
    from productionrunner.inventory import audit
    with connect(app.config['DATABASE']) as db:
        audit(db,1,1,'inventory_released',dict(ticket_id='example',quantity=550),'2026-12-10T12:00:00+00:00')
        audit(db,1,1,'inventory_adjusted',dict(delta=9999),'2026-12-10T12:00:00+00:00')
        moment=datetime(2026,12,17,16,tzinfo=timezone.utc)
        result=best_week(db,1,moment,ZoneInfo('America/New_York'),'received_stock')
        assert result['quantity']==550 and result['start']=='2026-12-07'
        assert best_week(db,2,moment,ZoneInfo('UTC'),'received_stock')['quantity'] is None


def test_best_week_configuration_and_timezone(app):
    c=app.test_client();sign_in(c,'admin')
    payload=dict(version='0',columns=['produced'],periods=['This week'],best_metric='produced',timezone='America/New_York')
    assert post(c,'/admin/team-results',**(payload|dict(best_metric='invalid'))).status_code==400
    assert post(c,'/admin/team-results',**(payload|dict(timezone='invalid'))).status_code==400
    assert post(c,'/admin/team-results',**payload).status_code==302
    data=c.get('/tv/metrics/data?tz=Asia/Tokyo').json
    assert data['timezone']=='America/New_York' and data['best_week']['metric']=='produced'
    assert post(c,'/admin/team-results',**(payload|dict(version=str(data['settings_version']),best_metric=''))).status_code==302
    assert c.get('/tv/metrics/data').json['best_week'] is None
