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

    def verify_pick(ticket,details,form):
        from . import part_variants
        variant=part_variants.jobs(db(),g.tenant['id']).get(ticket['id'])
        configured=[v for v in part_variants.catalog(db(),g.tenant['id']).values() if v['part_id']==details['part_id']]
        if variant:
            if form.get('variant_id')!=variant['id']:abort(400,'Select the finish specified for this stock job. Ask your planner before substituting another finish.')
        elif configured:
            variant=part_variants.collect(db(),g.tenant['id'],ticket,form)
            if not variant:abort(400,'Choose the finish of the approved stock being picked.')
            apply_finish(db(),g.tenant['id'],g.user['id'],ticket['id'],variant,now())
        if any(form.get(key)!='yes' for key in ('identity','quantity','condition')):abort(400,'Verify part/revision, full quantity, and approved undamaged stock. Segregate discrepancies and ask your planner before packing.')
        db().execute("UPDATE tickets SET state='accepted',version=version+1 WHERE tenant_id=? AND id=?",(g.tenant['id'],ticket['id']))
        db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],ticket['id'],g.user['id'],'stock_pick_verified',json.dumps(dict(quantity=ticket['quantity'],part_revision_verified=True,approved_condition_verified=True,manufactured=False,variant=variant)),now()))

    @app.route('/stock/new',methods=['GET','POST'])
    @roles_required('planner','admin')
    def stock_new():
        if request.method=='GET':
            session['stock_token']=secrets.token_hex(24)
            return render_template('stock_new.html',parts=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id NOT IN (SELECT part_id FROM part_catalog_controls WHERE archived=1) ORDER BY pn,revision',(g.tenant['id'],)).fetchall(),sources=SOURCES,stations=db().execute('SELECT * FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall(),destinations=db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall())
        token=request.form.get('token')
        if not token or token!=session.get('stock_token'):abort(409,'Reload the stock request before submitting.')
        if request.form.get('approved_stock')!='yes':abort(400,'Confirm stock availability and approved condition against your stock/ERP records.')
        try:sid=int(request.form.get('station_id') or 0)
        except ValueError:abort(400,'Choose a valid quantity and station.')
        source=request.form.get('source');reference=request.form.get('source_reference','').strip();destination=request.form.get('destination','').strip();due=request.form.get('required_date','').strip()
        part_ids=request.form.getlist('part_id');quantities=request.form.getlist('quantity')
        variant_ids=request.form.getlist('variant_id') or ['']*len(part_ids)
        variant_versions=request.form.getlist('variant_version') or ['']*len(part_ids)
        if not 1<=len(part_ids)<=30 or any(len(x)!=len(part_ids) for x in (quantities,variant_ids,variant_versions)):
            abort(400,'Choose 1 to 30 parts, each with a quantity and finish.')
        if source not in SOURCES or not 1<=len(reference)<=500:abort(400,'Enter a source and order reference.')
        dest_id=request.form.get('destination_id','')
        if len(part_ids)>1 and not dest_id:abort(400,'Choose one approved shipping destination for these parts.')
        if not dest_id and not 1<=len(destination)<=500:abort(400,'Enter the destination / recipient.')
        if due:
            try:date.fromisoformat(due)
            except ValueError:abort(400,'Choose a valid required date.')
        with db():
            db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'])
            # Retries return the original pick list rather than allocating more travelers.
            for row in db().execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND actor_id=? AND action='stock_order_created' ORDER BY id",(g.tenant['id'],g.user['id'])):
                detail=json.loads(row['detail'])
                if detail.get('token')==token:
                    return redirect(url_for('stock_batch_pick',ticket_id=detail['batch_id']) if detail.get('batch_id') else url_for('stock_pick',ticket_id=row['ticket_id']))
            dest=None
            if dest_id:
                if not dest_id.isascii() or not dest_id.isdigit():abort(400,'Choose an approved destination.')
                dest=db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],dest_id)).fetchone()
                if not dest:abort(400,'Choose an active destination in your organization.')
                destination=dest['name']
            rule=db().execute('SELECT * FROM shipping_rules WHERE tenant_id=? AND source=?',(g.tenant['id'],source)).fetchone()
            purpose=rule['purpose'] if rule else 'order';method=rule['method'] if rule else 'parcel';owner=rule['label_owner'] if rule else 'planner'
            if sid and not db().execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],sid)).fetchone():abort(400,'Choose an active station.')
            created=[];seen=set();batch_id=None
            for pid,amount,vid,vversion in zip(part_ids,quantities,variant_ids,variant_versions):
                try:quantity=int(amount)
                except ValueError:abort(400,'Enter whole quantities for every part.')
                if not 1<=quantity<=10000:abort(400,'Each quantity must be between 1 and 10000.')
                if (pid,vid) in seen:abort(400,'Combine repeated entries for the same part and finish into one quantity.')
                seen.add((pid,vid))
                part=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id=?',(g.tenant['id'],pid)).fetchone()
                if not part:abort(400,'Choose a catalog part and revision.')
                from .catalog import active
                active(db(),g.tenant['id'],part['id'])
                from . import part_variants
                variant=part_variants.collect(db(),g.tenant['id'],part,dict(variant_id=vid,variant_version=vversion))
                if not variant and any(v['part_id']==part['id'] for v in part_variants.catalog(db(),g.tenant['id']).values()):abort(400,'Choose the finish / variant of the approved stock.')
                stamp=now();tid=next_ticket_id(db(),stamp)
                if len(part_ids)>1 and batch_id is None:batch_id=tid
                rid='REQ-'+secrets.token_hex(6).upper()
                db().execute("INSERT INTO tickets(id,tenant_id,pn,revision,quantity,tracking,serials,instructions,created_by,created_at,state) VALUES(?,?,?,?,?,'batch','[]',?,?,?,'ready')",(tid,g.tenant['id'],part['pn'],part['revision'],quantity,'Fulfill from approved stock. Verify picked parts before packing.',g.user['id'],stamp))
                db().execute("INSERT INTO intake_requests(id,tenant_id,item_type,source,source_reference,requester,destination,required_date,pn,revision,quantity,description,created_by,created_at) VALUES(?,?,'standard',?,?,?,?,?,?,?,?,?,?,?)",(rid,g.tenant['id'],source,reference,g.user['username'],destination,due,part['pn'],part['revision'],quantity,'Ship from approved stock — no manufacturing requested',g.user['id'],stamp))
                db().execute("UPDATE intake_requests SET status='ticketed',ticket_id=? WHERE tenant_id=? AND id=?",(tid,g.tenant['id'],rid))
                part_variants.save(db(),g.tenant['id'],g.user['id'],rid,variant,stamp)
                if variant:db().execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'part_variant_applied',?,?)",(g.tenant['id'],tid,g.user['id'],json.dumps(variant),stamp))
                detail=dict(token=token,batch_id=batch_id,part_id=part['id'],station_id=sid or None,source=source,source_reference=reference,destination=destination,approved_stock_confirmed=True)
                db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],tid,g.user['id'],'stock_order_created',json.dumps(detail),stamp))
                log(db(),g.tenant['id'],g.user['id'],rid,'stock_order_created',dict(ticket_id=tid,quantity=quantity),stamp)
                if dest:
                    db().execute('INSERT INTO shipping_plans VALUES(?,?,?,?,?,?,?,?)',(g.tenant['id'],tid,dest['id'],purpose,method,owner,source,reference))
                    db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],tid,g.user['id'],'shipping_plan_saved',json.dumps(dict(destination_id=dest['id'],purpose=purpose,method=method,label_owner=owner,reason='Stock shipment planning')),stamp))
                created.append(dict(ticket_id=tid,quantity=quantity,baseline=0))
            if batch_id:
                group=dict(name=reference[:120],destination_id=dest['id'],method=method,label_owner=owner,members=created)
                gid=db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'pack_group_created','user:'+str(g.user['id']),json.dumps(group),now())).lastrowid
                for member in created:
                    db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],member['ticket_id'],g.user['id'],'pack_together_created',json.dumps(dict(group_id=gid,**group)),now()))
        return redirect(url_for('stock_batch_pick',ticket_id=batch_id) if batch_id else url_for('stock_pick',ticket_id=tid))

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
