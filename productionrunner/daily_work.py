"""Action-oriented views over existing production and shipment ledgers."""
from collections import defaultdict
from datetime import datetime, timezone, date
from flask import g, render_template, url_for, abort, jsonify, request, session
from werkzeug.exceptions import HTTPException
from .fulfillment import progress
from .dispatch import released
from .job_plan import current
from .shipment_targets import target_for


from .job_progress import quantity_view


from .release_readiness import ticket_checks as readiness


def register(app,db,roles_required,now):
    @app.after_request
    def action_feedback(response):
        if request.method=='POST' and response.status_code==302 and request.endpoint not in {'login','logout'} and '/login' not in response.headers.get('Location',''):
            session['action_feedback']='Action completed. Review the updated details below.'
        return response

    @app.context_processor
    def feedback_context():
        return dict(action_feedback=session.pop('action_feedback',None),page_loaded=now()[11:19]+' UTC')

    @app.get('/connection-status')
    @roles_required()
    def connection_status():
        db().execute('SELECT 1').fetchone()
        response=jsonify(ok=True,checked_at=now());response.headers['Cache-Control']='no-store';return response

    @app.get('/tickets/<ticket_id>/progress')
    @roles_required()
    def job_progress(ticket_id):
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        if not ticket:abort(404)
        cancelled=db().execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchone()
        return render_template('job_progress.html',ticket=ticket,cancelled=cancelled,**quantity_view(db(),g.tenant['id'],ticket))

    @app.context_processor
    def context():return dict(release_readiness=lambda t:readiness(db(),g.tenant['id'],t))

    @app.get('/today')
    @roles_required('planner','admin','operator')
    def today():
        if 'operator' in g.roles and not {'planner', 'admin'} & set(g.roles):
            return app.view_functions['shop_floor'](today_view=True)
        tenant=g.tenant['id']
        try:day=date.fromisoformat(request.args.get('day',datetime.now(timezone.utc).date().isoformat())).isoformat()
        except ValueError:abort(400,'Choose a valid planning date.')
        groups={name:[] for name in ('Planned today','Earlier scheduled work','Due shipments','HOT jobs','Held work','Waiting on production checks','Requests needing preparation','Awaiting release','Outside returns','Ready to pack / ship')}
        tickets=db().execute('SELECT t.*,p.priority AS hot_priority,r.required_date FROM tickets t LEFT JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id LEFT JOIN intake_requests r ON r.tenant_id=t.tenant_id AND r.ticket_id=t.id WHERE t.tenant_id=? AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY p.priority IS NULL,p.priority,t.created_at',(tenant,)).fetchall()
        from .production_calendar import ordered
        tickets=ordered(db(),tenant,tickets)
        for req in db().execute("SELECT * FROM intake_requests WHERE tenant_id=? AND status IN ('preparing','approved') ORDER BY created_at",(tenant,)):
            groups['Requests needing preparation'].append(dict(title=req['pn']+' · '+str(req['id']),detail='Approve documents and create the production ticket.' if req['status']=='preparing' else 'Approved — ready to create the production ticket.',url=url_for('intake_detail',rid=req['id'])))
        from .production_calendar import assignments
        planned=assignments(db(),tenant)
        for ticket in tickets:
            d=progress(db(),tenant,ticket)
            if d['closed']:continue
            def add(group,detail,endpoint='job_progress'):
                groups[group].append(dict(title=ticket['pn']+' · '+ticket['id'],detail=detail,url=url_for(endpoint,ticket_id=ticket['id'])))
            travelers=db().execute("SELECT s.id,COALESCE(l.quantity,1) AS quantity FROM active_serial_units s LEFT JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.ticket_id=? AND COALESCE(l.scrapped,0)=0 AND NOT EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='depart')",(tenant,ticket['id'])).fetchall()
            has_units=db().execute('SELECT 1 FROM active_serial_units WHERE tenant_id=? AND ticket_id=?',(tenant,ticket['id'])).fetchone()
            planned_quantity=sum(u['quantity'] for u in (travelers if has_units else [dict(id=None,quantity=d['remaining'])]) if planned.get((ticket['id'],u['id']),planned.get((ticket['id'],None),{})).get('day')==day)
            if planned_quantity:add('Planned today',f'{planned_quantity} units planned for today. Check readiness before starting.')
            earlier=sum(u['quantity'] for u in (travelers if has_units else [dict(id=None,quantity=d['remaining'])]) if (planned.get((ticket['id'],u['id']),planned.get((ticket['id'],None),{})).get('day') or '9999-99-99')<day)
            if earlier:add('Earlier scheduled work',f'{earlier} units from earlier planned starts remain unshipped. Review progress or reschedule.')
            target=target_for(db(),tenant,ticket);due=target['ship_date'] if target and not target['met'] else ticket['required_date']
            if due and due<=day:add('Due shipments',f"{'Overdue' if due<day else 'Due today'} · {due} · {target['remaining'] if target and not target['met'] else d['remaining']} still to ship",'delivery_detail')
            if ticket['hot_priority'] is not None:add('HOT jobs',f"HOT {ticket['hot_priority']} · {d['departed']} / {ticket['quantity']} shipped")
            if ticket['state']=='held' or db().execute("SELECT 1 FROM active_serial_units s LEFT JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.ticket_id=? AND s.state='held' AND COALESCE(l.scrapped,0)=0",(tenant,ticket['id'])).fetchone():add('Held work','Review hold and disposition before continuing.','ticket_detail')
            if d['pending']:add('Waiting on production checks',f"{d['pending']} business checkpoints still open.",'delivery_detail')
            from .job_plan import first_piece_passed
            for op in db().execute('SELECT * FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by IS NULL',(tenant,ticket['id'])):
                if released(db(),tenant,ticket['id']) and not first_piece_passed(db(),tenant,ticket['id'],op['id']):add('Waiting on production checks','First-piece approval: '+op['name'],'job_plan_detail')
            if not released(db(),tenant,ticket['id']):add('Awaiting release','Review readiness and approve the Job Plan.','job_plan_detail')
            if d['available'] or d['waiting']:add('Ready to pack / ship',f"{d['available']} accepted awaiting packing · {d['waiting']} packed awaiting departure; checks and labels may still be needed.",'delivery_detail')
            for outside in db().execute('SELECT x.*,COALESCE((SELECT SUM(CASE m.kind WHEN \'send\' THEN m.quantity ELSE -m.quantity END) FROM outside_moves m WHERE m.tenant_id=x.tenant_id AND m.operation_id=x.operation_id),0) AS outstanding FROM outside_steps x WHERE x.tenant_id=? AND x.ticket_id=?',(tenant,ticket['id'])):
                if outside['outstanding']>0 and outside['due_date']<=day:add('Outside returns',f"{outside['vendor']} · {outside['outstanding']} at vendor · due {outside['due_date']}",'outside_detail')
                returned=db().execute("SELECT COALESCE(SUM(m.quantity),0) FROM outside_moves m WHERE m.tenant_id=? AND m.operation_id=? AND m.kind='receive' AND NOT EXISTS(SELECT 1 FROM outside_inspections i WHERE i.tenant_id=m.tenant_id AND i.receipt_id=m.id AND i.result='pass')",(tenant,outside['operation_id'])).fetchone()[0]
                if returned:add('Outside returns',f"{returned} returned from {outside['vendor']} — awaiting inspection approval or on hold.",'outside_detail')
        from .job_messages import threads
        messages=[dict(t) for t in threads(db(),tenant,g.user['id'],g.roles) if t['status']!='resolved']
        for m in messages:
            opened=datetime.fromisoformat(m['created_at']);opened=opened.replace(tzinfo=timezone.utc) if opened.tzinfo is None else opened
            hours=max(0,int((datetime.now(timezone.utc)-opened).total_seconds()/3600))
            m['age']=f'{hours//24}d {hours%24}h' if hours>=24 else f'{hours}h'
        return render_template('today.html',groups=groups,messages=messages,day=day)
