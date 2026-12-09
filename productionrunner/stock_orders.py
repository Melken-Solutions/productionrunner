"""Stock fulfillment: explicit pick acceptance without manufacturing completions."""
import json,secrets
from datetime import date
from flask import abort,g,request,session,render_template,redirect,url_for
from .intake import actor,log,SOURCES
from .jobrunner_ids import next_ticket_id


def info(conn,tenant,tid):
    row=conn.execute("SELECT detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='stock_order_created' ORDER BY id LIMIT 1",(tenant,tid)).fetchone()
    return json.loads(row['detail']) if row else None


def finish_options(conn,tenant,part_id):
    from .part_variants import catalog
    from .finish_profiles import catalog as profiles,review_needed
    library=profiles(conn,tenant)
    materials={r['id']:r['version'] for r in conn.execute('SELECT id,version FROM materials WHERE tenant_id=? AND active=1',(tenant,))}
    return [v for v in catalog(conn,tenant).values() if v['part_id']==part_id and v['active']
            and not review_needed(v,library) and materials.get(v['material_id'])==v['material_version']]


def apply_finish(conn,tenant,user,tid,variant,stamp):
    from .part_variants import save
    conn.execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'part_variant_applied',?,?)",
                 (tenant,tid,user,json.dumps(variant),stamp))
    req=conn.execute('SELECT id FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone()
    if req:save(conn,tenant,user,req['id'],variant,stamp)


def register(app,db,roles_required,now,lock_ticket):
    @app.context_processor
    def context():return dict(stock_order=lambda ticket:info(db(),g.tenant['id'],ticket['id']))

    @app.route('/stock/new',methods=['GET','POST'])
    @roles_required('planner','admin')
    def stock_new():
        if request.method=='GET':
            session['stock_token']=secrets.token_hex(24)
            return render_template('stock_new.html',parts=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id NOT IN (SELECT part_id FROM part_catalog_controls WHERE archived=1) ORDER BY pn,revision',(g.tenant['id'],)).fetchall(),sources=SOURCES,stations=db().execute('SELECT * FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall())
        token=request.form.get('token')
        if not token or token!=session.get('stock_token'):abort(409,'Reload the stock request before submitting.')
        if request.form.get('approved_stock')!='yes':abort(400,'Confirm stock availability and approved condition against your stock/ERP records.')
        try:quantity=int(request.form.get('quantity',''));sid=int(request.form.get('station_id') or 0)
        except ValueError:abort(400,'Choose a valid quantity and station.')
        source=request.form.get('source');reference=request.form.get('source_reference','').strip();destination=request.form.get('destination','').strip();due=request.form.get('required_date','').strip()
        if not 1<=quantity<=10000 or source not in SOURCES or not 1<=len(reference)<=500 or not 1<=len(destination)<=500:abort(400,'Enter quantity, source reference and destination.')
        if due:
            try:date.fromisoformat(due)
            except ValueError:abort(400,'Choose a valid required date.')
        with db():
            db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'])
            # A retried request must not allocate another traveler.
            for row in db().execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND actor_id=? AND action='stock_order_created'",(g.tenant['id'],g.user['id'])):
                if json.loads(row['detail']).get('token')==token:return redirect(url_for('stock_pick',ticket_id=row['ticket_id']))
            part=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id=?',(g.tenant['id'],request.form.get('part_id'))).fetchone()
            if not part:abort(400,'Choose a catalog part and revision.')
            from .catalog import active
            active(db(),g.tenant['id'],part['id'])
            from . import part_variants
            variant=part_variants.collect(db(),g.tenant['id'],part,request.form)
            if not variant and any(v['part_id']==part['id'] for v in part_variants.catalog(db(),g.tenant['id']).values()):abort(400,'Choose the finish / variant of the approved stock.')
            if sid and not db().execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],sid)).fetchone():abort(400,'Choose an active station.')
            stamp=now();tid=next_ticket_id(db(),stamp);rid='REQ-'+secrets.token_hex(6).upper()
            db().execute("INSERT INTO tickets(id,tenant_id,pn,revision,quantity,tracking,serials,instructions,created_by,created_at,state) VALUES(?,?,?,?,?,'batch','[]',?,?,?,'ready')",(tid,g.tenant['id'],part['pn'],part['revision'],quantity,'Fulfill from approved stock. Verify picked parts before packing.',g.user['id'],stamp))
            db().execute("INSERT INTO intake_requests(id,tenant_id,item_type,source,source_reference,requester,destination,required_date,pn,revision,quantity,description,created_by,created_at) VALUES(?,?,'standard',?,?,?,?,?,?,?,?,?,?,?)",(rid,g.tenant['id'],source,reference,g.user['username'],destination,due,part['pn'],part['revision'],quantity,'Ship from approved stock — no manufacturing requested',g.user['id'],stamp))
            db().execute("UPDATE intake_requests SET status='ticketed',ticket_id=? WHERE tenant_id=? AND id=?",(tid,g.tenant['id'],rid))
            part_variants.save(db(),g.tenant['id'],g.user['id'],rid,variant,stamp)
            if variant:db().execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'part_variant_applied',?,?)",(g.tenant['id'],tid,g.user['id'],json.dumps(variant),stamp))
            detail=dict(token=token,part_id=part['id'],station_id=sid or None,source=source,source_reference=reference,destination=destination,approved_stock_confirmed=True)
            db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],tid,g.user['id'],'stock_order_created',json.dumps(detail),stamp))
            log(db(),g.tenant['id'],g.user['id'],rid,'stock_order_created',dict(ticket_id=tid,quantity=quantity),stamp)
        return redirect(url_for('stock_pick',ticket_id=tid))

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
                from . import part_variants
                variant=part_variants.jobs(db(),g.tenant['id']).get(ticket_id)
                configured=[v for v in part_variants.catalog(db(),g.tenant['id']).values() if v['part_id']==details['part_id']]
                if variant:
                    if request.form.get('variant_id')!=variant['id']:abort(400,'Select the finish specified for this stock job. Ask your planner before substituting another finish.')
                elif configured:
                    variant=part_variants.collect(db(),g.tenant['id'],ticket,request.form)
                    if not variant:abort(400,'Choose the finish of the approved stock being picked.')
                    apply_finish(db(),g.tenant['id'],g.user['id'],ticket_id,variant,now())
                if any(request.form.get(key)!='yes' for key in ('identity','quantity','condition')):abort(400,'Verify part/revision, full quantity, and approved undamaged stock. Segregate discrepancies and ask your planner before packing.')
                db().execute("UPDATE tickets SET state='accepted',version=version+1 WHERE tenant_id=? AND id=?",(g.tenant['id'],ticket_id))
                db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],ticket_id,g.user['id'],'stock_pick_verified',json.dumps(dict(quantity=ticket['quantity'],part_revision_verified=True,approved_condition_verified=True,manufactured=False,variant=variant)),now()))
            return redirect(url_for('packing_work',ticket_id=ticket_id))
        from . import part_variants
        selected=part_variants.jobs(db(),g.tenant['id']).get(ticket_id)
        configured=any(v['part_id']==details['part_id'] for v in part_variants.catalog(db(),g.tenant['id']).values())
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
            variant=part_variants.collect(db(),g.tenant['id'],ticket,request.form)
            if not variant:abort(400,'Choose an approved finish for this part.')
            before=part_variants.jobs(db(),g.tenant['id']).get(ticket_id)
            apply_finish(db(),g.tenant['id'],g.user['id'],ticket_id,variant,now())
            db().execute("UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?",(g.tenant['id'],ticket_id))
            db().execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'stock_finish_changed',?,?)",
                         (g.tenant['id'],ticket_id,g.user['id'],json.dumps(dict(before=before,after=variant,reason='Planner corrected finish before stock picking')),now()))
        return redirect(url_for('stock_pick',ticket_id=ticket_id))
