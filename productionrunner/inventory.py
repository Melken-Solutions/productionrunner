"""Optional finished goods: recorded output + adjustments - physical departures.

Reads never write. Reservations are derived from outstanding jobs under the same
serialized transaction used by stock creation, picking and shipment.
"""
import hashlib,json,secrets
from collections import defaultdict
from flask import abort,g,request,session,render_template,redirect,url_for

REASONS=('Opening balance','Stock received','Count correction','Damage / scrap','Customer return — inspected and usable')


def config(conn,tenant):
    row=conn.execute("SELECT id,created_at FROM (SELECT id,created_at,0 AS source FROM auth_events WHERE tenant_id=? AND action='inventory_enabled' UNION ALL SELECT id,created_at,1 AS source FROM platform_events WHERE tenant_id=? AND action='inventory_enabled') AS activations ORDER BY source,id LIMIT 1",(tenant,tenant)).fetchone()
    return dict(row) if row else None


def audit(conn,tenant,user,action,data,stamp):
    return conn.execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,user,action,'user:'+str(user),json.dumps(data),stamp)).lastrowid


def finish_key(variant):
    if not variant:return '', 'Unspecified / no finish'
    # Shared profiles and their linked part variants represent the same finish.
    return variant.get('profile_id') or variant['id'],variant['label']


def released(conn,tenant):
    result=defaultdict(int)
    for row in conn.execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action='inventory_released'",(tenant,)):
        d=json.loads(row['detail']);result[d['ticket_id']]+=d['quantity']
    return result


def stored_units(conn,tenant):
    result=set()
    for row in conn.execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action='inventory_released'",(tenant,)):
        result.update(json.loads(row['detail']).get('unit_ids',[]))
    return result


def snapshot(conn,tenant):
    cfg=config(conn,tenant)
    if not cfg:return dict(enabled=False,rows=[],jobs={},history=[],version=0)
    from .part_variants import jobs as variants_for
    from .quantity_reports import records
    variants=variants_for(conn,tenant)
    tickets={t['id']:dict(t) for t in conn.execute('SELECT * FROM tickets WHERE tenant_id=?',(tenant,))}
    stock={r['ticket_id'] for r in conn.execute("SELECT ticket_id FROM events WHERE tenant_id=? AND action='stock_order_created'",(tenant,))}
    cancelled={r['ticket_id'] for r in conn.execute('SELECT ticket_id FROM ticket_cancellations WHERE tenant_id=?',(tenant,))}
    released_qty=released(conn,tenant)
    balances={};jobs={};history=[]
    def bucket(key,label):
        return balances.setdefault(key,dict(key=json.dumps(key),pn=key[0],revision=key[1],finish=label,on_hand=0,reserved=0,available=0))
    for tid,t in tickets.items():
        finish,label=finish_key(variants.get(tid));key=(t['pn'],t['revision'],finish)
        jobs[tid]=dict(key=key,label=label,produced=0,shipped=0,reserved=0,released=released_qty[tid],stock=tid in stock,ticket=t)
    # Existing accepted production before activation is entered as an opening count.
    for row in records(conn,tenant,'accepted',cfg['created_at'],'9999'):
        tid=row['ticket_id'];job=jobs[tid]
        if job['stock']:continue
        if row['operation']=='Accepted after rework':
            unit=conn.execute('SELECT id FROM serial_units WHERE tenant_id=? AND ticket_id=? AND serial=?',(tenant,tid,row['traveler'])).fetchone() if row['traveler'] else None
            remaining=conn.execute('SELECT 1 FROM operations o WHERE o.tenant_id=? AND o.ticket_id=? AND NOT EXISTS(SELECT 1 FROM unit_completions c WHERE c.tenant_id=o.tenant_id AND c.operation_id=o.id AND c.unit_id=?)',(tenant,tid,unit['id'])).fetchone() if unit else conn.execute('SELECT 1 FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by IS NULL',(tenant,tid)).fetchone()
            if remaining:continue
        job['produced']+=row['quantity']
        bucket(job['key'],job['label'])['on_hand']+=row['quantity']
        history.append(dict(row,kind='Production received',delta=row['quantity'],finish=job['label']))
    for row in conn.execute("SELECT f.*,u.username FROM fulfillment_active_records f JOIN users u ON u.id=f.actor_id WHERE f.tenant_id=? AND f.kind='depart'",(tenant,)):
        job=jobs[row['ticket_id']];job['shipped']+=row['quantity']
        if row['created_at']>=cfg['created_at']:
            bucket(job['key'],job['label'])['on_hand']-=row['quantity']
            history.append(dict(row,recorded_at=row['created_at'],pn=job['key'][0],revision=job['key'][1],finish=job['label'],kind='Physical shipment',delta=-row['quantity']))
    entries=conn.execute("SELECT a.*,u.username FROM auth_events a LEFT JOIN users u ON u.id=a.user_id WHERE a.tenant_id=? AND a.action IN ('inventory_adjusted','inventory_released') ORDER BY a.id",(tenant,)).fetchall()
    version=entries[-1]['id'] if entries else cfg['id']
    for row in entries:
        d=json.loads(row['detail'])
        if row['action']=='inventory_adjusted':
            key=tuple(d['key']);bucket(key,d['finish'])['on_hand']+=d['delta']
            history.append(dict(d,pn=key[0],revision=key[1],ticket_id='',kind=d['reason'],recorded_at=row['created_at'],username=row['username']))
        else:
            job=jobs.get(d['ticket_id'])
            if job:history.append(dict(d,pn=job['key'][0],revision=job['key'][1],finish=job['label'],kind='Released to available stock',delta=0,recorded_at=row['created_at'],username=row['username']))
    from .fulfillment import progress_many
    delivery=progress_many(conn,tenant,tickets.values())
    for tid,job in jobs.items():
        if tid in cancelled and job['stock']:continue
        if job['stock']:
            job['reserved']=max(0,job['ticket']['quantity']-job['shipped'])
        else:
            # Keep finished order pieces allocated, including packed pieces.
            p=delivery[tid]
            job['reserved']=max(0,job['produced']-job['shipped'],p['accepted']-p['departed'])-job['released']
            job['reserved']=max(0,job['reserved'])
        if job['reserved'] or job['produced']:
            bucket(job['key'],job['label'])['reserved']+=job['reserved']
    for b in balances.values():b['available']=b['on_hand']-b['reserved']
    return dict(enabled=True,rows=sorted(balances.values(),key=lambda r:(r['pn'],r['revision'],r['finish'])),jobs=jobs,history=sorted(history,key=lambda r:r['recorded_at'],reverse=True),version=version,started=cfg['created_at'])


def count_version(data):
    return hashlib.sha256(json.dumps(data['rows'],sort_keys=True).encode()).hexdigest()


def job_balance(conn,tenant,tid):
    data=snapshot(conn,tenant)
    if not data['enabled']:return None
    job=data['jobs'].get(tid)
    if not job:return None
    row=next((r for r in data['rows'] if r['key']==json.dumps(job['key'])),dict(on_hand=0,reserved=0,available=0))
    return dict(row,job_reserved=job['reserved'],finish=job['label'])


def guard_reservation(conn,tenant,tid):
    balance=job_balance(conn,tenant,tid)
    if balance and balance['available']<0:
        abort(409,'Not enough available finished stock for this part, revision and finish. Review Inventory or reduce the stock request. Nothing was reserved.')


def guard_departure(conn,tenant,tid,quantity):
    balance=job_balance(conn,tenant,tid)
    if balance and (quantity>balance['on_hand'] or quantity>balance['available']+balance['job_reserved']):
        abort(409,'Inventory is short or reserved for another order. Review Inventory before shipping; no departure was recorded.')


def register(app,db,roles_required,now):
    @app.context_processor
    def context():return dict(inventory_enabled=lambda:bool(config(db(),g.tenant['id'])),inventory_job_balance=lambda tid:job_balance(db(),g.tenant['id'],tid))

    @app.route('/inventory',methods=['GET','POST'])
    @roles_required('admin','planner','management','operator')
    def inventory():
        if request.method=='POST':
            if request.form.get('action')=='enable':abort(403,'Only a platform admin can activate the Inventory add-on.')
            if not {'admin','planner'}.intersection(g.roles):abort(403)
            with db():
                db().execute('BEGIN IMMEDIATE')
                token=request.form.get('token','')
                if not token or token!=session.get('inventory_token'):abort(409,'Reload Inventory before saving.')
                # Retry of the same form must never duplicate stock.
                for e in db().execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action IN ('inventory_adjusted','inventory_released','inventory_enabled')",(g.tenant['id'],)):
                    if json.loads(e['detail']).get('token')==token:return redirect(url_for('inventory'))
                action=request.form.get('action');cfg=config(db(),g.tenant['id'])
                from .intake import actor
                actor(db(),g.tenant['id'],g.user['id'],('admin','planner'))
                if not cfg:abort(409,'Contact your platform admin to activate the Inventory add-on first.')
                if cfg:
                    data=snapshot(db(),g.tenant['id'])
                    if request.form.get('version')!=str(data['version']):abort(409,'Inventory changed. Reload before saving.')
                    try:amount=int(request.form.get('quantity',''))
                    except ValueError:abort(400,'Enter a whole piece quantity.')
                    if not -10000000<=amount<=10000000:abort(400,'Enter a quantity within 10 million pieces.')
                    counting=action=='adjust' and request.form.get('entry_mode')=='count'
                    if amount==0 and not counting:abort(400,'Enter a nonzero adjustment.')
                    if counting and (amount<0 or request.form.get('count_version')!=count_version(data)):abort(409,'Stock changed or the count is invalid. Refresh Inventory and check the shelf count before saving.')
                    if action=='adjust':
                        part=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id=?',(g.tenant['id'],request.form.get('part_id'))).fetchone()
                        if not part:abort(400,'Choose a part and revision.')
                        from .stock_finishes import collect
                        variant=collect(db(),g.tenant['id'],part,request.form)
                        finish,label=finish_key(variant);key=(part['pn'],part['revision'],finish)
                        reason='Count correction' if counting else request.form.get('reason');note=request.form.get('note','').strip()
                        if reason not in REASONS or len(note)>500:abort(400,'Choose a reason and keep the note within 500 characters.')
                        if reason in {'Opening balance','Stock received','Customer return — inspected and usable'} and amount<0:abort(400,'Use a positive quantity for received stock.')
                        if reason=='Damage / scrap' and amount>0:abort(400,'Use a negative quantity to remove damaged stock.')
                        balance=next((r for r in data['rows'] if r['key']==json.dumps(key)),dict(on_hand=0,available=0))
                        counted=amount if counting else None
                        if counting:amount-=balance['on_hand']
                        if amount<0 and amount+min(balance['on_hand'],balance['available'])<0:abort(409,'This adjustment would remove reserved stock or make the balance negative. Resolve its reservations first.')
                        audit(db(),g.tenant['id'],g.user['id'],'inventory_adjusted',dict(token=token,key=key,finish=label,delta=amount,reason=reason,note=note,counted=counted),now())
                    elif action=='release':
                        tid=request.form.get('ticket_id');job=data['jobs'].get(tid)
                        if not job or job['stock']:abort(400,'Choose a production job.')
                        from .fulfillment import progress
                        p=progress(db(),g.tenant['id'],job['ticket'])
                        # Release only finished, unpacked pieces belonging to this order.
                        if amount<1 or amount>job['reserved'] or amount>p['available']:abort(409,'Only finished, unpacked pieces still reserved for this production job can enter available stock.')
                        guard_departure(db(),g.tenant['id'],tid,amount)
                        from .pack_groups import active_for
                        if active_for(db(),g.tenant['id'],tid):abort(409,'Remove this job from its pack-together group before receiving it into shelf stock.')
                        unit_ids=[]
                        if p['serial']:
                            already=stored_units(db(),g.tenant['id'])
                            unit_ids=[u['id'] for u in db().execute("SELECT s.id FROM active_serial_units s WHERE s.tenant_id=? AND s.ticket_id=? AND s.state='accepted' AND NOT EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='pack')",(g.tenant['id'],tid)) if u['id'] not in already]
                            from .lots import quantity
                            if sum(quantity(db(),g.tenant['id'],uid) for uid in unit_ids)!=amount:abort(409,'For lot or serial jobs, receive all currently finished, unpacked travelers into stock together.')
                        from .lots import pending_checks
                        if pending_checks(db(),g.tenant['id'],tid,unit_ids,'pack'):abort(409,'Complete the production/packing business checkpoints before receiving finished goods into stock.')
                        audit(db(),g.tenant['id'],g.user['id'],'inventory_released',dict(token=token,ticket_id=tid,quantity=amount,unit_ids=unit_ids),now())
                        db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],tid))
                        db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],tid,g.user['id'],'finished_goods_stored',json.dumps(dict(quantity=amount,unit_ids=unit_ids)),now()))
                    else:abort(400,'Choose an inventory action.')
            return redirect(url_for('inventory'))
        data=snapshot(db(),g.tenant['id']);session['inventory_token']=secrets.token_hex(24)
        from .stock_finishes import library,choices
        parts=db().execute('SELECT * FROM part_revisions WHERE tenant_id=? ORDER BY pn,revision',(g.tenant['id'],)).fetchall()
        lib=library(db(),g.tenant['id'])
        return render_template('inventory.html',data=data,count_version=count_version(data),parts=parts,choices={p['id']:choices(lib,p['id']) for p in parts},reasons=REASONS)
