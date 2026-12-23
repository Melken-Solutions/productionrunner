"""Physical packing/departure ledger, separate from manufacturing acceptance."""
import json
from flask import abort, g, redirect, render_template, request, session, url_for
from .admin import epoch


def progress(conn, tenant, ticket):
    totals = {r['kind']: r['qty'] for r in conn.execute('SELECT kind,SUM(quantity) AS qty FROM fulfillment_active_records WHERE tenant_id=? AND ticket_id=? GROUP BY kind', (tenant, ticket['id']))}
    units = conn.execute('SELECT COUNT(*) AS total,SUM(CASE WHEN s.state=\'accepted\' AND COALESCE(l.scrapped,0)=0 THEN COALESCE(l.quantity,1) ELSE 0 END) AS accepted FROM active_serial_units s LEFT JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.ticket_id=?', (tenant, ticket['id'])).fetchone()
    pending = conn.execute('SELECT COUNT(*) FROM fulfillment_checks c WHERE tenant_id=? AND ticket_id=? AND NOT EXISTS(SELECT 1 FROM fulfillment_check_results r WHERE r.tenant_id=c.tenant_id AND r.check_id=c.id)', (tenant, ticket['id'])).fetchone()[0]
    from .inventory import released
    from .stock_close import closure
    stored=released(conn,tenant).get(ticket['id'],0)
    short=(closure(conn,tenant,ticket['id']) or {}).get('short',0) if stored else 0
    return _progress(ticket, totals, units, pending,stored,short)


def progress_many(conn, tenant, tickets):
    """Load queue totals without per-ticket round trips."""
    tickets=list(tickets)
    if not tickets:return {}
    totals={}
    for r in conn.execute('SELECT ticket_id,kind,SUM(quantity) AS qty FROM fulfillment_active_records WHERE tenant_id=? GROUP BY ticket_id,kind',(tenant,)):
        totals.setdefault(r['ticket_id'],{})[r['kind']]=r['qty']
    units={r['ticket_id']:r for r in conn.execute("SELECT s.ticket_id,COUNT(*) AS total,SUM(CASE WHEN s.state='accepted' AND COALESCE(l.scrapped,0)=0 THEN COALESCE(l.quantity,1) ELSE 0 END) AS accepted FROM active_serial_units s LEFT JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? GROUP BY s.ticket_id",(tenant,))}
    pending={r['ticket_id']:r['total'] for r in conn.execute('SELECT ticket_id,COUNT(*) AS total FROM fulfillment_checks c WHERE tenant_id=? AND NOT EXISTS(SELECT 1 FROM fulfillment_check_results r WHERE r.tenant_id=c.tenant_id AND r.check_id=c.id) GROUP BY ticket_id',(tenant,))}
    # Keep the TV refresh at four reads for any number of jobs.
    stored,shorts={},{}
    for row in conn.execute(
        "SELECT NULL AS ticket_id,detail FROM auth_events WHERE tenant_id=? AND action='inventory_released' "
        "UNION ALL SELECT ticket_id,detail FROM events WHERE tenant_id=? AND action='stock_closed_short'",
        (tenant,tenant)):
        detail=json.loads(row['detail'])
        if row['ticket_id'] is None:
            tid=detail['ticket_id']
            stored[tid]=stored.get(tid,0)+detail['quantity']
        else:
            shorts[row['ticket_id']]=detail['short']
    return {t['id']:_progress(t,totals.get(t['id'],{}),units.get(t['id'],dict(total=0,accepted=0)),pending.get(t['id'],0),stored.get(t['id'],0),shorts.get(t['id'],0)) for t in tickets}


def _progress(ticket, totals, units, pending,stored=0,short=0):
    packed, departed = totals.get('pack', 0), totals.get('depart', 0)
    accepted = (units['accepted'] or 0) if units['total'] else (ticket['quantity'] if ticket['state'] == 'accepted' else 0)
    closed = departed+stored+short == ticket['quantity']
    status = 'Departed / closed' if closed else ('Partially departed' if departed else ('Ready for dispatch' if packed == ticket['quantity'] and not pending else ('Packed / checkpoints pending' if packed == ticket['quantity'] else ('Packing' if packed else ('Awaiting packing' if accepted else 'Production pending')))))
    if stored:status='In stock / completed' if closed and not departed else 'Shipped / stored — closed' if closed else 'Partly stored / remaining work'
    if short:status='Closed short'
    return dict(short=short,stored=stored,packed=packed, departed=departed, remaining=ticket['quantity']-departed-stored-short, accepted=accepted, available=accepted-packed-stored, waiting=packed-departed, serial=bool(units['total']), pending=pending, closed=closed, status=status)



def packing_checks(conn,tenant,tid):
    from .job_plan import current
    plan=current(conn,tenant,tid)
    from .quality_levels import level
    if level(conn,tenant,tid)=='none':return plan,[]
    checks=['Correct part and revision','Quantity checked; parts have no visible damage','Packaging protects the parts','Package identification and required documents are correct']
    if plan:checks.extend(line.strip() for line in plan['data']['packing']['criteria'].splitlines() if line.strip())
    return plan,checks


def packing_evidence(conn,tenant,tid,form=None):
    form=request.form if form is None else form
    plan,checks=packing_checks(conn,tenant,tid)
    if form.get('packing_plan_id')!=str(plan['id'] if plan else 0):abort(409,'The packing plan changed. Reload and review it.')
    if any(form.get(f'packing_check_{i}')!='pass' for i in range(len(checks))):abort(400,'Resolve all packing checks before confirming packed.')
    return json.dumps(dict(checks=[dict(check=item,result='pass') for item in checks],notes=form.get('notes','').strip()))


def departure_checks(conn,tenant,tid):
    from .job_plan import current
    plan=current(conn,tenant,tid)
    from .quality_levels import level
    if level(conn,tenant,tid)=='none':return plan,[]
    checks=['Correct packed parts and quantity','Destination and shipment reference verified','Labels and required documents are correct','Packaging is intact and shipment is approved to leave']
    if plan:checks.extend(line.strip() for line in plan['data']['shipping']['criteria'].splitlines() if line.strip())
    return plan,checks


def departure_evidence(conn,tenant,tid,form=None):
    form=request.form if form is None else form
    plan,checks=departure_checks(conn,tenant,tid)
    if form.get('departure_plan_id')!=str(plan['id'] if plan else 0):abort(409,'The departure plan changed. Reload and review it.')
    if any(form.get(f'departure_check_{i}')!='pass' for i in range(len(checks))):abort(400,'Resolve every departure check before recording departure.')
    return json.dumps(dict(checks=[dict(check=item,result='pass') for item in checks],notes=form.get('notes','').strip()))

def record_movement(conn,tenant,user,ticket,kind,form,now,event,*,notes='',destination='',reference='',method=''):
    """Shared quantity/evidence ledger write; caller owns authorization, lock and dispatch gate."""
    ticket_id=ticket['id']
    state=progress(conn,tenant,ticket)
    touch_pack=kind=='pack' and form.get('touch_packing')=='yes'
    touch_depart=kind=='depart' and form.get('touch_departure')=='yes'
    from .lots import pending_checks
    if pending_checks(conn,tenant,ticket_id,form.getlist('unit_id'),kind):
        abort(409, 'Complete the required checkpoints for the selected lots and stage first.')
    if touch_depart:
        departure_result=departure_evidence(conn,tenant,ticket_id,form)
        notes=notes or ('Physical departure confirmed; QC not required.' if not departure_checks(conn,tenant,ticket_id)[1] else 'Departure checks passed; physical departure confirmed.')
        event(ticket_id,'departure_checks_recorded',departure_result)
    if touch_pack:
        pack_evidence=packing_evidence(conn,tenant,ticket_id,form)
        notes=notes or ('Physical packing confirmed; QC not required.' if not packing_checks(conn,tenant,ticket_id)[1] else 'Packing checks passed; physical packing confirmed.')
        event(ticket_id,'packing_checks_recorded',pack_evidence)
    from .job_plan import evidence
    evidence(conn,tenant,ticket_id,'packing' if kind=='pack' else 'shipping',event,form=form)
    selected = form.getlist('unit_id')
    serial_names = []
    if state['serial']:
        if not selected or len(set(selected)) != len(selected):
            abort(400, 'Select distinct serial units.')
        from .inventory import stored_units
        stored_ids=stored_units(conn,tenant)
        for uid in selected:
            if uid in stored_ids:abort(409,'This traveler was received into shelf stock. Create a stock shipment instead.')
            unit = conn.execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND ticket_id=? AND id=?', (tenant, ticket_id, uid)).fetchone()
            if not unit:
                abort(404)
            if unit['state'] != 'accepted':
                abort(409, 'Only accepted serial units can be packed or depart.')
            done = {r[0] for r in conn.execute('SELECT kind FROM fulfillment_active_units WHERE tenant_id=? AND unit_id=?', (tenant, uid))}
            if kind in done or (kind == 'depart' and 'pack' not in done):
                abort(409, 'Unit already recorded or not yet packed.')
            serial_names.append(unit['serial'])
        from .lots import quantity as lot_quantity
        quantity = sum(lot_quantity(conn,tenant,uid) for uid in selected)
    else:
        if selected:
            abort(400, 'Batch tickets use quantities, not serial travelers.')
        try:
            quantity = int(form.get('quantity', ''))
        except ValueError:
            abort(400, 'Enter a whole quantity.')
        if ticket['state'] != 'accepted':
            abort(409, 'Batch inspection must pass before packing or departure.')
    limit = state['available'] if kind == 'pack' else state['waiting']
    if not 1 <= quantity <= limit:
        abort(409, 'Quantity exceeds accepted/unpacked or packed/undeparted units.')
    from .inventory import guard_departure
    guard_departure(conn,tenant,ticket_id,quantity)
    stamp = now()
    record = conn.execute('INSERT INTO fulfillment_records(tenant_id,ticket_id,kind,quantity,destination,reference,method,notes,serials,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)', (tenant, ticket_id, kind, quantity, destination, reference, method, notes, json.dumps(serial_names), user, stamp))
    for uid in selected:
        conn.execute('INSERT INTO fulfillment_unit_entries VALUES(?,?,?,?,?)', (tenant, ticket_id, record.lastrowid, uid, kind))
    event(ticket_id, 'units_packed' if kind == 'pack' else 'units_departed', json.dumps(dict(record_id=record.lastrowid, quantity=quantity, serials=serial_names, destination=destination, reference=reference, method=method, notes=notes)))
    if selected:
        # The existing link table permits one unit per event; keep each unit's history explicit.
        for uid, serial in zip(selected, serial_names):
            unit_event_id = event(ticket_id, 'unit_packed' if kind == 'pack' else 'unit_departed', json.dumps(dict(record_id=record.lastrowid, unit_id=uid, serial=serial, destination=destination, reference=reference)))
            conn.execute('INSERT INTO unit_event_links VALUES(?,?,?,?)', (tenant, ticket_id, uid, unit_event_id))
    if kind == 'depart' and state['departed'] + quantity == ticket['quantity']:
        event(ticket_id, 'delivery_closed', 'All requested units physically departed; production acceptance remains preserved.')
    conn.execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(tenant,ticket_id))
    return record.lastrowid

def register_fulfillment(app, db, roles_required, now, lock_ticket, event):
    @app.context_processor
    def context():
        return {'fulfillment_for': lambda ticket: progress(db(), g.tenant['id'], ticket)}

    def actor(allowed):
        row = db().execute('SELECT roles FROM memberships WHERE tenant_id=? AND user_id=?', (g.tenant['id'], g.user['id'])).fetchone()
        if not row or not set(row['roles'].split(',')) & set(allowed) or epoch(db(), g.tenant['id'], g.user['id']) != session.get('membership_epoch', 0):
            abort(403, 'Your access changed. Sign in again.')

    def text(name, limit=500, required=True):
        value = request.form.get(name, '').strip()
        if (required and not value) or len(value) > limit:
            abort(400, f'Provide {name} (up to {limit} characters).')
        return value

    def touch(ticket_id):
        db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?', (g.tenant['id'], ticket_id))

    @app.get('/fulfillment')
    @roles_required()
    def fulfillment_queue():
        tickets = db().execute('SELECT t.*,p.priority AS hot_priority FROM tickets t LEFT JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id WHERE t.tenant_id=? AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY p.priority IS NULL,p.priority,p.hot_since,t.created_at,t.id', (g.tenant['id'],)).fetchall()
        items = [dict(ticket=t, delivery=progress(db(), g.tenant['id'], t)) for t in tickets]
        view = request.args.get('view', 'open')
        if view not in {'open', 'closed'}:
            abort(400)
        items = [i for i in items if i['delivery']['closed'] == (view == 'closed')]
        return render_template('fulfillment_queue.html', items=items, view=view)

    @app.get('/tickets/<ticket_id>/delivery')
    @roles_required()
    def delivery_detail(ticket_id):
        ticket = db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?', (g.tenant['id'], ticket_id)).fetchone()
        if not ticket:
            abort(404)
        delivery = progress(db(), g.tenant['id'], ticket)
        checks = db().execute('SELECT c.*,r.reference,r.created_at AS completed_at,u.username FROM fulfillment_checks c LEFT JOIN fulfillment_check_results r ON r.check_id=c.id AND r.tenant_id=c.tenant_id LEFT JOIN users u ON u.id=r.actor_id WHERE c.tenant_id=? AND c.ticket_id=? ORDER BY c.id', (g.tenant['id'], ticket_id)).fetchall()
        history = db().execute('SELECT f.*,u.username,r.reason AS reversal_reason,r.created_at AS reversed_at,ru.username AS reversed_by FROM fulfillment_records f JOIN users u ON u.id=f.actor_id LEFT JOIN fulfillment_reversals r ON r.record_id=f.id AND r.tenant_id=f.tenant_id LEFT JOIN users ru ON ru.id=r.actor_id WHERE f.tenant_id=? AND f.ticket_id=? ORDER BY f.id', (g.tenant['id'], ticket_id)).fetchall()
        units = db().execute("SELECT s.*,EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='pack') AS packed,EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='depart') AS departed FROM active_serial_units s WHERE s.tenant_id=? AND s.ticket_id=? ORDER BY s.serial", (g.tenant['id'], ticket_id)).fetchall()
        latest = next((h['id'] for h in reversed(history) if not h['reversed_at']), None)
        if latest and db().execute('SELECT 1 FROM customer_returns WHERE tenant_id=? AND departure_id=?',(g.tenant['id'],latest)).fetchone():
            latest = None
        return render_template('delivery.html', ticket=ticket, delivery=delivery, checks=checks, history=history, units=units, reversible_id=latest, started={h['kind'] for h in history}, return_quantity=db().execute('SELECT COALESCE(SUM(quantity),0) FROM customer_returns WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchone()[0])

    @app.get('/tickets/<ticket_id>/delivery/records/<int:record_id>')
    @roles_required('operator','planner','admin')
    def delivery_receipt(ticket_id,record_id):
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        record=db().execute('SELECT f.*,u.username,r.reason AS reversal_reason,r.created_at AS reversed_at FROM fulfillment_records f JOIN users u ON u.id=f.actor_id LEFT JOIN fulfillment_reversals r ON r.tenant_id=f.tenant_id AND r.record_id=f.id WHERE f.tenant_id=? AND f.ticket_id=? AND f.id=?',(g.tenant['id'],ticket_id,record_id)).fetchone()
        if not ticket or not record:abort(404)
        state=progress(db(),g.tenant['id'],ticket)
        boxed=db().execute('SELECT 1 FROM shipping_boxes WHERE tenant_id=? AND ticket_id=? AND voided=0',(g.tenant['id'],ticket_id)).fetchone()
        cancelled=db().execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchone()
        return render_template('delivery_receipt.html',ticket=ticket,record=record,delivery=state,boxed=boxed,cancelled=cancelled)

    @app.get('/packing/<ticket_id>')
    @roles_required('operator','planner','admin')
    def packing_work(ticket_id):
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        if not ticket:abort(404)
        state=progress(db(),g.tenant['id'],ticket)
        plan,checks=packing_checks(db(),g.tenant['id'],ticket_id)
        units=db().execute("SELECT s.* FROM active_serial_units s WHERE s.tenant_id=? AND s.ticket_id=? AND s.state='accepted' AND NOT EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='pack') AND NOT EXISTS(SELECT 1 FROM production_lots l WHERE l.tenant_id=s.tenant_id AND l.unit_id=s.id AND l.scrapped=1) ORDER BY s.serial",(g.tenant['id'],ticket_id)).fetchall()
        pending=db().execute("SELECT c.* FROM fulfillment_checks c WHERE tenant_id=? AND ticket_id=? AND stage='pack' AND NOT EXISTS(SELECT 1 FROM fulfillment_check_results r WHERE r.tenant_id=c.tenant_id AND r.check_id=c.id)",(g.tenant['id'],ticket_id)).fetchall()
        from .inventory import stored_units
        stored_ids=stored_units(db(),g.tenant['id'])
        units=[u for u in units if u['id'] not in stored_ids]
        return render_template('packing_work.html',ticket=ticket,delivery=state,plan=plan,packing_checks=checks,units=units,pending=pending)

    @app.get('/departure/<ticket_id>')
    @roles_required('operator','planner','admin')
    def departure_work(ticket_id):
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        if not ticket:abort(404)
        state=progress(db(),g.tenant['id'],ticket)
        plan,checks=departure_checks(db(),g.tenant['id'],ticket_id)
        units=db().execute("SELECT s.* FROM active_serial_units s WHERE s.tenant_id=? AND s.ticket_id=? AND s.state='accepted' AND EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='pack') AND NOT EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='depart') ORDER BY s.serial",(g.tenant['id'],ticket_id)).fetchall()
        destinations=db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall()
        shipping=db().execute('SELECT * FROM shipping_plans WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchone()
        source=db().execute('SELECT destination FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchone()
        boxed=db().execute('SELECT 1 FROM shipping_boxes WHERE tenant_id=? AND ticket_id=? AND voided=0',(g.tenant['id'],ticket_id)).fetchone()
        pending=db().execute("SELECT c.* FROM fulfillment_checks c WHERE tenant_id=? AND ticket_id=? AND stage='depart' AND NOT EXISTS(SELECT 1 FROM fulfillment_check_results r WHERE r.tenant_id=c.tenant_id AND r.check_id=c.id)",(g.tenant['id'],ticket_id)).fetchall()
        return render_template('departure_work.html',ticket=ticket,delivery=state,plan=plan,departure_checks=checks,units=units,destinations=destinations,shipping=shipping,source=source,boxed=boxed,pending=pending)

    @app.post('/tickets/<ticket_id>/delivery/checks')
    @roles_required('planner', 'admin')
    def delivery_check(ticket_id):
        with db():
            ticket = lock_ticket(ticket_id)
            actor(('planner', 'admin'))
            state = progress(db(), g.tenant['id'], ticket)
            action = request.form.get('action')
            if state['closed']:
                abort(409, 'Closed tickets cannot change checkpoints.')
            if action == 'add':
                name = text('name', 120)
                stage = request.form.get('stage')
                if stage not in {'pack', 'depart'}:
                    abort(400, 'Choose a checkpoint stage.')
                if db().execute('SELECT 1 FROM fulfillment_records WHERE tenant_id=? AND ticket_id=? AND kind=?', (g.tenant['id'], ticket_id, stage)).fetchone():
                    abort(409, 'That stage has already started. Requirements cannot be added retroactively.')
                if db().execute('SELECT COUNT(*) FROM fulfillment_checks WHERE tenant_id=? AND ticket_id=?', (g.tenant['id'], ticket_id)).fetchone()[0] >= 20:
                    abort(400, 'At most 20 checkpoints per ticket.')
                db().execute('INSERT INTO fulfillment_checks(tenant_id,ticket_id,name,stage,actor_id,created_at) VALUES(?,?,?,?,?,?)', (g.tenant['id'], ticket_id, name, stage, g.user['id'], now()))
                event(ticket_id, 'delivery_checkpoint_added', json.dumps(dict(name=name, stage=stage)))
            elif action == 'complete':
                check = db().execute('SELECT * FROM fulfillment_checks WHERE tenant_id=? AND ticket_id=? AND id=?', (g.tenant['id'], ticket_id, request.form.get('check_id'))).fetchone()
                if not check:
                    abort(404)
                if db().execute('SELECT 1 FROM fulfillment_check_results WHERE check_id=?', (check['id'],)).fetchone():
                    abort(409, 'Checkpoint already recorded.')
                from .lots import enabled
                if enabled(db(),g.tenant['id'],ticket_id):
                    ids=request.form.getlist('unit_id')
                    if not ids or len(ids)!=len(set(ids)):abort(400,'Choose the accepted lots covered by this ERP confirmation.')
                    reference=text('reference')
                    for uid in ids:
                        unit=db().execute("SELECT 1 FROM active_serial_units s JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.ticket_id=? AND s.id=? AND s.state='accepted' AND l.scrapped=0",(g.tenant['id'],ticket_id,uid)).fetchone()
                        if not unit:abort(409,'Confirm only independently accepted lots on this job.')
                        if db().execute('SELECT 1 FROM lot_check_results WHERE tenant_id=? AND check_id=? AND unit_id=?',(g.tenant['id'],check['id'],uid)).fetchone():abort(409,'This lot checkpoint is already recorded.')
                        db().execute('INSERT INTO lot_check_results VALUES(?,?,?,?,?,?)',(g.tenant['id'],check['id'],uid,g.user['id'],reference,now()))
                    event(ticket_id,'lot_checkpoint_completed',json.dumps(dict(check_id=check['id'],units=ids,reference=reference)))
                    touch(ticket_id)
                    return redirect(url_for('delivery_detail',ticket_id=ticket_id))
                if ticket['state'] != 'accepted':
                    abort(409, 'Whole-job checkpoints require production acceptance of the entire ticket.')
                reference = text('reference')
                db().execute('INSERT INTO fulfillment_check_results VALUES(?,?,?,?,?)', (g.tenant['id'], check['id'], g.user['id'], reference, now()))
                event(ticket_id, 'delivery_checkpoint_completed', json.dumps(dict(check_id=check['id'], name=check['name'], reference=reference)))
            else:
                abort(400)
            touch(ticket_id)
        return redirect(url_for('delivery_detail', ticket_id=ticket_id))

    @app.post('/tickets/<ticket_id>/delivery/records/<int:record_id>/reverse')
    @roles_required('planner', 'admin')
    def reverse_delivery(ticket_id, record_id):
        reason = text('reason')
        if request.form.get('confirm') != 'yes':
            abort(400, 'Confirm this is a recording correction, not a customer return.')
        with db():
            ticket = lock_ticket(ticket_id)
            actor(('planner', 'admin'))
            record = db().execute('SELECT * FROM fulfillment_records WHERE tenant_id=? AND ticket_id=? AND id=?', (g.tenant['id'], ticket_id, record_id)).fetchone()
            if not record:
                abort(404)
            from .inventory import config
            inventory_config=config(db(),g.tenant['id'])
            if inventory_config and record['kind']=='depart' and record['created_at']<inventory_config['created_at']:abort(409,'This departure predates inventory tracking. Record a confirmed usable return or count correction in Inventory instead.')
            latest = db().execute('SELECT id FROM fulfillment_active_records WHERE tenant_id=? AND ticket_id=? ORDER BY id DESC LIMIT 1', (g.tenant['id'], ticket_id)).fetchone()
            if not latest or latest['id'] != record_id:
                abort(409, 'Reverse the newest unreversed movement first. This entry is already reversed or has later activity.')
            if db().execute('SELECT 1 FROM customer_returns WHERE tenant_id=? AND departure_id=?', (g.tenant['id'],record_id)).fetchone():
                abort(409, 'This departure has customer returns and cannot be reversed.')
            if db().execute('SELECT 1 FROM shipping_boxes WHERE tenant_id=? AND pack_record_id=? AND voided=0',(g.tenant['id'],record_id)).fetchone() or db().execute('SELECT 1 FROM shipping_departures WHERE tenant_id=? AND record_id=?',(g.tenant['id'],record_id)).fetchone():
                abort(409,'This movement belongs to a shipping box or shipment; it cannot be reversed independently.')
            state = progress(db(), g.tenant['id'], ticket)
            linked = db().execute('SELECT unit_id FROM fulfillment_active_units WHERE tenant_id=? AND record_id=?', (g.tenant['id'], record_id)).fetchall()
            db().execute('INSERT INTO fulfillment_reversals VALUES(?,?,?,?,?,?,?)', (g.tenant['id'], ticket_id, record_id, record['kind'], g.user['id'], reason, now()))
            detail = json.dumps(dict(record_id=record_id, kind=record['kind'], quantity=record['quantity'], serials=json.loads(record['serials']), reason=reason))
            event(ticket_id, 'delivery_record_reversed', detail)
            for unit in linked:
                eid = event(ticket_id, 'unit_delivery_reversed', detail)
                db().execute('INSERT INTO unit_event_links VALUES(?,?,?,?)', (g.tenant['id'], ticket_id, unit['unit_id'], eid))
            after = progress(db(), g.tenant['id'], ticket)
            if after['waiting'] < 0 or after['available'] < 0:
                abort(409, 'Reversal would conflict with current quantities.')
            if state['closed'] and not after['closed']:
                event(ticket_id, 'delivery_reopened', detail)
            from .return_repairs import reopen_after_correction
            reopen_after_correction(db(),g.tenant['id'],g.user['id'],ticket_id,now(),event)
            touch(ticket_id)
        return redirect(url_for('delivery_detail', ticket_id=ticket_id))

    @app.post('/tickets/<ticket_id>/delivery/<kind>')
    @roles_required('operator', 'planner', 'admin')
    def record_delivery(ticket_id, kind):
        if kind not in {'pack', 'depart'}:
            abort(404)
        if request.form.get('confirm') != 'yes':
            abort(400, 'Confirm the physical action before recording it.')
        touch_pack = kind=='pack' and request.form.get('touch_packing')=='yes'
        touch_depart = kind=='depart' and request.form.get('touch_departure')=='yes'
        notes = text('notes', 1000, required=not (touch_pack or touch_depart))
        destination = text('destination',required=not (touch_depart and request.form.get('destination_id') not in {'','other',None})) if kind == 'depart' else ''
        reference = text('reference') if kind == 'depart' else ''
        method = request.form.get('method', '') if kind == 'depart' else ''
        if kind == 'depart' and method not in {'external', 'internal', 'pickup'}:
            abort(400, 'Choose external shipment, internal transfer or pickup.')
        with db():
            ticket = lock_ticket(ticket_id)
            actor(('operator', 'planner', 'admin'))
            if touch_depart and request.form.get('destination_id') not in {'','other',None}:
                if not request.form['destination_id'].isascii() or not request.form['destination_id'].isdigit():abort(400,'Choose a valid destination.')
                dest=db().execute('SELECT name,address FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],request.form.get('destination_id'))).fetchone()
                if not dest:abort(400,'Choose an active destination in your organization.')
                destination=dest['name']+' — '+dest['address']
            state = progress(db(), g.tenant['id'], ticket)
            if state['closed']:
                abort(409, 'All units have already departed.')
            if kind=='depart':
                from .pack_groups import guard_departure
                guard_departure(db(),g.tenant['id'],{ticket_id:0})
            if kind=='depart' and db().execute('SELECT 1 FROM shipping_boxes WHERE tenant_id=? AND ticket_id=? AND voided=0',(g.tenant['id'],ticket_id)).fetchone():
                abort(409,'Dispatch boxed goods from their shipping manifest so labels and quantities stay matched.')
            record_id=record_movement(db(),g.tenant['id'],g.user['id'],ticket,kind,request.form,now,event,
                notes=notes,destination=destination,reference=reference,method=method)
        if touch_pack or touch_depart:return redirect(url_for('delivery_receipt',ticket_id=ticket_id,record_id=record_id))
        return redirect(url_for('delivery_detail',ticket_id=ticket_id))
