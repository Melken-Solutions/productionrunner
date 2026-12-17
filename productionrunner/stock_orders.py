"""Stock fulfillment: explicit pick acceptance without manufacturing completions."""
import json,secrets
from flask import abort,g,request,session,render_template,redirect,url_for
from .intake import actor,SOURCES


def info(conn,tenant,tid):
    row=conn.execute("SELECT detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='stock_order_created' ORDER BY id LIMIT 1",(tenant,tid)).fetchone()
    return json.loads(row['detail']) if row else None


def finish_options(conn,tenant,part_id):
    from .stock_finishes import library, choices
    return choices(library(conn,tenant),part_id)['options']


def apply_finish(conn,tenant,user,tid,variant,stamp):
    from .part_variants import save
    conn.execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'part_variant_applied',?,?)",
                 (tenant,tid,user,json.dumps(variant),stamp))
    req=conn.execute('SELECT id FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone()
    if req:save(conn,tenant,user,req['id'],variant,stamp)


def register(app,db,roles_required,now,lock_ticket):
    @app.context_processor
    def context():return dict(stock_order=lambda ticket:info(db(),g.tenant['id'],ticket['id']))

    def verify_pick(ticket,details,form):
        from . import part_variants
        variant=part_variants.jobs(db(),g.tenant['id']).get(ticket['id'])
        from .stock_finishes import library, choices
        configured=choices(library(db(),g.tenant['id']),details['part_id'])['required']
        if variant:
            if form.get('variant_id')!=variant['id']:abort(400,'Select the finish specified for this stock job. Ask your planner before substituting another finish.')
        elif configured:
            from .stock_finishes import collect
            variant=collect(db(),g.tenant['id'],ticket,form)
            if not variant:abort(400,'Choose the finish of the approved stock being picked.')
            apply_finish(db(),g.tenant['id'],g.user['id'],ticket['id'],variant,now())
        from .inventory import guard_reservation
        guard_reservation(db(),g.tenant['id'],ticket['id'])
        if any(form.get(key)!='yes' for key in ('identity','quantity','condition')):abort(400,'Verify part/revision, full quantity, and approved undamaged stock. Segregate discrepancies and ask your planner before packing.')
        db().execute("UPDATE tickets SET state='accepted',version=version+1 WHERE tenant_id=? AND id=?",(g.tenant['id'],ticket['id']))
        db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],ticket['id'],g.user['id'],'stock_pick_verified',json.dumps(dict(quantity=ticket['quantity'],part_revision_verified=True,approved_condition_verified=True,manufactured=False,variant=variant)),now()))

    @app.route('/stock/new',methods=['GET','POST'])
    @roles_required('planner','admin')
    def stock_new():
        if request.method=='GET':
            session['stock_token']=secrets.token_hex(24)
            from .stock_finishes import library, choices
            stock_library=library(db(),g.tenant['id'])
            stock_choices={p['id']:choices(stock_library,p['id']) for p in db().execute('SELECT id FROM part_revisions WHERE tenant_id=?',(g.tenant['id'],))}
            from .inventory import snapshot,finish_key
            inventory=snapshot(db(),g.tenant['id'])
            if inventory['enabled']:
                balances={r['key']:r for r in inventory['rows']}
                for part in db().execute('SELECT id,pn,revision FROM part_revisions WHERE tenant_id=?',(g.tenant['id'],)):
                    options=stock_choices[part['id']];options['inventory']=True
                    options['available']=balances.get(json.dumps((part['pn'],part['revision'],'')),{}).get('available',0)
                    for option in options['options']:
                        key=json.dumps((part['pn'],part['revision'],finish_key(option)[0]))
                        option['available']=balances.get(key,{}).get('available',0)
            return render_template('stock_new.html' ,stock_choices=stock_choices,parts=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id NOT IN (SELECT part_id FROM part_catalog_controls WHERE archived=1) ORDER BY pn,revision',(g.tenant['id'],)).fetchall(),sources=SOURCES,stations=db().execute('SELECT * FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall(),destinations=db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall())
        token=request.form.get('token')
        if not token or token!=session.get('stock_token'):abort(409,'Reload the stock request before submitting.')
        from .stock_requests import parse_request, create_request
        order = parse_request(request.form)
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(), g.tenant['id'], g.user['id'])
            tid, batch_id = create_request(db(), g.tenant['id'], g.user, order, now)
        return redirect(url_for('stock_batch_pick', ticket_id=batch_id) if batch_id else url_for('stock_pick', ticket_id=tid))

    @app.route('/stock/pick-list/<ticket_id>',methods=['GET','POST'])
    @roles_required('planner','admin','operator')
    def stock_batch_pick(ticket_id):
        from .production_controls import require_active
        from . import part_variants
        from .pack_groups import active_for
        def items():
            root=info(db(),g.tenant['id'],ticket_id)
            if not root or root.get('batch_id')!=ticket_id:abort(404)
            result=[]
            variants=part_variants.jobs(db(),g.tenant['id'])
            for row in db().execute("SELECT t.*,e.detail FROM tickets t JOIN events e ON e.tenant_id=t.tenant_id AND e.ticket_id=t.id AND e.action='stock_order_created' WHERE t.tenant_id=? ORDER BY t.id",(g.tenant['id'],)):
                detail=json.loads(row['detail'])
                if detail.get('batch_id')==ticket_id:
                    cancelled=bool(db().execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],row['id'])).fetchone())
                    result.append(dict(row,details=detail,finish=variants.get(row['id']),cancelled=cancelled))
            return result
        if request.method=='POST':
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('planner','admin','operator'))
                available={t['id']:t for t in items()}
                chosen=request.form.getlist('job')
                if not chosen or len(set(chosen))!=len(chosen) or not set(chosen)<=set(available):abort(400,'Select jobs from this pick list.')
                if request.form.get('confirm')!='yes':abort(400,'Confirm the selected parts, finishes, counts and stock condition.')
                for tid in sorted(chosen):
                    ticket=available[tid];require_active(db(),g.tenant['id'],tid)
                    if ticket['state']!='ready' or str(ticket['version'])!=request.form.get('version_'+tid):abort(409,'A selected stock job changed. Reload before confirming.')
                    verify_pick(ticket,ticket['details'],dict(identity='yes',quantity='yes',condition='yes',variant_id=ticket['finish']['id'] if ticket['finish'] else '',variant_version=str(ticket['finish']['version']) if ticket['finish'] else ''))
            remaining=items()
            if not any(t['state']=='ready' and not t['cancelled'] for t in remaining):
                linked=active_for(db(),g.tenant['id'],ticket_id)
                if linked:return redirect(url_for('pack_group_detail',group_id=linked[0]['id']))
            return redirect(url_for('stock_batch_pick',ticket_id=ticket_id))
        entries=items()
        linked=active_for(db(),g.tenant['id'],ticket_id)
        return render_template('stock_batch_pick.html',items=entries,group=linked[0] if linked else None)

    @app.get('/stock')
    @roles_required('planner','admin','operator')
    def stock_queue():
        rows=db().execute("SELECT t.* FROM tickets t WHERE t.tenant_id=? AND EXISTS(SELECT 1 FROM events e WHERE e.tenant_id=t.tenant_id AND e.ticket_id=t.id AND e.action='stock_order_created') AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY t.created_at DESC",(g.tenant['id'],)).fetchall()
        from .fulfillment import progress
        return render_template('stock_queue.html',tickets=[t for t in rows if not progress(db(),g.tenant['id'],t)['closed']])

    @app.route('/stock/<ticket_id>/pick',methods=['GET','POST'])
    @roles_required('planner','admin','operator')
    def stock_pick(ticket_id):
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        details=info(db(),g.tenant['id'],ticket_id)
        if not ticket or not details:abort(404)
        if request.method=='POST':
            with db():
                ticket=lock_ticket(ticket_id);actor(db(),g.tenant['id'],g.user['id'],('planner','admin','operator'))
                if ticket['state']!='ready':abort(409,'This stock pick is already verified or on hold.')
                verify_pick(ticket,details,request.form)
            return redirect(url_for('packing_work',ticket_id=ticket_id))
        from . import part_variants
        selected=part_variants.jobs(db(),g.tenant['id']).get(ticket_id)
        from .stock_finishes import library, choices
        configured=choices(library(db(),g.tenant['id']),details['part_id'])['required']
        return render_template('stock_pick.html',ticket=ticket,details=details,selected_finish=selected,finish_choices=finish_options(db(),g.tenant['id'],details['part_id']),finish_required=bool(selected or configured))

    @app.post('/stock/<ticket_id>/finish')
    @roles_required('planner','admin')
    def stock_finish(ticket_id):
        with db():
            ticket=lock_ticket(ticket_id);actor(db(),g.tenant['id'],g.user['id'],('planner','admin'))
            details=info(db(),g.tenant['id'],ticket_id)
            if not details:abort(404)
            if ticket['state']!='ready':abort(409,'Finish can only change before stock pick confirmation.')
            from . import part_variants
            from .stock_finishes import collect
            variant=collect(db(),g.tenant['id'],ticket,request.form)
            if not variant:abort(400,'Choose an approved finish for this part.')
            before=part_variants.jobs(db(),g.tenant['id']).get(ticket_id)
            apply_finish(db(),g.tenant['id'],g.user['id'],ticket_id,variant,now())
            from .inventory import guard_reservation
            guard_reservation(db(),g.tenant['id'],ticket_id)
            db().execute("UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?",(g.tenant['id'],ticket_id))
            db().execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'stock_finish_changed',?,?)",
                         (g.tenant['id'],ticket_id,g.user['id'],json.dumps(dict(before=before,after=variant,reason='Planner corrected finish before stock picking')),now()))
        return redirect(url_for('stock_pick',ticket_id=ticket_id))
