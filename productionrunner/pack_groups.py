"""Audited quantity-specific pack-together instructions using the organization event ledger."""
import json
from flask import abort, g, request, render_template, redirect, url_for
from .fulfillment import progress
from .intake import actor
from .production_controls import require_active

REASONS = ('Customer approved partial shipment', 'Urgent delivery approved', 'Related job delayed', 'Grouping correction')


def groups(conn, tenant):
    result = {}
    for row in conn.execute("SELECT id,action,detail FROM auth_events WHERE tenant_id=? AND action IN ('pack_group_created','pack_group_updated','pack_group_released') ORDER BY id", (tenant,)):
        data = json.loads(row['detail'])
        if row['action'] == 'pack_group_created':
            result[row['id']] = dict(data, id=row['id'], version=row['id'], released=False)
        elif row['action'] == 'pack_group_updated' and data['group_id'] in result:
            result[data['group_id']].update(data['after'], version=row['id'])
        elif data['group_id'] in result:
            result[data['group_id']].update(released=True, reason=data['reason'])
    return result


def save_group(conn, tenant, user, data, stamp, *, previous=None, new_tickets=False):
    """Append group and per-job evidence within the caller's authorized transaction.

    New stock travelers have no prior screens to invalidate. Existing travelers
    (including removed members) must advance their version on every group edit.
    Validation and transaction ownership remain with the calling workflow.
    """
    from .local_stock import job
    for member in data['members']:
        destination=job(conn,tenant,member['ticket_id'])
        if destination and destination['local']:abort(409,'Local-stock production is received into inventory, not packed together. Create a stock shipment after receipt.')
    action = 'pack_group_updated' if previous else 'pack_group_created'
    detail = dict(group_id=previous['id'], before={k:previous[k] for k in data}, after=data) if previous else data
    entry = conn.execute(
        'INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',
        (tenant, user, action, 'user:'+str(user), json.dumps(detail), stamp),
    )
    group_id = previous['id'] if previous else entry.lastrowid
    members = {m['ticket_id'] for m in data['members']}
    if previous:
        members.update(m['ticket_id'] for m in previous['members'])
    for ticket_id in sorted(members):
        conn.execute(
            'INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',
            (tenant, ticket_id, user, 'pack_together_updated' if previous else 'pack_together_created',
             json.dumps(dict(group_id=group_id, **data)), stamp),
        )
        if not new_tickets:
            conn.execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?', (tenant, ticket_id))
    return group_id


def validate_edit(conn, tenant, group, form, chosen):
    """Reject stale edits and changes that would invalidate physical shipment evidence."""
    old = {m['ticket_id']:m for m in group['members']}
    if form.get('group_version') != str(group['version']):
        abort(409, 'This group changed. Reload before editing.')
    for ticket_id, member in old.items():
        ticket = conn.execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?', (tenant,ticket_id)).fetchone()
        if not ticket or str(ticket['version']) != form.get('version_'+ticket_id):
            abort(409, 'A grouped job changed. Reload before editing.')
        state = progress(conn, tenant, ticket)
        if state['departed'] > member['baseline']:
            abort(409, 'This group has departure records. Keep its shipment history and create a new group for remaining work.')
        if ticket_id not in chosen and state['waiting']:
            abort(409, 'A removed job is already packed. Correct its packing first, or approve separate departures.')
    for ticket_id in set(old) | set(chosen):
        labeled = conn.execute(
            "SELECT 1 FROM shipping_boxes b JOIN shipping_loads s ON s.tenant_id=b.tenant_id AND s.id=b.load_id "
            "WHERE b.tenant_id=? AND b.ticket_id=? AND b.voided=0 AND s.state IN ('requested','ready')",
            (tenant,ticket_id),
        ).fetchone()
        if labeled:
            abort(409, 'Reopen the shipping manifest before changing this group; its labels must match the revised shipment.')


def active_for(conn, tenant, tid):
    return [group for group in groups(conn, tenant).values() if not group['released'] and any(m['ticket_id'] == tid for m in group['members']) and not status(conn, tenant, group)['complete']]


def status(conn, tenant, group):
    members = []
    for m in group['members']:
        ticket = conn.execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?', (tenant,m['ticket_id'])).fetchone()
        if not ticket:
            members.append(dict(m, pn='Unavailable job', remaining=m['quantity'], ready=False, packed=0, accepted=0, blocked=True))
            continue
        state = progress(conn,tenant,ticket)
        remaining = max(0,m['baseline']+m['quantity']-state['departed'])
        cancelled = bool(conn.execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(tenant,ticket['id'])).fetchone())
        members.append(dict(m,pn=ticket['pn'],remaining=remaining,ready=not cancelled and state['waiting']>=remaining,
                            packed=min(remaining,state['waiting']),accepted=min(remaining,max(0,state['accepted']-state['departed'])),blocked=cancelled))
    return dict(members=members,complete=all(m['remaining']==0 for m in members),ready=all(m['ready'] for m in members),waiting=sum(not m['ready'] for m in members))


def guard_departure(conn, tenant, quantities, destination_id=None):
    """Validate the entire manifest before any departure is written."""
    checked = set()
    for tid in quantities:
        for group in active_for(conn,tenant,tid):
            if group['id'] in checked: continue
            checked.add(group['id'])
            current = status(conn,tenant,group)
            if destination_id != group['destination_id']:
                abort(409,'Open Pack together to confirm these jobs shipped together to their approved destination, or use their shared shipping manifest.')
            if not current['ready']:
                abort(409,'Pack together: related job quantities are not all packed and ready. Ask planning before a partial shipment.')
            for m in current['members']:
                if quantities.get(m['ticket_id'],0) < m['remaining']:
                    abort(409,'Pack together: include every related job quantity on this manifest, or ask planning to approve separate departures.')


def register(app, db, roles_required, now, event):
    def log(action, data):
        return db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',
            (g.tenant['id'],g.user['id'],action,'user:'+str(g.user['id']),json.dumps(data),now())).lastrowid

    @app.context_processor
    def context():
        def summary(ticket):
            return [dict(group, **status(db(),g.tenant['id'],group)) for group in active_for(db(),g.tenant['id'],ticket['id'])]
        return dict(pack_groups_for=summary)

    @app.route('/pack-together/<int:group_id>/edit',methods=['GET','POST'],endpoint='edit_pack_group')
    @app.route('/tickets/<ticket_id>/pack-together',methods=['GET','POST'])
    @roles_required('operator','planner','admin')
    def pack_together(ticket_id=None, group_id=None):
        tenant=g.tenant['id']
        def editable_group():
            actor(db(),tenant,g.user['id'],('planner','admin'))
            group=groups(db(),tenant).get(group_id)
            if not group:abort(404)
            if group['released'] or status(db(),tenant,group)['complete']:
                abort(409,'This group is already finished or released.')
            return group
        group=editable_group() if group_id else None
        if group:ticket_id=group['members'][0]['ticket_id']
        if request.method=='POST':
            with db():
                db().execute('BEGIN IMMEDIATE')
                actor(db(),tenant,g.user['id'],('planner','admin'))
                group=editable_group() if group_id else None
                old={m['ticket_id']:m for m in group['members']} if group else {}
                chosen=request.form.getlist('job')
                if (not group and ticket_id not in chosen) or not 2<=len(chosen)<=30 or len(set(chosen))!=len(chosen):
                    abort(400,'Choose 2 to 30 related jobs.' if group else 'Choose this job and at least one related job (up to 30).')
                name=request.form.get('name','').strip()
                if not 1<=len(name)<=120:abort(400,'Enter a group reference up to 120 characters.')
                if group:
                    validate_edit(db(), tenant, group, request.form, chosen)
                members=[];settings=None
                destination=request.form.get('destination_id','')
                purpose=request.form.get('purpose','order')
                method=request.form.get('method','parcel')
                owner=request.form.get('label_owner','planner')
                if group:
                    destination=str(group['destination_id']);method=group['method'];owner=group['label_owner']
                if destination:
                    if purpose not in {'stock','order'} or method not in {'parcel','fedex','ltl'} or owner not in {'planner','packing','either'}:
                        abort(400,'Choose valid shared shipping options.')
                    if destination=='new':
                        actor(db(),tenant,g.user['id'],('admin',))
                        dest_name=request.form.get('destination_name','').strip()
                        address=request.form.get('destination_address','').strip()
                        if not 1<=len(dest_name)<=120 or not 1<=len(address)<=1000:abort(400,'Enter the new destination name and full address.')
                        if db().execute('SELECT 1 FROM shipping_destinations WHERE tenant_id=? AND name=?',(tenant,dest_name)).fetchone():abort(409,'That destination already exists. Select it from the list.')
                        destination=db().execute('INSERT INTO shipping_destinations(tenant_id,name,address) VALUES(?,?,?)',(tenant,dest_name,address)).lastrowid
                        log('destination_created',dict(name=dest_name,address=address,reason='Pack-together planning'))
                    else:
                        if not destination.isascii() or not destination.isdigit():abort(400,'Choose an approved destination.')
                        dest=db().execute('SELECT id FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(tenant,destination)).fetchone()
                        if not dest:abort(400,'Choose an active destination in your organization.')
                        destination=dest['id']
                    settings=(destination,method,owner)
                for tid in sorted(chosen):
                    ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()
                    if not ticket:abort(404,'Unknown job.')
                    require_active(db(),tenant,tid)
                    if str(ticket['version'])!=request.form.get('version_'+tid):abort(409,'A selected job changed. Reload and review quantities.')
                    if any(x['id']!=group_id for x in active_for(db(),tenant,tid)):abort(409,'A selected job already has an active pack-together group.')
                    plan=db().execute('SELECT p.* FROM shipping_plans p JOIN shipping_destinations d ON d.tenant_id=p.tenant_id AND d.id=p.destination_id WHERE p.tenant_id=? AND p.ticket_id=? AND d.active=1',(tenant,tid)).fetchone()
                    if not plan:
                        if not destination:abort(400,'Choose the shared destination and shipping options above to create missing shipping plans.')
                        if db().execute('SELECT 1 FROM shipping_plans WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone():abort(409,'A selected job has an inactive destination. Correct its shipping plan before grouping.')
                        if db().execute('SELECT 1 FROM shipping_boxes WHERE tenant_id=? AND ticket_id=? AND voided=0',(tenant,tid)).fetchone():abort(409,'A boxed job needs its shipping plan reviewed before grouping.')
                        source=db().execute('SELECT source,source_reference FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone()
                        db().execute('INSERT INTO shipping_plans VALUES(?,?,?,?,?,?,?,?)',(tenant,tid,destination,purpose,method,owner,source['source'] if source else 'manual',source['source_reference'] if source else ''))
                        event(tid,'shipping_plan_saved',json.dumps(dict(destination_id=destination,purpose=purpose,method=method,label_owner=owner,reason='Pack-together planning')))
                        plan=dict(destination_id=destination,method=method,label_owner=owner)
                    key=(plan['destination_id'],plan['method'],plan['label_owner'])
                    if settings and key!=settings:abort(409,'Job '+tid+' has a different shipping plan. Review its destination, method and label responsibility; existing plans are not overwritten.')
                    settings=key
                    state=progress(db(),tenant,ticket)
                    try: quantity=int(request.form.get('quantity_'+tid,''))
                    except ValueError:abort(400,'Enter whole quantities to pack together.')
                    if not 1<=quantity<=state['remaining']:abort(400,'Group quantities must fit the remaining quantity on each job.')
                    if tid in old and quantity<min(old[tid]['quantity'],state['waiting']):
                        abort(409,'Quantity cannot be reduced below the quantity already packed for this group. Correct packing first.')
                    members.append(dict(ticket_id=tid,quantity=quantity,baseline=old[tid]['baseline'] if tid in old else state['departed']))
                data=dict(name=name,destination_id=settings[0],method=settings[1],label_owner=settings[2],members=members)
                gid = save_group(db(), tenant, g.user['id'], data, now(), previous=group)
            return redirect(url_for('pack_group_detail',group_id=gid))
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(tenant,ticket_id)).fetchone()
        if not ticket:abort(404)
        candidates=[]
        grouped={m['ticket_id'] for group in groups(db(),tenant).values() if group['id']!=group_id and not group['released'] and not status(db(),tenant,group)['complete'] for m in group['members']}
        selected={m['ticket_id']:m for m in group['members']} if group else {}
        for t in db().execute('SELECT t.*,d.name AS destination FROM tickets t LEFT JOIN shipping_plans p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id LEFT JOIN shipping_destinations d ON d.tenant_id=p.tenant_id AND d.id=p.destination_id WHERE t.tenant_id=? ORDER BY t.created_at DESC,t.id DESC',(tenant,)):
            state=progress(db(),tenant,t)
            if t['id'] in selected or (state['remaining'] and t['id'] not in grouped and not db().execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(tenant,t['id'])).fetchone()):
                candidates.append(dict(t,remaining=state['remaining'],selected_quantity=selected[t['id']]['quantity'] if t['id'] in selected else state['remaining']))
        if group:candidates.sort(key=lambda t: t['id'] not in selected)
        defaults=db().execute('SELECT * FROM shipping_plans WHERE tenant_id=? AND ticket_id=?',(tenant,ticket_id)).fetchone()
        shared_destination=db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(tenant,defaults['destination_id'])).fetchone() if defaults else None
        if not defaults:
            defaults=db().execute('SELECT r.* FROM shipping_rules r JOIN intake_requests i ON i.tenant_id=r.tenant_id AND i.source=r.source WHERE i.tenant_id=? AND i.ticket_id=?',(tenant,ticket_id)).fetchone()
        return render_template('pack_together.html',editing_group=group,selected=selected,ticket=ticket,candidates=candidates,shared_destination=shared_destination,defaults=defaults or dict(purpose='order',method='parcel',label_owner='planner'),destinations=db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND active=1 ORDER BY name',(tenant,)).fetchall())

    @app.get('/pack-together/<int:group_id>')
    @roles_required()
    def pack_group_detail(group_id):
        group=groups(db(),g.tenant['id']).get(group_id)
        if not group:abort(404)
        from .group_fulfillment import workspace
        return render_template('pack_group.html',group=group,reasons=REASONS,**workspace(db(),g.tenant['id'],group))

    @app.post('/pack-together/<int:group_id>/release')
    @roles_required('planner','admin')
    def release_pack_group(group_id):
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(),g.tenant['id'],g.user['id'],('planner','admin'))
            group=groups(db(),g.tenant['id']).get(group_id)
            if not group:abort(404)
            if group['released'] or status(db(),g.tenant['id'],group)['complete']:abort(409,'This group is already finished or released.')
            reason=request.form.get('reason','')
            if reason not in REASONS:abort(400,'Choose a reason for separate departures.')
            log('pack_group_released',dict(group_id=group_id,reason=reason))
            for m in group['members']:
                event(m['ticket_id'],'pack_together_released',json.dumps(dict(group_id=group_id,reason=reason)))
                db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],m['ticket_id']))
        return redirect(url_for('pack_group_detail',group_id=group_id))
