"""One-screen packing and departure for an explicitly planned related-job group."""
import json
from flask import abort, g, request, redirect, url_for, session
from werkzeug.datastructures import MultiDict
from .fulfillment import progress, packing_checks, departure_checks, record_movement
from .pack_groups import groups, status, guard_departure
from .intake import actor
from .production_controls import require_active


def workspace(conn,tenant,group):
    state=status(conn,tenant,group);items=[];boxes=[]
    for member in state['members']:
        tid=member['ticket_id']
        ticket=conn.execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()
        if not ticket:continue
        delivery=progress(conn,tenant,ticket)
        plan,pack_checks=packing_checks(conn,tenant,tid)
        _,ship_checks=departure_checks(conn,tenant,tid)
        units=[dict(u) for u in conn.execute("SELECT s.id,s.serial,COALESCE(l.quantity,1) AS quantity,EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='pack') AS packed,EXISTS(SELECT 1 FROM fulfillment_active_units f WHERE f.tenant_id=s.tenant_id AND f.unit_id=s.id AND f.kind='depart') AS departed FROM active_serial_units s LEFT JOIN production_lots l ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.ticket_id=? AND s.state='accepted' AND COALESCE(l.scrapped,0)=0 ORDER BY s.serial",(tenant,tid))]
        pack_units=[u for u in units if not u['packed']]
        ship_units=[u for u in units if u['packed'] and not u['departed']]
        needed=max(0,member['remaining']-member['packed'])
        cap=min(needed,delivery['available']) if not member['blocked'] else 0
        pending=[dict(r) for r in conn.execute('SELECT name,stage FROM fulfillment_checks c WHERE tenant_id=? AND ticket_id=? AND NOT EXISTS(SELECT 1 FROM fulfillment_check_results r WHERE r.tenant_id=c.tenant_id AND r.check_id=c.id)',(tenant,tid))]
        items.append(dict(member,ticket=ticket,serial=delivery['serial'],pack_amount=cap,plan_id=plan['id'] if plan else 0,
            pack_checks=pack_checks,ship_checks=ship_checks,pack_units=pack_units,ship_units=ship_units,
            select_pack_units=sum(u['quantity'] for u in pack_units)==cap,select_ship_units=sum(u['quantity'] for u in ship_units)==member['remaining'],pending_pack=[r['name'] for r in pending if r['stage']=='pack'],pending_ship=[r['name'] for r in pending]))
        boxes.extend(dict(b) for b in conn.execute("SELECT b.*,f.quantity FROM shipping_boxes b JOIN fulfillment_active_records f ON f.tenant_id=b.tenant_id AND f.id=b.pack_record_id LEFT JOIN shipping_loads s ON s.tenant_id=b.tenant_id AND s.id=b.load_id WHERE b.tenant_id=? AND b.ticket_id=? AND b.voided=0 AND (s.id IS NULL OR s.state!='departed')",(tenant,tid)))
    load=None;manifest_ready=False
    load_ids={b['load_id'] for b in boxes}
    if boxes and len(load_ids)==1 and None not in load_ids:
        load=conn.execute('SELECT * FROM shipping_loads WHERE tenant_id=? AND id=?',(tenant,next(iter(load_ids)))).fetchone()
        totals={}
        for b in conn.execute('SELECT b.ticket_id,f.quantity FROM shipping_boxes b JOIN fulfillment_active_records f ON f.tenant_id=b.tenant_id AND f.id=b.pack_record_id WHERE b.tenant_id=? AND b.load_id=? AND b.voided=0',(tenant,load['id'])):
            totals[b['ticket_id']]=totals.get(b['ticket_id'],0)+b['quantity']
        manifest_ready=load['state']=='ready' and totals=={m['ticket_id']:m['remaining'] for m in items if m['remaining']}
    destination=conn.execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=?',(tenant,group['destination_id'])).fetchone()
    receipts=[]
    for e in conn.execute("SELECT e.created_at,e.detail,u.username FROM auth_events e LEFT JOIN users u ON u.id=e.user_id WHERE e.tenant_id=? AND e.action='pack_group_movement' ORDER BY e.id DESC",(tenant,)):
        detail=json.loads(e['detail'])
        if detail['group_id']==group['id']:receipts.append(dict(detail,created_at=e['created_at'],username=e['username']))
    return dict(items=items,state=state,boxed=bool(boxes),load=load,manifest_ready=manifest_ready,destination=destination,receipts=receipts,
        common_pack=next((m['pack_checks'][:4] for m in items if m['pack_checks']),[]),common_ship=next((m['ship_checks'][:4] for m in items if m['ship_checks']),[]))


def validate_manifest_selection(conn,tenant,group_id,selected,quantities):
    group=groups(conn,tenant).get(group_id)
    if not group or group['released']:abort(409,'The pack-together group changed. Reload before shipping.')
    expected={m['ticket_id']:m['remaining'] for m in status(conn,tenant,group)['members'] if m['remaining']}
    if len(selected)!=len(set(selected)) or set(selected)!=set(expected) or quantities!=expected:
        abort(409,'Select every outstanding related job and use a manifest containing exactly these group quantities.')


def register(app,db,roles_required,now,event):
    @app.post('/pack-together/<int:group_id>/<kind>')
    @roles_required('operator','planner','admin')
    def group_movement(group_id,kind):
        if kind not in {'pack','depart'}:abort(404)
        if request.form.get('confirm')!='yes':abort(400,'Confirm the physical action.')
        chosen=request.form.getlist('job')
        if not chosen or len(set(chosen))!=len(chosen):abort(400,'Select the jobs to process.')
        notes=request.form.get('notes','').strip()
        if len(notes)>1000:abort(400,'Keep the note within 1000 characters.')
        reference=request.form.get('reference','').strip()
        method=request.form.get('method','external')
        if kind=='depart' and (not 1<=len(reference)<=500 or method not in {'external','internal','pickup'}):abort(400,'Enter the actual shipment reference and departure type once for the group.')
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(),g.tenant['id'],g.user['id'],('operator','planner','admin'))
            group=groups(db(),g.tenant['id']).get(group_id)
            if not group:abort(404)
            if group['released']:abort(409,'Separate departures were approved. Use the individual job screens.')
            work=workspace(db(),g.tenant['id'],group)
            if work['state']['complete']:abort(409,'These grouped quantities have already departed.')
            members={m['ticket_id']:m for m in work['items']}
            if not set(chosen)<=set(members):abort(400,'Select only jobs in this group.')
            if kind=='depart':
                if work['boxed']:abort(409,'These jobs have box/label records. Confirm from the shared manifest on this page.')
                if set(chosen)!={m['ticket_id'] for m in work['items'] if m['remaining']}:abort(409,'Ship every outstanding related job together, or ask planning to approve a split.')
                if not work['destination'] or not work['destination']['active']:abort(409,'The destination needs planner review.')
                guard_departure(db(),g.tenant['id'],{tid:members[tid]['remaining'] for tid in chosen},group['destination_id'])
            records=[]
            for tid in chosen:
                m=members[tid];ticket=m['ticket'];require_active(db(),g.tenant['id'],tid)
                if str(ticket['version'])!=request.form.get('version_'+tid):abort(409,'A selected job changed. Reload; nothing was recorded.')
                if str(m['plan_id'])!=request.form.get('plan_'+tid):abort(409,'A selected Job Plan changed. Reload and review its checks.')
                try:amount=int(request.form.get('quantity_'+tid,''))
                except ValueError:abort(400,'Enter whole piece quantities.')
                if kind=='pack' and not 1<=amount<=m['pack_amount']:abort(409,'Packing quantity exceeds the accepted pieces still needed for this group.')
                if kind=='depart' and amount!=m['remaining']:abort(409,'Ship the outstanding group quantity, or ask planning to approve a split.')
                selected=request.form.getlist('unit_'+tid)
                if m['serial']:
                    options={u['id']:u['quantity'] for u in m['pack_units' if kind=='pack' else 'ship_units']}
                    if len(selected)!=len(set(selected)) or not set(selected)<=set(options) or sum(options[u] for u in selected)!=amount:abort(409,'Select the whole travelers matching this job quantity. Split a lot first if needed.')
                elif selected:abort(400,'Whole-batch jobs do not use traveler selection.')
                prefix='packing' if kind=='pack' else 'departure'
                form=MultiDict({'touch_'+prefix:'yes',prefix+'_plan_id':str(m['plan_id']),'quantity':str(amount),'notes':notes})
                form.setlist('unit_id',selected)
                for i in range(len(m['pack_checks' if kind=='pack' else 'ship_checks'])):form[prefix+'_check_'+str(i)]='pass'
                destination=(work['destination']['name']+' — '+work['destination']['address']) if kind=='depart' else ''
                record=record_movement(db(),g.tenant['id'],g.user['id'],ticket,kind,form,now,event,notes=notes,destination=destination,reference=reference if kind=='depart' else '',method=method if kind=='depart' else '')
                records.append(dict(ticket_id=tid,record_id=record,quantity=amount))
                event(tid,'pack_together_'+('packed' if kind=='pack' else 'shipped'),json.dumps(dict(group_id=group_id,record_id=record,quantity=amount,reference=reference)))
            db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'pack_group_movement','user:'+str(g.user['id']),json.dumps(dict(group_id=group_id,kind=kind,records=records,reference=reference)),now()))
        session['group_feedback']=f"Saved: {len(records)} jobs {'packed' if kind=='pack' else 'shipped'}, {sum(r['quantity'] for r in records)} pieces."
        return redirect(url_for('pack_group_detail',group_id=group_id))
