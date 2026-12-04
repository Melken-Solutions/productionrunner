"""Audited HOT notifications; acknowledgement never starts production."""
import json
from datetime import datetime,timedelta,timezone
from flask import g,request,jsonify,abort,session
from .dispatch import released


def emit(conn,tenant,tid,event):
    if not released(conn,tenant,tid):return
    t=conn.execute('SELECT t.*,p.priority FROM tickets t JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id WHERE t.tenant_id=? AND t.id=?',(tenant,tid)).fetchone()
    if not t:return
    stations=[dict(r) for r in conn.execute('SELECT DISTINCT s.id,s.name FROM operation_assignments a JOIN stations s ON s.tenant_id=a.tenant_id AND s.id=a.station_id WHERE a.tenant_id=? AND a.ticket_id=?',(tenant,tid))]
    from .stock_orders import info
    stock=info(conn,tenant,tid)
    if stock and stock.get('station_id'):
        station=conn.execute('SELECT id,name FROM stations WHERE tenant_id=? AND id=?',(tenant,stock['station_id'])).fetchone()
        if station:stations.append(dict(station))
    event(tid,'hot_job_alert',json.dumps(dict(pn=t['pn'],quantity=t['quantity'],priority=t['priority'],stations=stations)))


def register(app,db,roles_required,now):
    def station_scope():
        value=g.tv_device['station_id'] if g.tv_device else request.values.get('station','' if request.args.get('tv')=='1' else session.get('shop_station_'+str(g.tenant['id']),''))
        if not value:return None
        try:value=int(value)
        except (TypeError,ValueError):abort(400,'Invalid station.')
        if not db().execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],value)).fetchone():abort(404)
        return value

    def alerts(station):
        cutoff=(datetime.now(timezone.utc)-timedelta(hours=24)).isoformat()
        rows=db().execute("SELECT e.*,p.priority AS current_priority,t.quantity AS current_quantity FROM events e JOIN tickets t ON t.tenant_id=e.tenant_id AND t.id=e.ticket_id JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id WHERE e.tenant_id=? AND e.action='hot_job_alert' AND e.created_at>=? AND NOT EXISTS(SELECT 1 FROM events newer WHERE newer.tenant_id=e.tenant_id AND newer.ticket_id=e.ticket_id AND newer.action='hot_job_alert' AND newer.id>e.id) AND t.state!='accepted' AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY e.id",(g.tenant['id'],cutoff)).fetchall()
        acknowledgements=set()
        for r in db().execute("SELECT detail FROM events WHERE tenant_id=? AND action='hot_alert_acknowledged' AND created_at>=?",(g.tenant['id'],cutoff)):
            d=json.loads(r['detail']);acknowledgements.add((d['alert_id'],d['station_id']))
        result=[]
        for r in rows:
            d=json.loads(r['detail']);d.update(priority=r['current_priority'],quantity=r['current_quantity']);stations={s['id'] for s in d['stations']}
            if station and stations and station not in stations:continue
            if not released(db(),g.tenant['id'],r['ticket_id']):continue
            result.append(dict(d,id=r['id'],ticket_id=r['ticket_id'],created_at=r['created_at'],acknowledged=(r['id'],station) in acknowledgements))
        return result

    @app.get('/hot-alerts')
    @roles_required('operator','planner','admin','display')
    def hot_alert_feed():
        station=station_scope()
        try:after=int(request.args['after']) if 'after' in request.args else None
        except ValueError:abort(400,'Invalid alert cursor.')
        if after is not None and after<0:abort(400)
        with db():
            db().execute('BEGIN')
            cursor=db().execute("SELECT COALESCE(MAX(id),0) FROM events WHERE tenant_id=? AND action='hot_job_alert'",(g.tenant['id'],)).fetchone()[0]
            items=[a for a in alerts(station) if a['id']<=cursor]
        from .tv_settings import settings
        is_tv=request.args.get('tv')=='1' or 'display' in g.roles
        sound=settings(db(),g.tenant['id'],g.user['id'])['hot_chime'] if is_tv else True
        return jsonify(cursor=cursor,scope=f"{g.tenant['id']}:{g.user['id']}:{station or 'shop'}",station=station,chime=sound,alerts=([a for a in items if after is not None and a['id']>after] if is_tv else [a for a in items if not a['acknowledged']]))

    @app.post('/hot-alerts/<int:ident>/acknowledge')
    @roles_required('operator','planner','admin')
    def acknowledge_hot_alert(ident):
        station=station_scope()
        with db():
            db().execute('BEGIN IMMEDIATE')
            from .intake import actor
            actor(db(),g.tenant['id'],g.user['id'],('operator','planner','admin'))
            alert=next((a for a in alerts(station) if a['id']==ident),None)
            if not alert:abort(404,'Alert unavailable for this station.')
            if not alert['acknowledged']:
                db().execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'hot_alert_acknowledged',?,?)",(g.tenant['id'],alert['ticket_id'],g.user['id'],json.dumps(dict(alert_id=ident,station_id=station)),now()))
        return jsonify(ok=True)
