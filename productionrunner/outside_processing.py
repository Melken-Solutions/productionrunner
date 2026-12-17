"""Planner-defined vendor operations with immutable custody and inspection evidence."""
import json
import re
from datetime import date, datetime, timezone
from flask import abort, g, request, render_template, redirect, url_for, session
from .intake import actor
from .dispatch import released


def step(conn, tenant, operation):
    return conn.execute('SELECT * FROM outside_steps WHERE tenant_id=? AND operation_id=?', (tenant, operation)).fetchone()


def require_internal(conn, tenant, operation):
    if step(conn, tenant, operation):
        abort(409, 'Use outside processing send, receive and independent inspection for this operation.')


def ledger(conn, tenant, operation):
    moves = [dict(r) for r in conn.execute('SELECT m.*,u.username FROM outside_moves m JOIN users u ON u.id=m.actor_id WHERE m.tenant_id=? AND m.operation_id=? ORDER BY m.id', (tenant, operation))]
    po_records={}
    for r in conn.execute("SELECT detail FROM events WHERE tenant_id=? AND action='outside_send' AND ticket_id IN (SELECT ticket_id FROM outside_steps WHERE tenant_id=? AND operation_id=?) ORDER BY id",(tenant,tenant,operation)):
        d=json.loads(r['detail'])
        if d.get('operation_id')==operation:po_records[d.get('record_id')]=d.get('purchase_order','')
    waived={}
    for row in conn.execute("SELECT e.detail,e.created_at,u.username FROM events e JOIN users u ON u.id=e.actor_id WHERE e.tenant_id=? AND e.action='outside_receipt_released_without_qc' AND e.ticket_id IN (SELECT ticket_id FROM outside_steps WHERE tenant_id=? AND operation_id=?)",(tenant,tenant,operation)):
        detail=json.loads(row['detail']);waived[detail['receipt_id']]=dict(result='pass',qc_waived=True,notes='QC not required; receipt recorded',username=row['username'],created_at=row['created_at'])
    for m in moves:
        m['purchase_order']=po_records.get(m['id'],'')
        m['units'] = json.loads(m['unit_ids'])
        m['inspection'] = conn.execute('SELECT i.*,u.username FROM outside_inspections i JOIN users u ON u.id=i.actor_id WHERE i.tenant_id=? AND i.receipt_id=? ORDER BY i.id DESC LIMIT 1', (tenant, m['id'])).fetchone()
        if not m['inspection'] and m['id'] in waived:m['inspection']=waived[m['id']]
        m['received'] = sum(r['quantity'] for r in moves if r['parent_id'] == m['id'])
        if m['kind'] == 'send':
            receipts = [r for r in moves if r['parent_id'] == m['id']]
            end = datetime.fromisoformat(receipts[-1]['created_at']) if m['received'] == m['quantity'] else datetime.now(timezone.utc)
            m['elapsed_days'] = round((end-datetime.fromisoformat(m['created_at'])).total_seconds()/86400, 1)
    return moves


def status(conn, tenant, operation, unit=None, include_vendor=True, moves=None):
    plan = step(conn, tenant, operation)
    if not plan:
        return ''
    moves = ledger(conn, tenant, operation) if moves is None else moves
    from .lots import quantity as lot_quantity
    def amount(m): return lot_quantity(conn,tenant,unit) * int(unit in m['units']) if unit else m['quantity']
    sent = sum(amount(m) for m in moves if m['kind']=='send')
    received = sum(amount(m) for m in moves if m['kind']=='receive')
    failed = sum(amount(m) for m in moves if m['kind']=='receive' and m['inspection'] and m['inspection']['result']=='fail')
    pending = sum(amount(m) for m in moves if m['kind']=='receive' and not m['inspection'])
    accepted = sum(amount(m) for m in moves if m['kind']=='receive' and m['inspection'] and m['inspection']['result']=='pass')
    parts = []
    if include_vendor and sent > received:
        overdue = ' · OVERDUE' if plan['due_date'] < datetime.now(timezone.utc).date().isoformat() else ''
        parts.append(f"At outside vendor: {sent-received} · {plan['vendor']} · due {plan['due_date']}{overdue}")
    if failed: parts.append(f'Outside inspection HOLD: {failed}')
    if accepted: parts.append(f'Outside processing accepted: {accepted}')
    if pending: parts.append(f'Outside inspection pending: {pending}')
    return ' / '.join(parts) or f"Outside processing · {plan['vendor']} · {plan['service']}"


RETURN_CHECKS = {
    'checks_passed': 'All specified return checks passed; no measured values required',
    'measurements': 'Measured results recorded',
    'recorded': 'Completed check sheet referenced',
    'damage': 'Hold — damaged parts',
    'finish': 'Hold — finish or vendor work does not meet requirements',
    'quantity': 'Hold — wrong parts or quantity discrepancy',
    'other': 'Other findings',
}


def inspection_blocker(conn, tenant, ticket_id, receipt, shipment, user):
    """The same independence rule explains the screen and protects the write."""
    if user in {receipt['actor_id'], shipment['actor_id']}:
        return 'A different inspector must approve this return because you sent or received it.'
    from .work_tracking import contributed
    for uid in receipt['units'] or [None]:
        if contributed(conn, tenant, ticket_id, uid, user):
            return 'A different inspector must approve this return because you worked on its production.'
        query = ('SELECT 1 FROM unit_completions WHERE tenant_id=? AND unit_id=? AND actor_id=?' if uid
                 else 'SELECT 1 FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by=?')
        if conn.execute(query, (tenant, uid or ticket_id, user)).fetchone():
            return 'A different inspector must approve this return because you worked on its production.'
    return ''


def return_measurements_required(conn, tenant, ticket_id, op, plan):
    from .job_plan import current
    job_plan=current(conn,tenant,ticket_id)
    cfg=job_plan['data']['operations'].get(str(op),{}) if job_plan else {}
    criteria=plan['inspection_requirements']+' '+cfg.get('criteria','')
    return bool(cfg.get('measurements_required') or re.search(
        r'(?:record|document|capture)\s+(?:the\s+|actual\s+)?(?:measured|measurements|dimensions|numeric)',criteria,re.I))


def return_workspace(conn, tenant, ticket_id, operations, user):
    pending=[];accepted=[]
    for op in operations:
        plan=step(conn,tenant,op['id'])
        if not plan:continue
        moves=ledger(conn,tenant,op['id'])
        shipments={m['id']:m for m in moves if m['kind']=='send'}
        for receipt in (m for m in moves if m['kind']=='receive'):
            if receipt['inspection'] and receipt['inspection']['result']=='pass':
                accepted.append(receipt)
            else:
                pending.append(dict(op=op,plan=plan,receipt=receipt,measurements_required=return_measurements_required(conn,tenant,ticket_id,op['id'],plan),
                    blocker=inspection_blocker(conn,tenant,ticket_id,receipt,shipments[receipt['parent_id']],user)))
    return dict(pending_returns=pending,accepted_returns=accepted)


def return_inspection_evidence(form):
    choice=form.get('return_check','');result=form.get('result')
    details=form.get('plan_evidence','').strip()
    if choice not in RETURN_CHECKS or result not in {'pass','fail'}:
        abort(400,'Choose Accept or Hold and the return inspection result.')
    if result=='pass' and choice not in {'checks_passed','measurements','recorded'}:
        abort(400,'Resolve the findings before accepting these returned parts, or choose Hold.')
    if result=='fail' and choice not in {'damage','finish','quantity','other'}:
        abort(400,'Choose the reason these returned parts need to stay on hold.')
    if choice in {'measurements','recorded','other'} and not details:
        abort(400,'Enter the measured results, check-sheet reference or other findings.')
    notes=RETURN_CHECKS[choice]+(': '+details if details else '')
    if len(notes)>4000:abort(400,'Keep inspection evidence within 4000 characters.')
    evidence_form=form.copy()
    evidence_form['verification_result']=choice if result=='pass' else 'other'
    evidence_form['plan_evidence']=details if result=='pass' else notes
    return notes,evidence_form


def register_outside(app, db, roles_required, now, lock_ticket, event):
    def ticket(tid):
        row = db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],tid)).fetchone()
        if not row: abort(404)
        return row

    def operations(tid):
        return db().execute('SELECT * FROM operations WHERE tenant_id=? AND ticket_id=? ORDER BY sequence',(g.tenant['id'],tid)).fetchall()

    def text(name, maximum=1000):
        value = request.form.get(name,'').strip()
        if not value or len(value)>maximum: abort(400, f'Provide {name.replace("_"," ")} (up to {maximum} characters).')
        return value

    def log(tid, action, detail, units=()):
        for uid in units or [None]:
            eid = event(tid, action, json.dumps(dict(detail, unit_id=uid)))
            if uid:
                db().execute('INSERT INTO unit_event_links VALUES(?,?,?,?)',(g.tenant['id'],tid,uid,eid))

    @app.context_processor
    def context():
        return dict(outside_step=lambda op:step(db(),g.tenant['id'],op['id']), outside_status=lambda op,uid=None:status(db(),g.tenant['id'],op['id'],uid), outside_plans=lambda t:db().execute('SELECT * FROM outside_steps WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],t['id'])).fetchall())

    @app.get('/tickets/<ticket_id>/outside')
    @roles_required()
    def outside_detail(ticket_id):
        t=ticket(ticket_id)
        ops=operations(ticket_id)
        return render_template('outside.html',ticket=t,operations=ops,return_checks=RETURN_CHECKS,**return_workspace(db(),g.tenant['id'],ticket_id,ops,g.user['id']),ledger=lambda op:ledger(db(),g.tenant['id'],op['id']),units=db().execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND ticket_id=? ORDER BY serial',(g.tenant['id'],ticket_id)).fetchall())

    @app.get('/outside/returns')
    @roles_required('planner','admin','operator','inspector')
    def outside_returns():
        items=[]; at_vendor=[]
        tenant=g.tenant['id']
        for t in db().execute("SELECT DISTINCT t.* FROM tickets t JOIN outside_moves m ON m.tenant_id=t.tenant_id AND m.ticket_id=t.id WHERE t.tenant_id=? AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY t.created_at,t.id",(tenant,)):
            ops=operations(t['id'])
            for op in ops:
                plan=step(db(),tenant,op['id'])
                if not plan:continue
                moves=ledger(db(),tenant,op['id'])
                for shipment in moves:
                    if shipment['kind']!='send' or shipment['quantity']<=shipment['received']:continue
                    returned={uid for m in moves if m['parent_id']==shipment['id'] for uid in m['units']}
                    units=[u for u in db().execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND ticket_id=? ORDER BY serial',(tenant,t['id'])) if u['id'] in shipment['units'] and u['id'] not in returned]
                    at_vendor.append(dict(ticket=t,op=op,plan=plan,shipment=shipment,units=units,remaining=shipment['quantity']-shipment['received']))
            for item in return_workspace(db(),tenant,t['id'],ops,g.user['id'])['pending_returns']:
                items.append(dict(item,ticket=t))
        at_vendor.sort(key=lambda item:(item['plan']['due_date'],item['shipment']['id']))
        return render_template('outside_returns.html',items=items,at_vendor=at_vendor)

    @app.post('/tickets/<ticket_id>/outside/<int:operation_id>/plan')
    @roles_required('planner','admin')
    def outside_plan(ticket_id,operation_id):
        with db():
            t=lock_ticket(ticket_id);actor(db(),g.tenant['id'],g.user['id'])
            if released(db(),g.tenant['id'],ticket_id) or t['state']!='ready': abort(409,'Configure outside processing before releasing the ticket.')
            op=next((o for o in operations(ticket_id) if o['id']==operation_id),None)
            if not op:abort(404)
            if request.form.get('mode')=='internal':
                db().execute('DELETE FROM outside_steps WHERE tenant_id=? AND operation_id=?',(g.tenant['id'],operation_id))
                from .materials import require_service
                require_service(db(),g.tenant['id'],ticket_id)
                db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id))
                log(ticket_id,'outside_plan_removed',dict(operation_id=operation_id))
                return redirect(url_for('outside_detail',ticket_id=ticket_id))
            vendor=text('vendor',200);service=text('service',200);instructions=text('instructions',4000);criteria=text('inspection_requirements',4000)
            from .vendors import validate
            validate(db(),g.tenant['id'],vendor,service)
            due=request.form.get('due_date','')
            try: due=date.fromisoformat(due).isoformat()
            except ValueError:abort(400,'Choose a valid expected return date.')
            reference=request.form.get('reference','').strip()
            if len(reference)>200:abort(400,'Reference is too long.')
            db().execute('INSERT INTO outside_steps VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(operation_id) DO UPDATE SET vendor=excluded.vendor,service=excluded.service,instructions=excluded.instructions,inspection_requirements=excluded.inspection_requirements,due_date=excluded.due_date,reference=excluded.reference',(g.tenant['id'],ticket_id,operation_id,vendor,service,instructions,criteria,due,reference))
            from .materials import require_service
            require_service(db(),g.tenant['id'],ticket_id)
            db().execute('DELETE FROM operation_assignments WHERE tenant_id=? AND operation_id=?',(g.tenant['id'],operation_id))
            db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id))
            log(ticket_id,'outside_plan_saved',dict(operation_id=operation_id,vendor=vendor,service=service,instructions=instructions,inspection_requirements=criteria,due_date=due,reference=reference))
        return redirect(url_for('outside_detail',ticket_id=ticket_id))

    @app.post('/tickets/<ticket_id>/outside/<int:operation_id>/<action>')
    @roles_required('planner','admin','operator','inspector')
    def outside_action(ticket_id,operation_id,action):
        with db():
            t=lock_ticket(ticket_id)
            actor(db(),g.tenant['id'],g.user['id'],('inspector',) if action=='inspect' else ('planner','admin','operator'))
            plan=step(db(),g.tenant['id'],operation_id)
            if not plan or plan['ticket_id']!=ticket_id:abort(404)
            if not released(db(),g.tenant['id'],ticket_id):abort(409,'Planner must release the ticket first.')
            op=next(o for o in operations(ticket_id) if o['id']==operation_id)
            moves=ledger(db(),g.tenant['id'],operation_id)
            units=db().execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchall()
            evidence_form=None
            if action=='inspect' and request.form.get('touch_return')=='yes':
                notes,evidence_form=return_inspection_evidence(request.form)
            else:
                from .quality_levels import level
                notes=('Physical return recorded; return QC not required.' if action=='receive' and level(db(),g.tenant['id'],ticket_id)!='full' and not request.form.get('notes','').strip() else text('notes',4000))
            stamp=now();ids=[]
            purchase_order=request.form.get('purchase_order',plan['reference'] or '').strip()
            if len(purchase_order)>200 or any(ord(ch)<32 for ch in purchase_order):abort(400,'Purchase Order Number must be at most 200 characters without control characters.')
            if action in {'send','receive'}:
                parent=None
                if action=='receive':
                    parent=next((m for m in moves if m['kind']=='send' and str(m['id'])==request.form.get('shipment_id')),None)
                    if not parent:abort(400,'Choose a shipment from this operation.')
                if units:
                    serials=(request.form.getlist('return_serial') if action=='receive' and 'return_serial' in request.form else request.form.get('serials','').splitlines())
                    serials=[s.strip() for s in serials if s.strip()]
                    selected=[u for u in units if u['serial'] in serials]
                    if not serials or len(set(serials))!=len(serials) or len(selected)!=len(serials):abort(400,'Enter exact unique serial numbers belonging to this ticket.')
                    from .lots import quantity as lot_quantity,active
                    ids=[u['id'] for u in selected]
                    for uid in ids:active(db(),g.tenant['id'],uid)
                    quantity=sum(lot_quantity(db(),g.tenant['id'],uid) for uid in ids)
                else:
                    try:quantity=int(request.form.get('quantity',''))
                    except ValueError:abort(400,'Enter a whole quantity.')
                    if not 1<=quantity<=t['quantity']:abort(400,'Quantity is out of range.')
                if action=='send':
                    if units:
                        sent={uid for m in moves if m['kind']=='send' for uid in m['units']}
                        if sent.intersection(ids):abort(409,'A selected serial has already been sent for this operation.')
                        for u in selected:
                            prior=db().execute('SELECT 1 FROM operations o WHERE o.tenant_id=? AND o.ticket_id=? AND o.sequence<? AND NOT EXISTS(SELECT 1 FROM unit_completions c WHERE c.tenant_id=o.tenant_id AND c.operation_id=o.id AND c.unit_id=?)',(g.tenant['id'],ticket_id,op['sequence'],u['id'])).fetchone()
                            if prior or u['state'] not in {'ready','in_progress'}:abort(409,'Complete prior operations for every selected unit first.')
                    elif t['state'] not in {'ready','in_progress'} or any(o['sequence']<op['sequence'] and not o['completed_by'] for o in operations(ticket_id)):
                        abort(409,'Complete prior operations before sending this batch.')
                    if sum(m['quantity'] for m in moves if m['kind']=='send')+quantity>t['quantity']:abort(409,'Cannot send more than the ticket quantity.')
                else:
                    receipts=[m for m in moves if m['parent_id']==parent['id']]
                    received={uid for m in receipts for uid in m['units']}
                    if units and (not set(ids)<=set(parent['units']) or received.intersection(ids)):abort(409,'Receive only outstanding serials from this shipment.')
                    if sum(m['quantity'] for m in receipts)+quantity>parent['quantity']:abort(409,'Receipt exceeds the outstanding shipment quantity.')
                row=db().execute('INSERT INTO outside_moves(tenant_id,ticket_id,operation_id,kind,parent_id,quantity,unit_ids,actor_id,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(g.tenant['id'],ticket_id,operation_id,action,parent['id'] if parent else None,quantity,json.dumps(ids),g.user['id'],notes,stamp))
                log(ticket_id,'outside_'+action,dict(operation_id=operation_id,record_id=row.lastrowid,purchase_order=purchase_order if action=='send' else parent.get('purchase_order',''),quantity=quantity,serials=serials if units else [],notes=notes),ids)
                from .quality_levels import level
                if action=='receive' and level(db(),g.tenant['id'],ticket_id)!='full':
                    log(ticket_id,'outside_receipt_released_without_qc',dict(receipt_id=row.lastrowid,operation_id=operation_id,quantity=quantity,level=level(db(),g.tenant['id'],ticket_id)),ids)
                    advance_return(db(),g.tenant['id'],t,operation_id,ids,parent['actor_id'],stamp,event)
                if action=='send':
                    if units:
                        from .serials import update_unit_state
                        for u in selected:update_unit_state(db(),u,'in_progress')
                    else:db().execute("UPDATE tickets SET state='in_progress' WHERE tenant_id=? AND id=?",(g.tenant['id'],ticket_id))
            elif action=='inspect':
                receipt=next((m for m in moves if m['kind']=='receive' and str(m['id'])==request.form.get('receipt_id')),None)
                if not receipt:abort(400,'Choose a receipt from this operation.')
                if receipt['inspection'] and receipt['inspection']['result']=='pass':abort(409,'This receipt was already accepted.')
                result=request.form.get('result')
                if result not in {'pass','fail'}:abort(400,'Choose pass or fail.')
                shipment=next(m for m in moves if m['id']==receipt['parent_id'])
                user=g.user['id'];ids=receipt['units']
                blocker=inspection_blocker(db(),g.tenant['id'],ticket_id,receipt,shipment,user)
                if blocker:abort(403,blocker)
                if evidence_form is not None and result=='pass' and request.form.get('return_check')=='checks_passed' and return_measurements_required(db(),g.tenant['id'],ticket_id,operation_id,plan):
                    abort(400,'This return requires recorded measurements. Enter the results or completed check-sheet reference.')
                from .job_plan import evidence
                evidence(db(),g.tenant['id'],ticket_id,operation_id,event,unit=ids,passing=result=='pass',form=evidence_form)
                row=db().execute('INSERT INTO outside_inspections(tenant_id,ticket_id,receipt_id,result,actor_id,notes,created_at) VALUES(?,?,?,?,?,?,?)',(g.tenant['id'],ticket_id,receipt['id'],result,user,notes,stamp))
                log(ticket_id,'outside_inspection_'+result,dict(operation_id=operation_id,receipt_id=receipt['id'],inspection_id=row.lastrowid,notes=notes),ids)
                if result=='pass':
                    advance_return(db(),g.tenant['id'],t,operation_id,ids,shipment['actor_id'],stamp,event)
            else:abort(400,'Unknown outside processing action.')
            db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id))
        if action=='inspect':session['outside_feedback']='Returned parts accepted. Open Continue job to see the next available step.' if result=='pass' else 'Return placed on hold. These parts cannot continue until reinspection passes.'
        elif action=='receive':
            from .quality_levels import level
            session['outside_feedback']='Return recorded. Continue to the next operation.' if level(db(),g.tenant['id'],ticket_id)!='full' else 'Return recorded. An independent inspector must approve these parts before work continues.'
        if action=='receive' and request.form.get('return_to')=='outside_returns':
            return redirect(url_for('outside_returns'))
        return redirect(url_for('outside_detail',ticket_id=ticket_id))


def advance_return(conn,tenant,ticket,operation_id,ids,actor_id,stamp,event):
    from .serials import update_unit_state
    from .quality_levels import finish_state
    tid=ticket['id']
    if ids:
        for uid in ids:
            conn.execute('INSERT INTO unit_completions VALUES(?,?,?,?,?,?)',(tenant,tid,uid,operation_id,actor_id,stamp))
            unit=conn.execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND id=?',(tenant,uid)).fetchone()
            remaining=conn.execute('SELECT 1 FROM operations o WHERE o.tenant_id=? AND o.ticket_id=? AND NOT EXISTS(SELECT 1 FROM unit_completions c WHERE c.tenant_id=o.tenant_id AND c.operation_id=o.id AND c.unit_id=?)',(tenant,tid,uid)).fetchone()
            update_unit_state(conn,unit,'in_progress' if remaining else finish_state(conn,tenant,tid,event,uid))
    else:
        accepted=sum(m['quantity'] for m in ledger(conn,tenant,operation_id) if m['kind']=='receive' and m['inspection'] and m['inspection']['result']=='pass')
        if accepted==ticket['quantity']:
            conn.execute('UPDATE operations SET completed_by=?,completed_at=? WHERE tenant_id=? AND id=?',(actor_id,stamp,tenant,operation_id))
            remaining=conn.execute('SELECT 1 FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by IS NULL',(tenant,tid)).fetchone()
            conn.execute('UPDATE tickets SET state=? WHERE tenant_id=? AND id=?',('in_progress' if remaining else finish_state(conn,tenant,tid,event),tenant,tid))
