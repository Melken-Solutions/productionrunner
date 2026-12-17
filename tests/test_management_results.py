from datetime import datetime,timezone,timedelta
import json
import pytest
from test_workflow import app,sign_in,post,rows
from productionrunner.database import connect
from productionrunner.management_results import build,selection


def result(app,tenant=1,**filters):
    moment=datetime.now(timezone.utc)
    with connect(app.config['DATABASE']) as db:
        return build(db,tenant,selection(dict(period='year',**filters),moment),moment)


def test_partial_output_backlog_and_catalog_classification(app):
    from test_lots import setup,accept,move
    from productionrunner.part_classification import record
    c,tid,units,ops=setup(app,total=100,size=50)
    accept(app,c,units[0]['id'],ops)
    sign_in(c,'operator')
    assert move(app,c,tid,units[0]['id'],'pack').status_code==302
    assert move(app,c,tid,units[0]['id'],'depart').status_code==302
    with connect(app.config['DATABASE']) as db:
        part=db.execute('SELECT id FROM part_revisions WHERE tenant_id=1').fetchone()[0]
        actor=db.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
        record(db,1,part,actor,'custom',datetime.now(timezone.utc).isoformat())
    data=result(app)
    assert data['totals']==dict(produced=50,shipped=50,inventory=0,production=50)
    assert data['current']['remaining']==50
    assert data['groups']['part_type'][0]['label']=='Custom'
    assert result(app,part_type='standard')['totals']['produced']==0
    assert result(app,tenant=2)['current']['jobs']==0
    assert not result(app,tenant=2)['jobs']
    sign_in(c,'admin')
    assert c.get('/management/results').status_code==200
    feed=c.get('/management/results/data?period=year')
    assert feed.status_code==200 and feed.headers['Cache-Control']=='no-store'
    assert feed.json['totals']==data['totals']
    assert b'Management results' in c.get('/admin').data


def test_stock_source_independent_reversal_and_export(app):
    from test_stock_orders import create
    from test_fulfillment import move
    c=app.test_client();response,payload=create(app,c,source='smartsheet',source_reference='=unsafe')
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    sign_in(c,'operator')
    assert post(c,response.location,version='1',identity='yes',quantity='yes',condition='yes').status_code==302
    assert move(app,c,tid,'pack',quantity='5').status_code==302
    assert move(app,c,tid,'depart',quantity='2').status_code==302
    data=result(app,source='smartsheet',fulfillment='inventory')
    assert data['totals']==dict(produced=0,shipped=2,inventory=2,production=0)
    assert data['current']['remaining']==3 and data['current']['packed_waiting']==3
    assert not result(app,source='erp')['jobs']
    assert not result(app,fulfillment='production')['jobs']
    sign_in(c,'admin');csv=c.get('/management/results?period=year&format=csv')
    assert csv.status_code==200 and b"'=unsafe" in csv.data and tid.encode() in csv.data
    with connect(app.config['DATABASE']) as db:
        row=db.execute("SELECT * FROM fulfillment_records WHERE kind='depart'").fetchone()
        db.execute("INSERT INTO fulfillment_reversals(tenant_id,ticket_id,record_id,kind,actor_id,reason,created_at) VALUES(1,?,?,'depart',?,'Correction',?)",(tid,row['id'],row['actor_id'],datetime.now(timezone.utc).isoformat()))
    data=result(app)
    assert data['totals']['shipped']==0 and data['current']['remaining']==5


def test_staged_due_quantity_and_current_separate_from_period(app):
    from test_stock_orders import create
    c=app.test_client();create(app,c)
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    now=datetime.now(timezone.utc);today=now.date()
    with connect(app.config['DATABASE']) as db:
        actor=db.execute("SELECT id FROM users WHERE username='planner'").fetchone()[0]
        schedule=dict(departed_at_start=0,shipments=[dict(quantity=2,ship_date=str(today-timedelta(days=1))),dict(quantity=3,ship_date=str(today+timedelta(days=1)))])
        db.execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(1,?,?,'delivery_schedule_saved',?,?)",(tid,actor,json.dumps(schedule),now.isoformat()))
    with connect(app.config['DATABASE']) as db:
        data=build(db,1,selection(dict(period='last_month'),now),now)
    assert data['totals']['produced']==0 and data['current']['remaining']==5
    assert data['current']['overdue_pieces']==2 and data['open_jobs'][0]['overdue']==2


@pytest.mark.parametrize('user',['operator','inspector','planner','viewer'])
def test_results_are_admin_only(app,user):
    c=app.test_client();sign_in(c,user)
    for path in ('/management/results','/management/results/data','/management/results?format=csv'):
        assert c.get(path).status_code==403


def test_dates_validation_and_dst(app):
    from werkzeug.exceptions import BadRequest
    moment=datetime(2026,3,10,12,tzinfo=timezone.utc)
    cfg=selection(dict(period='custom',**{'from':'2026-03-08','to':'2026-03-08'},tz='America/New_York'),moment)
    assert (cfg['end']-cfg['begin']).total_seconds()==23*3600
    for values in [dict(tz='bad'),dict(period='bad'),dict(source='bad'),dict(period='custom',**{'from':'2026-03-11','to':'2026-03-12'}),dict(period='custom',**{'from':'2020-01-01','to':'2026-01-01'})]:
        with pytest.raises(BadRequest):selection(values,moment)


def test_station_intervals_clipped_and_pause_reason(app):
    from test_work_tracking import setup,act,advance
    c,tid,code,ops=setup(app)
    assert act(app,c,code,'start').status_code==302
    advance(app,10);assert act(app,c,code,'pause',reason='Machine issue').status_code==302
    advance(app,5);assert act(app,c,code,'resume').status_code==302
    advance(app,20);assert act(app,c,code,'stop',reason='Shift end').status_code==302
    now=datetime(2030,1,1,13,tzinfo=timezone.utc)
    cfg=selection(dict(period='custom',**{'from':'2030-01-01','to':'2030-01-01'}),now)
    with connect(app.config['DATABASE']) as db:data=build(db,1,cfg,now)
    assert data['stations'][0]['production']==30
    assert data['stations'][0]['pause']==5
    assert data['reasons']==[('Machine issue',5)]


def test_recorded_scrap_and_held_work(app):
    from test_lots import setup,action
    c,tid,units,ops=setup(app,total=100,size=50)
    sign_in(c,'operator');assert action(app,c,units[0]['id'],'hold').status_code==302
    assert result(app)['current']['held_jobs']==1
    sign_in(c,'admin');assert action(app,c,units[0]['id'],'scrap').status_code==302
    data=result(app)
    assert data['scrap']==50 and data['current']['held_jobs']==0
    assert data['current']['remaining']==100


def test_vendor_custody_is_not_customer_shipping(app):
    from test_outside_processing import ready,act,last
    c,path,ops=ready(app)
    assert act(app,c,path,ops[0],'send',quantity='2').status_code==302
    data=result(app)
    assert data['current']['outside']==2 and data['current']['outside_late']==2
    assert data['totals']['shipped']==0
    assert act(app,c,path,ops[0],'receive',quantity='1',shipment_id=last(app,'send')).status_code==302
    assert result(app)['current']['outside']==1


def test_quality_failures_and_open_rework(app):
    from test_production_controls import held_batch,authorize
    c,path=held_batch(app)
    assert authorize(c,path).status_code==302
    data=result(app)
    assert data['failures']==1 and data['rework']==1
    assert data['totals']['produced']==0


def test_excel_pdf_exports_filters_and_safe_cells(app):
    import io
    from openpyxl import load_workbook
    from test_stock_orders import create
    c=app.test_client();create(app,c,source='smartsheet',source_reference='=unsafe')
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    sign_in(c,'admin')
    response=c.get('/management/results?period=year&source=smartsheet&format=xlsx')
    assert response.status_code==200 and response.headers['Cache-Control']=='no-store'
    wb=load_workbook(io.BytesIO(response.data));ws=wb['Job totals']
    assert ws['A2'].value==tid and ws['G2'].value=="'=unsafe" and ws['G2'].data_type=='s'
    assert isinstance(ws['K2'].value,int) and ws.freeze_panes=='C2'
    empty=load_workbook(io.BytesIO(c.get('/management/results?period=year&source=erp&format=xlsx').data))
    assert empty['Job totals'].max_row==1
    pdf=c.get('/management/results?period=year&source=smartsheet&format=pdf')
    assert pdf.status_code==200 and pdf.data.startswith(b'%PDF-')
    assert pdf.mimetype=='application/pdf' and 'attachment;' in pdf.headers['Content-Disposition']
    assert c.get('/management/results?format=invalid').status_code==400
    for role in ('planner','operator','viewer'):
        sign_in(c,role)
        for fmt in ('xlsx','pdf'):
            assert c.get('/management/results?format='+fmt).status_code==403
