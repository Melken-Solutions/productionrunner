"""Display-safe aggregate results using the quantity report's event definitions."""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from flask import g,request,abort,jsonify,render_template,redirect,url_for
from .quantity_reports import records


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
    def stamp(row):
        value=datetime.fromisoformat(row['recorded_at'])
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    output=[]
    for label,a,b in spans:
        p=[r for r in produced if a<=stamp(r)<b];s=[r for r in shipped if a<=stamp(r)<b]
        output.append(dict(label=label,produced=sum(r['quantity'] for r in p),
            stock=sum(r['quantity'] for r in s if r['shipment_source']=='inventory'),shipped=sum(r['quantity'] for r in s),
            start=a.astimezone(zone).date().isoformat(),end=(b-timedelta(microseconds=1)).astimezone(zone).date().isoformat()))
    return output


def register(app,db,roles_required,now):
    @app.get('/tv/metrics')
    @roles_required()
    def metric_board():
        from .tv_devices import metric_device
        if g.tv_device and not metric_device(db(),g.tenant['id'],g.tv_device['id']):return redirect(url_for('tv_board'))
        return render_template('metric_board.html')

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
            result=totals(db(),g.tenant['id'],moment,zone)
        response=jsonify(periods=result,timezone=str(zone),generated_at=moment.isoformat(),device=device)
        response.headers['Cache-Control']='no-store'
        return response
