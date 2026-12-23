"""Opt active jobs into quantity handoffs without rewriting recorded work."""
import json
from flask import abort, g, redirect, url_for
from .lots import create, enabled as lot_enabled


def enabled(conn, tenant, tid):
    return conn.execute("SELECT 1 FROM events WHERE tenant_id=? AND ticket_id=? AND action='partial_fulfillment_enabled'", (tenant,tid)).fetchone() is not None


def converted(conn, tenant, tid):
    return conn.execute("SELECT 1 FROM events WHERE tenant_id=? AND ticket_id=? AND action='batch_quantity_tracking_enabled'", (tenant,tid)).fetchone() is not None


def enable(conn, tenant, ticket, event):
    tid=ticket['id']
    from .production_controls import require_active
    require_active(conn,tenant,tid)
    if enabled(conn,tenant,tid):return
    if ticket['tracking']!='batch':abort(409,'Serial-number jobs already move individual units; keep their serial identities.')
    from .stock_orders import info
    if info(conn,tenant,tid):abort(409,'Use stock-picking quantities for inventory fulfillment.')
    if not lot_enabled(conn,tenant,tid):
        if ticket['state'] not in ('ready','in_progress','awaiting_inspection'):abort(409,'This batch has inspection or fulfillment history. Keep its accepted shipment quantities and original traveler.')
        if conn.execute('SELECT 1 FROM lot_batch_conversions WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone():abort(409,'This batch contains consolidated traveler history and needs a reviewed split.')
        for table in ('active_serial_units','inspections','outside_moves','fulfillment_records','rework_cases','shipping_boxes','customer_returns'):
            if conn.execute(f'SELECT 1 FROM {table} WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone():abort(409,'Existing inspection, vendor or shipping records need review before converting this batch.')
        from .work_tracking import open_sessions
        if any(s['ticket_id']==tid for s in open_sessions(conn,tenant)):abort(409,'Stop the open batch work session, then enable partial production. Recorded work time will be preserved.')
        ops=conn.execute('SELECT * FROM operations WHERE tenant_id=? AND ticket_id=? ORDER BY sequence',(tenant,tid)).fetchall()
        done=[o for o in ops if o['completed_by'] is not None]
        if done!=ops[:len(done)]:abort(409,'The completed route is not a continuous sequence. Review it first.')
        conn.execute('INSERT INTO lot_jobs VALUES(?,?) ON CONFLICT(ticket_id) DO NOTHING',(tenant,tid))
        uid=create(conn,tenant,tid,ticket['quantity'])
        for op in done:
            conn.execute('INSERT INTO unit_completions VALUES(?,?,?,?,?,?)',(tenant,tid,uid,op['id'],op['completed_by'],op['completed_at']))
        state='awaiting_inspection' if ops and len(done)==len(ops) else 'in_progress' if ticket['state']=='in_progress' or done else 'ready'
        conn.execute('UPDATE serial_units SET state=? WHERE tenant_id=? AND id=?',(state,tenant,uid))
        event(tid,'batch_quantity_tracking_enabled',json.dumps(dict(unit_id=uid,quantity=ticket['quantity'],inherited_operations=[dict(o) for o in done],reason='Planner enabled partial production after job creation; original batch history retained')))
    from .local_stock import job
    reason = ('Partial production for shelf stock approved' if (job(conn,tenant,tid) or {}).get('local')
              else 'Planner approved partial production and shipping; inspection, shipping checkpoints and pack-together restrictions remain required')
    event(tid,'partial_fulfillment_enabled',json.dumps(dict(reason=reason)))
    conn.execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(tenant,tid))


def register(app,db,roles_required,lock_ticket,event):
    @app.context_processor
    def context():
        return dict(partial_fulfillment_enabled=lambda tid:enabled(db(),g.tenant['id'],tid))

    @app.post('/tickets/<ticket_id>/allow-partials')
    @roles_required('planner','admin')
    def allow_partials(ticket_id):
        from .intake import actor
        with db():
            ticket=lock_ticket(ticket_id)
            actor(db(),g.tenant['id'],g.user['id'],('planner','admin'))
            enable(db(),g.tenant['id'],ticket,event)
        return redirect(url_for('lot_dashboard',ticket_id=ticket_id))
