"""Explicit local-stock destination; receipt accompanies production acceptance."""
import json
from flask import abort, g, request


def setting(conn,tenant):
    row=conn.execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action='local_stock_destination_saved' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    return json.loads(row['detail']).get('destination_id') if row else None


def request_choice(conn,tenant,rid):
    row=conn.execute("SELECT detail FROM intake_events WHERE tenant_id=? AND request_id=? AND action='delivery_destination_selected' ORDER BY id DESC LIMIT 1",(tenant,rid)).fetchone()
    return json.loads(row['detail']) if row else dict(destination_id=None,local=False,name='')


def collect(conn,tenant,form,previous=None):
    if 'delivery_destination_id' not in form:return previous or dict(destination_id=None,local=False,name='')
    ident=form.get('delivery_destination_id','')
    if not ident:return dict(destination_id=None,local=False,name='')
    if not ident.isdecimal() or len(ident)>10:abort(400,'Choose a valid delivery destination.')
    d=conn.execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1',(tenant,ident)).fetchone()
    if not d:abort(400,'Choose an active delivery destination.')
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


def register(app,db,roles_required,now):
    @app.context_processor
    def context():
        def choices():
            if not g.tenant:return []
            return db().execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall()
        return dict(delivery_destinations=choices,local_stock_destination=lambda:setting(db(),g.tenant['id']),delivery_choice=lambda rid:request_choice(db(),g.tenant['id'],rid),production_destination=lambda tid:job(db(),g.tenant['id'],tid))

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
