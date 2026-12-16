"""Decision-oriented results, using the same completion/departure evidence as the TV."""
import csv
import io
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from flask import abort, g, jsonify, render_template, request, Response
from .quantity_reports import records
from .fulfillment import progress_many
from .part_classification import catalog
from .work_tracking import intervals

SOURCES = {'manual':'Manual','po':'Purchase order','erp':'ERP','email':'Email','smartsheet':'Smartsheet','other':'Other','unknown':'Not recorded'}
KINDS = {'standard':'Standard','custom':'Custom','unknown':'Not classified'}
METHODS = {'production':'Build / production','inventory':'Ship from stock'}
PERIODS = {'week':'This week','last_week':'Last week','month':'This month','last_month':'Last month','year':'This year','custom':'Custom dates'}


def stamp(value):
    result = datetime.fromisoformat(value)
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result


def selection(args, moment):
    try:
        zone = ZoneInfo(args.get('tz','UTC'))
        today = moment.astimezone(zone).date()
        period = args.get('period','week')
        if period not in PERIODS: raise ValueError()
        monday = today - timedelta(days=today.weekday())
        month = today.replace(day=1)
        start, through = {
            'week':(monday,today), 'last_week':(monday-timedelta(days=7),monday-timedelta(days=1)),
            'month':(month,today), 'last_month':((month-timedelta(days=1)).replace(day=1),month-timedelta(days=1)),
            'year':(today.replace(month=1,day=1),today), 'custom':(today,today),
        }[period]
        if period == 'custom': start, through = date.fromisoformat(args.get('from','')), date.fromisoformat(args.get('to',''))
        if through < start or (through-start).days >= 366 or through > today: raise ValueError()
        midnight = lambda day: datetime.combine(day,datetime.min.time(),zone).astimezone(timezone.utc)
        begin, end = midnight(start), min(midnight(through+timedelta(days=1)),moment)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        abort(400,'Choose a valid time zone and up to 366 report days, ending no later than today.')
    filters = {key:args.get(key,'') for key in ('part_type','source','fulfillment','pn')}
    if (filters['part_type'] and filters['part_type'] not in KINDS or filters['source'] and filters['source'] not in SOURCES or filters['fulfillment'] and filters['fulfillment'] not in METHODS):
        abort(400,'Choose valid result filters.')
    return dict(zone=zone,period=period,start=start,through=through,begin=begin,end=end,filters=filters)


def build(conn,tenant,config,moment):
    begin,end = config['begin'],config['end']
    previous_begin = begin-(end-begin)
    kinds = {(r['pn'],r['revision']):r['value'] for r in catalog(conn,tenant).values()}
    tickets = [dict(r) for r in conn.execute("""SELECT t.*,r.source,r.source_reference,r.required_date,r.item_type,
        p.priority AS hot_priority,COALESCE(d.released,1) AS released,
        CASE WHEN c.ticket_id IS NULL THEN 0 ELSE 1 END AS cancelled,
        CASE WHEN EXISTS(SELECT 1 FROM events e WHERE e.tenant_id=t.tenant_id AND e.ticket_id=t.id AND e.action='stock_order_created') THEN 'inventory' ELSE 'production' END AS fulfillment
        FROM tickets t LEFT JOIN intake_requests r ON r.tenant_id=t.tenant_id AND r.ticket_id=t.id
        LEFT JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id
        LEFT JOIN ticket_dispatch d ON d.tenant_id=t.tenant_id AND d.ticket_id=t.id
        LEFT JOIN ticket_cancellations c ON c.tenant_id=t.tenant_id AND c.ticket_id=t.id WHERE t.tenant_id=?""",(tenant,))]
    choices = sorted({t['pn'] for t in tickets})
    for t in tickets:
        t.update(part_type=kinds.get((t['pn'],t['revision']),t['item_type'] or 'unknown'),source=t['source'] or 'unknown')
    filters=config['filters']
    tickets=[t for t in tickets if all(not value or t[key]==value for key,value in filters.items())]
    jobs={t['id']:t for t in tickets}
    progress=progress_many(conn,tenant,tickets)
    activity=[]; previous=dict(produced=0,shipped=0,inventory=0)
    for metric,measure in [('accepted','produced'),('shipped','shipped')]:
        for r in records(conn,tenant,metric,previous_begin.isoformat(),end.isoformat()):
            if r['ticket_id'] not in jobs: continue
            if stamp(r['recorded_at']) < begin:
                previous[measure]+=r['quantity']
                if measure=='shipped' and r['shipment_source']=='inventory':previous['inventory']+=r['quantity']
            else: activity.append(dict(r,measure=measure))
    totals=dict(produced=0,shipped=0,inventory=0,production=0)
    by_job={tid:dict(t,produced=0,shipped=0,inventory=0,remaining=progress[tid]['remaining'] if not t['cancelled'] else 0) for tid,t in jobs.items()}
    groups={key:{} for key in ('part_type','source','fulfillment','pn')}
    days={}
    cursor=config['start']
    while cursor<=config['through']:
        days[cursor.isoformat()]=dict(day=cursor.isoformat(),produced=0,shipped=0)
        cursor+=timedelta(days=1)
    for r in activity:
        t=jobs[r['ticket_id']];measure=r['measure'];qty=r['quantity']
        totals[measure]+=qty;by_job[t['id']][measure]+=qty
        days[stamp(r['recorded_at']).astimezone(config['zone']).date().isoformat()][measure]+=qty
        if measure=='shipped':
            totals[r['shipment_source']]+=qty
            if r['shipment_source']=='inventory':by_job[t['id']]['inventory']+=qty
    # Current backlog is intentionally independent of the selected activity dates.
    outside=defaultdict(int);outside_late=defaultdict(int)
    today=moment.astimezone(config['zone']).date().isoformat()
    for r in conn.execute("""SELECT x.ticket_id,x.due_date,COALESCE(SUM(CASE m.kind WHEN 'send' THEN m.quantity ELSE -m.quantity END),0) AS quantity
        FROM outside_steps x LEFT JOIN outside_moves m ON m.tenant_id=x.tenant_id AND m.operation_id=x.operation_id
        WHERE x.tenant_id=? GROUP BY x.ticket_id,x.operation_id,x.due_date""",(tenant,)):
        outside[r['ticket_id']]+=max(0,r['quantity'])
        if r['due_date'] and r['due_date']<today: outside_late[r['ticket_id']]+=max(0,r['quantity'])
    held={r[0] for r in conn.execute("SELECT DISTINCT s.ticket_id FROM active_serial_units s LEFT JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.state='held' AND COALESCE(l.scrapped,0)=0",(tenant,))}
    staged={};targets={}
    for r in conn.execute("SELECT ticket_id,action,detail FROM events WHERE tenant_id=? AND action IN ('delivery_schedule_saved','shipment_target_set') ORDER BY id",(tenant,)):
        (staged if r['action']=='delivery_schedule_saved' else targets)[r['ticket_id']]=json.loads(r['detail'])
    current=dict(jobs=0,remaining=0,overdue_jobs=0,overdue_pieces=0,hot_jobs=0,held_jobs=0,awaiting_release=0,ready_to_pack=0,packed_waiting=0,outside=0,outside_late=0,no_date=0)
    open_jobs=[]
    for t in tickets:
        d=progress[t['id']]
        if t['cancelled'] or d['closed']:continue
        due=t['required_date'] or '';overdue=0
        schedule=staged.get(t['id'])
        target=targets.get(t['id'])
        if schedule and schedule.get('shipments'):
            baseline=schedule['departed_at_start'];due=''
            for shipment in schedule['shipments']:
                baseline+=shipment['quantity']
                if baseline>d['departed']:
                    if not due:due=shipment['ship_date']
                    if shipment['ship_date']<today:overdue=max(overdue,min(d['remaining'],baseline-d['departed']))
        elif target and target['departed_at_start']+target['quantity']>d['departed']:
            due=target['ship_date']
            if due<today:overdue=min(d['remaining'],target['departed_at_start']+target['quantity']-d['departed'])
        elif due and due<today:overdue=d['remaining']
        flags=[]
        if overdue:flags.append('Overdue shipment')
        if t['hot_priority'] is not None:flags.append('HOT')
        if t['state']=='held' or t['id'] in held:flags.append('Quality hold')
        if not t['released']:flags.append('Awaiting release')
        if outside[t['id']]:flags.append('At outside vendor')
        if not due:flags.append('No ship date')
        current['jobs']+=1;current['remaining']+=d['remaining'];current['overdue_jobs']+=bool(overdue);current['overdue_pieces']+=overdue
        current['hot_jobs']+=t['hot_priority'] is not None;current['held_jobs']+='Quality hold' in flags
        current['awaiting_release']+=not t['released'];current['no_date']+=not due
        current['ready_to_pack']+=max(0,d['available']);current['packed_waiting']+=max(0,d['waiting'])
        current['outside']+=outside[t['id']];current['outside_late']+=outside_late[t['id']]
        open_jobs.append(dict(t,remaining=d['remaining'],departed=d['departed'],due=due,overdue=overdue,flags=flags,status=d['status']))
    for t in by_job.values():
        if not (t['produced'] or t['shipped'] or t['remaining']):continue
        for key in groups:
            group=groups[key].setdefault(t[key],dict(label=t[key],produced=0,shipped=0,inventory=0,remaining=0,jobs=0))
            for count in ('produced','shipped','inventory','remaining'):group[count]+=t[count]
            group['jobs']+=1
    for key,labels in [('part_type',KINDS),('source',SOURCES),('fulfillment',METHODS)]:
        for value,group in groups[key].items():group['label']=labels.get(value,value)
    stations={};reasons=defaultdict(float)
    for r in intervals(conn,tenant,moment.isoformat()):
        if r['ticket_id'] not in jobs:continue
        minutes=max(0,(min(end,r['end'])-max(begin,r['start'])).total_seconds()/60)
        if not minutes:continue
        station=stations.setdefault(r['station_id'],dict(name=r['station_name'],setup=0,production=0,machine=0,pause=0))
        station[r['category']]+=minutes
        if r['category']=='pause':reasons[r['reason'] or 'Unspecified']+=minutes
    scrap=0
    for r in conn.execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND action='lot_scrap' AND created_at>=? AND created_at<?",(tenant,begin.isoformat(),end.isoformat())):
        if r['ticket_id'] in jobs:scrap+=json.loads(r['detail'])['quantity']
    failures=0
    for table,field in [('inspections','created_at'),('unit_inspections','created_at'),('rework_cases','inspected_at')]:
        for r in conn.execute(f"SELECT ticket_id FROM {table} WHERE tenant_id=? AND result='fail' AND {field}>=? AND {field}<?",(tenant,begin.isoformat(),end.isoformat())):
            failures+=r['ticket_id'] in jobs
    rework=sum(r[0] in jobs for r in conn.execute('SELECT ticket_id FROM rework_cases WHERE tenant_id=? AND result IS NULL',(tenant,)))
    details=sorted((t for t in by_job.values() if t['produced'] or t['shipped'] or t['remaining']),key=lambda t:(-t['shipped'],-t['produced'],t['pn'],t['id']))
    return dict(totals=totals,previous=previous,current=current,groups={k:sorted(v.values(),key=lambda x:(-x['shipped'],-x['produced'],x['label'])) for k,v in groups.items()},
        jobs=details,open_jobs=sorted(open_jobs,key=lambda t:(not bool(t['overdue']),t['hot_priority'] is None,t['due'] or '9999',t['id'])),
        days=list(days.values()),stations=sorted(stations.values(),key=lambda s:-sum(s[k] for k in ('setup','production','machine'))),
        reasons=sorted(reasons.items(),key=lambda r:-r[1]),scrap=scrap,failures=failures,rework=rework,parts=choices,
        generated_at=moment.isoformat(),generated_label=moment.astimezone(config['zone']).strftime('%b %d, %Y %H:%M %Z'),comparison_start=previous_begin.astimezone(config['zone']).strftime('%b %d, %Y %H:%M'),comparison_end=begin.astimezone(config['zone']).strftime('%b %d, %Y %H:%M'))


def register(app,db,roles_required):
    def report():
        moment=datetime.now(timezone.utc);config=selection(request.args,moment)
        with db():
            db().execute('BEGIN')
            data=build(db(),g.tenant['id'],config,moment)
        return config,data

    @app.get('/management/reports')
    @roles_required('admin','management')
    def management_reports():
        return render_template('management_reports.html')

    @app.get('/management/results')
    @roles_required('admin','management')
    def management_results():
        config,data=report()
        if request.args.get('format')=='csv':
            stream=io.StringIO();writer=csv.writer(stream)
            writer.writerow(['Job','PN','Revision','Part type (current catalog)','Request source','Fulfillment','Source reference','Produced in period','Shipped in period','Shipped from stock in period','Still owed now','Cancelled','Period from','Period through','Timezone','Snapshot UTC'])
            def safe(v):
                value=str(v);return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value
            for t in data['jobs']:writer.writerow([safe(v) for v in (t['id'],t['pn'],t['revision'],t['part_type'],t['source'],t['fulfillment'],t['source_reference'] or '',t['produced'],t['shipped'],t['inventory'],t['remaining'],t['cancelled'],config['start'],config['through'],config['zone'],data['generated_at'])])
            return Response(stream.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=management-results.csv','Cache-Control':'no-store'})
        return render_template('management_results.html',config=config,data=data,periods=PERIODS,sources=SOURCES,kinds=KINDS,methods=METHODS),200,{'Cache-Control':'no-store'}

    @app.get('/management/results/data')
    @roles_required('admin','management')
    def management_results_data():
        config,data=report()
        response=jsonify(html=render_template('management_results_content.html',config=config,data=data),generated_at=data['generated_at'],totals=data['totals'],current=data['current'])
        response.headers['Cache-Control']='no-store'
        return response
