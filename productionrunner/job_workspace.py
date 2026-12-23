"""Read-only job overview and role-aware links to guarded workflow screens."""
from flask import g, session, url_for
from .job_progress import quantities, load
from .fulfillment import progress
from .dispatch import released
from .job_plan import current
from .stock_orders import info as stock_info


def overview(conn, tenant, ticket, user, roles, station=None):
    tid=ticket['id'];roles=set(roles)
    from .local_stock import job
    destination=job(conn,tenant,tid) or {}
    local=destination.get('local')
    delivery=progress(conn,tenant,ticket)
    data=load(conn,tenant,[tid])[tid]
    summary=quantities(conn,tenant,ticket,delivery,data)
    cancelled=bool(conn.execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone())
    plan=current(conn,tenant,tid);stock=stock_info(conn,tenant,tid)
    source=conn.execute('SELECT source_reference,destination,required_date FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone()
    if source and destination.get('name'):
        source=dict(source,destination=destination['name']+(' · Local Stock' if local else ''))
    station_row=conn.execute('SELECT id,name FROM stations WHERE tenant_id=? AND id=? AND active=1',(tenant,station)).fetchone() if station else None
    station=station_row['id'] if station_row else None
    result=dict(summary=summary,remaining=delivery['remaining'],source=source or stock,station=station_row,stock=bool(stock),
                status='Cancelled' if cancelled else 'Closed' if delivery['closed'] else 'In progress',action=None,note='',messages=None)
    def action(label,endpoint,**args):
        result['action']=dict(label=label,url=url_for(endpoint,**args))
    def stage_here(stage):
        return not (local and stage in {'packing','shipping'}) and (not station or not plan or plan['data'].get(stage,{}).get('station_id')==station)
    def inspect(code,unit=None):
        from .inspection_policy import assessment
        if 'inspector' in roles and assessment(conn,tenant,tid,user,unit)['allowed']:
            action('Inspect traveler','inspection_work',code=code)
            return True
        return False
    if roles & {'operator','planner','admin'}:
        from .job_messages import threads
        conversations=[r for r in threads(conn,tenant,user,roles,station) if r['ticket_id']==tid]
        result['messages']=dict(open=sum(r['status']!='resolved' for r in conversations),unread=sum(bool(r['latest'] and r['latest']>r['seen']) for r in conversations))
    if local and not cancelled and not delivery['closed'] and roles & {'planner','admin'}:
        result['can_manage_stock']=True
        if delivery['stored']:
            from .stock_close import blocker
            result['stock_blocker']=blocker(conn,tenant,ticket,delivery)
    if delivery.get('short'):
        from .stock_close import closure
        result['status']='Closed short'
        result['closure']=closure(conn,tenant,tid)
    elif cancelled or delivery['closed']:
        result['note']='Historical job. Review its records below.'
    elif not released(conn,tenant,tid):
        result['status']='Awaiting release'
        result['note']='Production can begin after planner release.'
        if roles & {'planner','admin'}:action('Review readiness & release','job_plan_detail',ticket_id=tid)
    elif stock and ticket['state']=='ready':
        result['status']='Awaiting stock pick'
        if roles & {'operator','planner','admin'}:action('Verify stock pick','stock_pick',ticket_id=tid)
    else:
        if 'operator' in roles and station:
            from .station_queue import travelers
            candidates=[r for r in travelers(conn,tenant,station,ticket_id=tid) if r['status'] in {'running','paused','ready','setup','inspection'}]
            candidates.sort(key=lambda r:0 if r['status'] in {'running','paused'} else 1)
            for item in candidates:
                if item['stage']=='outside_return':
                    action('Review returned parts','outside_detail',ticket_id=tid,_anchor='return-'+str(item['receipt_id']));break
                elif item['stage']=='inspection':
                    if inspect(item['code'],item['unit_id']):break
                elif item['stage']=='packing':
                    action('Pack job','packing_work',ticket_id=tid);break
                elif item['stage']=='shipping':
                    action('Review departure','departure_work',ticket_id=tid);break
                else:
                    action('Continue station task' if item['status'] in {'running','paused'} else 'Open station task','shop_work',code=item['code']);break
        if not result['action'] and summary['inspection'] and stage_here('inspection'):
            targets=[u for u in data['units'] if not u['scrapped'] and u['state']=='awaiting_inspection']
            if not data['units']:targets=[dict(id=None)]
            for unit in targets:
                if inspect(unit['id'] or tid,unit['id']):break
        if not result['action'] and roles & {'operator','planner','admin'}:
            if delivery['available'] and stage_here('packing'):
                action('Pack job','packing_work',ticket_id=tid)
            elif delivery['waiting'] and stage_here('shipping'):
                action('Review departure','departure_work',ticket_id=tid)
            elif roles & {'planner','admin'}:
                action('Review job progress','job_progress',ticket_id=tid)
            elif station:
                action('View station queue','shop_floor',station=station)
                result['note']='No ready task for this job at your selected station. Check its progress or station queue.'
            elif summary['inspection']==delivery['remaining']:
                result['note']='Awaiting an authorized inspector under this job’s inspection policy.'
            elif summary['held']==delivery['remaining']:
                result['note']='Remaining production is on hold. Contact planning for disposition.'
            else:
                action('Choose station / traveler','shop_work',code=tid)
        if summary['inspection'] and not result['action']:
            result['note']='Awaiting an authorized inspector under this job’s inspection policy.'
    return result


def register(app,db):
    @app.context_processor
    def context():
        def workspace(ticket):
            from .admin import primary_station
            primary=primary_station(db(),g.tenant['id'],g.user['id'])
            selected=session.get('shop_station_'+str(g.tenant['id']),str(primary['id']) if primary else '')
            station=int(selected) if str(selected).isdigit() else None
            return overview(db(),g.tenant['id'],ticket,g.user['id'],g.roles,station)
        return dict(job_workspace=workspace)
