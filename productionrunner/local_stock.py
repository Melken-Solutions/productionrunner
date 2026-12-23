"""Explicit local-stock destination; receipt accompanies production acceptance."""
import json
from flask import abort, g, request


def setting(conn,tenant):
    row=conn.execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action='local_stock_destination_saved' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    return json.loads(row['detail']).get('destination_id') if row else None


def request_choice(conn,tenant,rid):
    row=conn.execute("SELECT detail FROM intake_events WHERE tenant_id=? AND request_id=? AND action='delivery_destination_selected' ORDER BY id DESC LIMIT 1",(tenant,rid)).fetchone()
    return json.loads(row['detail']) if row else dict(destination_id=None,local=False,name='')


def destination_types(conn,tenant):
    types={}
    for row in conn.execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action='destination_type_saved' ORDER BY id",(tenant,)):
        data=json.loads(row['detail']);types[data['destination_id']]=data['kind']
    local=setting(conn,tenant)
    if local:types[local]='warehouse'
    return types


def collect(conn,tenant,form,previous=None):
    if 'delivery_destination_id' not in form:return previous or dict(destination_id=None,local=False,name='')
    ident=form.get('delivery_destination_id','')
    kind=form.get('delivery_kind','')
    if 'delivery_kind' in form and not kind:abort(400,'Choose warehouse or customer delivery.')
    if kind and kind not in {'warehouse','customer'}:abort(400,'Choose warehouse or customer delivery.')
    if not ident:
        if kind=='warehouse':abort(400,'Choose a warehouse for this request.')
        return dict(destination_id=None,local=False,name='')
    if not ident.isdecimal() or len(ident)>10:abort(400,'Choose a valid delivery destination.')
    d=conn.execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(tenant,ident)).fetchone()
    if not d:abort(400,'Choose an active delivery destination.')
    if kind and destination_types(conn,tenant).get(d['id'],'customer')!=kind:abort(400,'Choose a destination matching the delivery type.')
    local=d['id']==setting(conn,tenant)
    from .inventory import config
    if local and not config(conn,tenant):abort(409,'Platform Admin must activate Inventory before planning local-stock production.')
    return dict(destination_id=d['id'],local=local,name=d['name'])


def save(conn,tenant,user,rid,value,stamp):
    conn.execute('INSERT INTO intake_events(tenant_id,request_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,rid,user,'delivery_destination_selected',json.dumps(value),stamp))


def job(conn,tenant,tid):
    row=conn.execute("SELECT detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='production_destination_selected' ORDER BY id LIMIT 1",(tenant,tid)).fetchone()
    return json.loads(row['detail']) if row else None


def receive(conn,tenant,tid,user,stamp,unit=None):
    destination=job(conn,tenant,tid)
    if not destination or not destination['local']:return
    from .inventory import config,released,stored_units,audit
    if not config(conn,tenant):abort(409,'Inventory must be active for local-stock production.')
    if unit:
        if unit in stored_units(conn,tenant):return
        pending=conn.execute('SELECT 1 FROM operations o WHERE o.tenant_id=? AND o.ticket_id=? AND NOT EXISTS(SELECT 1 FROM unit_completions c WHERE c.tenant_id=o.tenant_id AND c.operation_id=o.id AND c.unit_id=?)',(tenant,tid,unit)).fetchone()
        from .lots import quantity
        amount=quantity(conn,tenant,unit)
    else:
        if released(conn,tenant).get(tid):return
        pending=conn.execute('SELECT 1 FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by IS NULL',(tenant,tid)).fetchone()
        amount=conn.execute('SELECT quantity FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()[0]
    if pending:return
    data=dict(ticket_id=tid,quantity=amount,unit_ids=[unit] if unit else [],automatic=True,destination=destination['name'])
    audit(conn,tenant,user,'inventory_released',data,stamp)
    conn.execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,tid,user,'finished_goods_stored',json.dumps(data),stamp))


def shelf_destination(conn, tenant, ticket, unit=None):
    """Use the saved route or an actual shelf receipt for this traveler."""
    tid=ticket['id']
    uid=unit['id'] if unit else None
    cache=g.setdefault('shelf_destinations', {})
    if (tenant,tid) not in cache:
        destination=job(conn,tenant,tid) or {}
        name=destination.get('name') if destination.get('local') else None
        stored={}
        if not name:
            receipts=[json.loads(r['detail']) for r in conn.execute(
                "SELECT detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='finished_goods_stored'",
                (tenant,tid))]
            for receipt in receipts:
                for code in receipt.get('unit_ids',[]):
                    stored[code]=receipt.get('destination') or 'Main stock'
            if receipts and sum(r['quantity'] for r in receipts)==ticket['quantity']:
                stored[None]=receipts[-1].get('destination') or 'Main stock'
        cache[tenant,tid]=name,stored
    name,stored=cache[tenant,tid]
    return name or stored.get(uid)


def register(app,db,roles_required,now):
    @app.context_processor
    def context():
        def choices():
            if not g.tenant:return []
            types=destination_types(db(),g.tenant['id'])
            return [dict(d,kind=types.get(d['id'],'customer')) for d in db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],))]
        return dict(shelf_destination=lambda ticket,unit=None:shelf_destination(db(),g.tenant['id'],ticket,unit),destination_types=lambda:destination_types(db(),g.tenant['id']),delivery_destinations=choices,local_stock_destination=lambda:setting(db(),g.tenant['id']),delivery_choice=lambda rid:request_choice(db(),g.tenant['id'],rid),production_destination=lambda tid:job(db(),g.tenant['id'],tid))

    @app.post('/admin/destination-type')
    @roles_required('admin')
    def destination_type_settings():
        from flask import redirect,url_for
        from .intake import actor
        from .inventory import audit
        with db():
            db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('admin',))
            raw=request.form.get('destination_id','');kind=request.form.get('kind')
            if not raw.isdecimal() or len(raw)>10 or kind not in {'warehouse','customer'}:abort(400,'Choose a destination and type.')
            dest=db().execute('SELECT id FROM shipping_destinations WHERE tenant_id=? AND id=?',(g.tenant['id'],raw)).fetchone()
            if not dest:abort(404,'Unknown destination.')
            if dest['id']==setting(db(),g.tenant['id']) and kind!='warehouse':abort(409,'The local inventory destination must remain a warehouse.')
            audit(db(),g.tenant['id'],g.user['id'],'destination_type_saved',dict(destination_id=dest['id'],kind=kind),now())
        return redirect(url_for('shipping_admin'))

    @app.post('/admin/local-stock-destination')
    @roles_required('admin')
    def local_stock_settings():
        from flask import redirect,url_for
        from .intake import actor
        from .inventory import audit
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(),g.tenant['id'],g.user['id'],('admin',))
            raw=request.form.get('destination_id','')
            if raw and (not raw.isdecimal() or len(raw)>10):abort(400,'Choose a valid destination.')
            dest=db().execute('SELECT id FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],raw)).fetchone() if raw else None
            if raw and not dest:abort(400,'Choose an active destination in this organization.')
            audit(db(),g.tenant['id'],g.user['id'],'local_stock_destination_saved',dict(destination_id=dest['id'] if dest else None),now())
        return redirect(url_for('shipping_admin'))


def stages(conn,tenant,*,rid=None,tid=None):
    """Local production ends at acceptance and automatic inventory receipt."""
    choice=request_choice(conn,tenant,rid) if rid else job(conn,tenant,tid)
    return ('inspection',) if choice and choice.get('local') else ('inspection','packing','shipping')


def destinations(conn,tenant):
    """Current job destinations for queue displays; original requests stay intact."""
    result={}
    for row in conn.execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND action='production_destination_selected' ORDER BY id",(tenant,)):
        result.setdefault(row['ticket_id'],json.loads(row['detail']))
    return result
