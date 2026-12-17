"""Display-safe aggregate results using the quantity report's event definitions."""
import json
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError,available_timezones
from flask import g,request,abort,jsonify,render_template,redirect,url_for
from .quantity_reports import records



METRICS={
 'produced':('Total produced','Accepted production, including completion without QC. Stock receipts are not additional production.'),
 'received_stock':('Received into local stock','Finished production released into available local inventory, counted on the receipt date. Not a shipment.'),
 'stock':('Shipped from stock','Physical departures from stock-picking jobs.'),
 'production_shipped':('Shipped from production','Physical departures directly from production jobs.'),
 'shipped':('Total shipped','All physical departures. Includes both shipment columns; do not add them to this total.')}
PERIODS=('This week','Last week','This month','Last month','This year')


def settings(conn,tenant):
    row=conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='metric_board_settings_saved' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    if row:return dict(dict(best_metric='',timezone='UTC') | json.loads(row['detail'])['settings'],version=row['id'])
    from .inventory import config
    columns=['produced','received_stock','stock','shipped'] if config(conn,tenant) else ['produced','stock','shipped']
    return dict(columns=columns,periods=list(PERIODS),best_metric='',timezone='UTC',version=0)


def presentation(config):
    return [dict(key=key,label=METRICS[key][0],description=METRICS[key][1]) for key in config['columns']]


def periods(moment,zone):
    today=moment.astimezone(zone).date()
    week=today-timedelta(days=today.weekday());month=today.replace(day=1)
    last_month=(month-timedelta(days=1)).replace(day=1)
    def midnight(day):return datetime.combine(day,datetime.min.time(),zone).astimezone(timezone.utc)
    return [(label,midnight(start),end) for label,start,end in (
        ('This week',week,moment),('Last week',week-timedelta(days=7),midnight(week)),
        ('This month',month,moment),('Last month',last_month,midnight(month)),
        ('This year',today.replace(month=1,day=1),moment))]


def totals(conn,tenant,moment,zone):
    spans=periods(moment,zone);start=min(p[1] for p in spans).isoformat()
    end=moment.isoformat()
    produced=records(conn,tenant,'accepted',start,end);shipped=records(conn,tenant,'shipped',start,end)
    receipts=[dict(quantity=json.loads(r['detail'])['quantity'],recorded_at=r['created_at']) for r in conn.execute("SELECT detail,created_at FROM auth_events WHERE tenant_id=? AND action='inventory_released' AND created_at>=? AND created_at<?",(tenant,start,end))]
    def stamp(row):
        value=datetime.fromisoformat(row['recorded_at'])
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    output=[]
    for label,a,b in spans:
        p=[r for r in produced if a<=stamp(r)<b];s=[r for r in shipped if a<=stamp(r)<b]
        output.append(dict(label=label,produced=sum(r['quantity'] for r in p),
            received_stock=sum(r['quantity'] for r in receipts if a<=stamp(r)<b),
            production_shipped=sum(r['quantity'] for r in s if r['shipment_source']=='production'),
            stock=sum(r['quantity'] for r in s if r['shipment_source']=='inventory'),shipped=sum(r['quantity'] for r in s),
            start=a.astimezone(zone).date().isoformat(),end=(b-timedelta(microseconds=1)).astimezone(zone).date().isoformat()))
    return output


def best_week(conn,tenant,moment,zone,metric):
    """Calendar-week record from recorded history; ties keep the earliest week."""
    if not metric:return None
    if metric=='received_stock':
        entries=[dict(quantity=json.loads(r['detail'])['quantity'],recorded_at=r['created_at']) for r in conn.execute("SELECT detail,created_at FROM auth_events WHERE tenant_id=? AND action='inventory_released' AND created_at<?",(tenant,moment.isoformat()))]
    else:
        entries=records(conn,tenant,'accepted' if metric=='produced' else 'shipped','0001',moment.isoformat())
        if metric in {'stock','production_shipped'}:
            source='inventory' if metric=='stock' else 'production'
            entries=[r for r in entries if r['shipment_source']==source]
    today=moment.astimezone(zone).date();current=today-timedelta(days=today.weekday())
    weeks={}
    for row in entries:
        stamp=datetime.fromisoformat(row['recorded_at'])
        if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
        if stamp>=moment:continue
        day=stamp.astimezone(zone).date();week=day-timedelta(days=day.weekday())
        weeks[week]=weeks.get(week,0)+row['quantity']
    completed=[week for week in weeks if week<current and weeks[week]>0]
    result=dict(metric=metric,label=METRICS[metric][0],timezone=str(zone),current_quantity=weeks.get(current,0),new_record=False,quantity=None,start=None,end=None)
    if not completed:return result
    winner=min(completed,key=lambda week:(-weeks[week],week))
    result.update(quantity=weeks[winner],start=winner.isoformat(),end=(winner+timedelta(days=6)).isoformat())
    if weeks.get(current,0)>weeks[winner]:
        result.update(new_record=True,quantity=weeks[current],start=current.isoformat(),end=(current+timedelta(days=6)).isoformat())
    return result


def register(app,db,roles_required,now):
    @app.route('/admin/team-results',methods=['GET','POST'])
    @roles_required('admin')
    def metric_board_admin():
        if request.method=='POST':
            columns=request.form.getlist('columns');chosen=request.form.getlist('periods')
            if not 1<=len(columns)<=4 or len(set(columns))!=len(columns) or any(k not in METRICS for k in columns):
                abort(400,'Choose one to four result columns.')
            if not chosen or len(set(chosen))!=len(chosen) or any(k not in PERIODS for k in chosen):
                abort(400,'Choose at least one valid time period.')
            metric=request.form.get('best_metric','');zone=request.form.get('timezone','UTC')
            if metric and metric not in METRICS:abort(400,'Choose a valid best-week metric or Hide.')
            if zone not in available_timezones():abort(400,'Choose a valid organization time zone.')
            data=dict(columns=[k for k in METRICS if k in columns],periods=[k for k in PERIODS if k in chosen],best_metric=metric,timezone=zone)
            with db():
                db().execute('BEGIN IMMEDIATE')
                from .intake import actor
                actor(db(),g.tenant['id'],g.user['id'],('admin',))
                before=settings(db(),g.tenant['id'])
                if request.form.get('version')!=str(before['version']):abort(409,'Board settings changed. Reload before saving.')
                from .inventory import audit
                audit(db(),g.tenant['id'],g.user['id'],'metric_board_settings_saved',dict(settings=data,before=before),now())
            return redirect(url_for('metric_board_admin',saved='yes'))
        return render_template('metric_board_settings.html',settings=settings(db(),g.tenant['id']),metrics=METRICS,period_choices=PERIODS,timezones=sorted(available_timezones()))

    @app.get('/tv/metrics')
    @roles_required()
    def metric_board():
        from .tv_devices import metric_device
        if g.tv_device and not metric_device(db(),g.tenant['id'],g.tv_device['id']):return redirect(url_for('tv_board'))
        config=settings(db(),g.tenant['id'])
        return render_template('metric_board.html',columns=presentation(config),selected_periods=config['periods'])

    @app.get('/tv/metrics/data')
    @roles_required()
    def metric_board_data():
        from .tv_devices import heartbeat,metric_device
        device=heartbeat(db(),now)
        if g.tv_device and not metric_device(db(),g.tenant['id'],g.tv_device['id']):
            return jsonify(redirect=url_for('tv_board'),device=device)
        try:zone=ZoneInfo(request.args.get('tz','UTC'))
        except (ZoneInfoNotFoundError,ValueError):abort(400,'Choose a valid time zone.')
        moment=datetime.now(timezone.utc)
        with db():
            db().execute('BEGIN')
            config=settings(db(),g.tenant['id'])
            if config['best_metric']:zone=ZoneInfo(config['timezone'])
            record=best_week(db(),g.tenant['id'],moment,zone,config['best_metric'])
            result=[p for p in totals(db(),g.tenant['id'],moment,zone) if p['label'] in config['periods']]
        response=jsonify(best_week=record,periods=result,columns=presentation(config),settings_version=config['version'],timezone=str(zone),generated_at=moment.isoformat(),device=device)
        response.headers['Cache-Control']='no-store'
        return response
