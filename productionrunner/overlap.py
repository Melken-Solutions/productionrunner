"""One confirmation advances a finished quantity, preserving the remaining traveler."""
import json
from flask import g,request,abort,redirect,url_for
from .lots import active,create
from .job_plan import current,evidence
from .serials import update_unit_state


def enabled(conn,tenant,tid):
    plan=current(conn,tenant,tid)
    from .partial_fulfillment import enabled as partials
    from .local_stock import job
    from .lots import enabled as has_lots
    if (job(conn,tenant,tid) or {}).get('local') and has_lots(conn,tenant,tid):
        return True
    return bool(plan and plan['data'].get('overlap')) or partials(conn,tenant,tid)


def register(app,db,roles_required,now,event):
    @app.context_processor
    def context():
        from .request_job_plan import get
        return dict(overlap_enabled=lambda tid:enabled(db(),g.tenant['id'],tid),
                    request_overlap_enabled=lambda rid:bool((get(db(),g.tenant['id'],rid) or {}).get('overlap')))

    @app.post('/units/<uid>/pieces-ready')
    @roles_required('operator')
    def pieces_ready(uid):
        with db():
            db().execute('BEGIN IMMEDIATE')
            from .intake import actor
            actor(db(),g.tenant['id'],g.user['id'],('operator',))
            unit=db().execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND id=?',(g.tenant['id'],uid)).fetchone()
            if not unit:abort(404)
            tenant=g.tenant['id'];tid=unit['ticket_id'];lot=active(db(),tenant,uid)
            if request.form.get('confirm')!='yes':abort(400,'Confirm the finished pieces and checks.')
            from .production_controls import require_active
            require_active(db(),tenant,tid)
            if not lot or not enabled(db(),tenant,tid):abort(409,'This job is not enabled for overlapping quantity work.')
            if unit['state'] not in ('ready','in_progress') or str(unit['version'])!=request.form.get('version'):abort(409,'Traveler changed or is not available. Reload before recording.')
            try:amount=int(request.form.get('completed_quantity',''))
            except ValueError:abort(400,'Enter a whole number of finished pieces.')
            if not 1<=amount<=lot['quantity']:abort(400,'Quantity must be within the available pieces.')
            ops=db().execute('SELECT o.* FROM operations o WHERE o.tenant_id=? AND o.ticket_id=? AND NOT EXISTS(SELECT 1 FROM unit_completions c WHERE c.tenant_id=o.tenant_id AND c.unit_id=? AND c.operation_id=o.id) ORDER BY o.sequence',(tenant,tid,uid)).fetchall()
            if not ops or str(ops[0]['id'])!=request.form.get('operation_id'):abort(409,'Only the next operation can receive these pieces.')
            op=ops[0]
            from .outside_processing import require_internal
            from .dispatch import require_dispatch,snapshot
            require_internal(db(),tenant,op['id']);require_dispatch(db(),tenant,tid,op['id'])
            from .work_tracking import open_sessions,required,finish_work,validate_timeline,clock
            sessions=[s for s in open_sessions(db(),tenant) if s['unit_id']==uid]
            started=db().execute('SELECT 1 FROM work_sessions WHERE tenant_id=? AND unit_id=? AND operation_id=?',(tenant,uid,op['id'])).fetchone()
            running=next((s for s in sessions if s['operation_id']==op['id']),None)
            if (sessions or started or required(db(),tenant)) and (not running or running['action']=='pause' or running['actor_id']!=g.user['id'] or running['mode']=='setup'):abort(409,'Start or resume your production work before recording finished pieces.')
            def linked(target):
                def log(ticket,action,detail):
                    eid=event(ticket,action,detail)
                    db().execute('INSERT INTO unit_event_links VALUES(?,?,?,?)',(tenant,tid,target,eid))
                    return eid
                return log
            partial=amount<lot['quantity'];target=uid
            if partial:
                if db().execute('SELECT 1 FROM unit_inspections WHERE tenant_id=? AND unit_id=?',(tenant,uid)).fetchone() or db().execute('SELECT 1 FROM rework_cases WHERE tenant_id=? AND unit_id=?',(tenant,uid)).fetchone():abort(409,'Inspected or reworked travelers need controlled disposition before splitting.')
                if db().execute('SELECT 1 FROM fulfillment_active_units WHERE tenant_id=? AND unit_id=?',(tenant,uid)).fetchone():abort(409,'Packed travelers cannot be split.')
                if any(uid in json.loads(r['unit_ids']) for r in db().execute('SELECT unit_ids FROM outside_moves WHERE tenant_id=? AND ticket_id=?',(tenant,tid))):abort(409,'Vendor custody history must retain its traveler. Finish this traveler together.')
                if db().execute('SELECT COUNT(*) FROM production_lots WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone()[0]>=200:abort(409,'This job has 200 quantity groups. Finish existing groups or ask the planner to review.')
                target=create(db(),tenant,tid,amount,uid)
                db().execute('UPDATE production_lots SET quantity=quantity-? WHERE tenant_id=? AND unit_id=?',(amount,tenant,uid))
                for c in db().execute('SELECT * FROM unit_completions WHERE tenant_id=? AND unit_id=?',(tenant,uid)).fetchall():
                    db().execute('INSERT INTO unit_completions VALUES(?,?,?,?,?,?)',(tenant,tid,target,c['operation_id'],c['actor_id'],c['completed_at']))
                update_unit_state(db(),unit,'in_progress')
                linked(uid)(tid,'overlap_quantity_released',json.dumps(dict(child=target,quantity=amount,remaining=lot['quantity']-amount,operation_id=op['id'])))
            evidence(db(),tenant,tid,op['id'],linked(target),target)
            ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()
            if not partial:finish_work(db(),tenant,ticket,op,g.user['id'],now(),linked(target),unit)
            db().execute('INSERT INTO unit_completions VALUES(?,?,?,?,?,?)',(tenant,tid,target,op['id'],g.user['id'],now()))
            completed=db().execute('SELECT * FROM serial_units WHERE tenant_id=? AND id=?',(tenant,target)).fetchone()
            from .quality_levels import finish_state
            update_unit_state(db(),completed,'in_progress' if len(ops)>1 else finish_state(db(),tenant,tid,linked(target),target))
            attribution=snapshot(db(),tenant,tid,op['id'],g.user['id'],now(),target,source_unit=uid)
            linked(target)(tid,'unit_operation_completed',json.dumps(dict(operation_id=op['id'],quantity=amount,source=uid,overlap=True,attribution=attribution)))
            validate_timeline(db(),tenant,clock())
        return redirect(url_for('station_work',code=uid if partial else target))
