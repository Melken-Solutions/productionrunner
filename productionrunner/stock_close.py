"""Close only the unfilled balance of a production order for local stock."""
import json

from flask import abort, g, redirect, request, url_for

REASONS = ('Material shortage', 'Scrap or defects', 'Equipment issue',
           'End of production run', 'Stock target changed', 'Other')


def closure(conn, tenant, tid):
    row = conn.execute(
        "SELECT e.detail,e.created_at,u.username FROM events e JOIN users u ON u.id=e.actor_id "
        "WHERE e.tenant_id=? AND e.ticket_id=? AND e.action='stock_closed_short'",
        (tenant, tid)).fetchone()
    if row:
        return dict(json.loads(row['detail']), username=row['username'], date=row['created_at'][:10])


def blocker(conn, tenant, ticket, delivery):
    from .work_tracking import open_sessions
    from .outside_processing import ledger
    tid = ticket['id']
    if delivery['closed'] or not delivery['stored'] or delivery['packed'] or delivery['stored'] != delivery['accepted']:
        return 'Receive the finished pieces into stock before closing short.'
    if any(s['ticket_id'] == tid for s in open_sessions(conn, tenant)):
        return 'Stop active or paused work on this order before closing short.'
    if conn.execute("SELECT 1 FROM active_serial_units s LEFT JOIN production_lots l "
                    "ON l.tenant_id=s.tenant_id AND l.unit_id=s.id WHERE s.tenant_id=? AND s.ticket_id=? "
                    "AND COALESCE(l.scrapped,0)=0 AND s.state IN ('held','awaiting_inspection')",
                    (tenant, tid)).fetchone():
        return 'Resolve holds and pending inspections before closing short.'
    for op in conn.execute('SELECT operation_id FROM outside_steps WHERE tenant_id=? AND ticket_id=?', (tenant, tid)):
        for move in ledger(conn, tenant, op['operation_id']):
            if move['kind']=='send' and move['quantity']>move['received']:
                return 'Receive outstanding vendor pieces before closing short.'
            if move['kind']=='receive' and (not move['inspection'] or move['inspection']['result']!='pass'):
                return 'Resolve returned parts awaiting approval before closing short.'
    return None


def register(app, db, roles_required, lock_ticket, event):
    from .fulfillment import progress
    from .local_stock import job
    from .intake import actor

    @app.context_processor
    def stock_close_context():
        return dict(stock_close_reasons=REASONS,
                    stock_closure=lambda tid: closure(db(), g.tenant['id'], tid))

    @app.post('/tickets/<ticket_id>/close-stock-short')
    @roles_required('planner','admin')
    def close_stock_short(ticket_id):
        with db():
            ticket = lock_ticket(ticket_id)
            tenant = g.tenant['id']
            actor(db(), tenant, g.user['id'])
            destination = job(db(), tenant, ticket_id) or {}
            if not destination.get('local'):
                abort(409, 'Only local stock production orders can close short.')
            delivery = progress(db(), tenant, ticket)
            problem = blocker(db(), tenant, ticket, delivery)
            if problem:
                abort(409, problem)
            if request.form.get('short') != str(delivery['remaining']) or delivery['remaining'] <= 0:
                abort(409, 'The remaining quantity changed. Reload the order.')
            reason = request.form.get('short_reason')
            note = request.form.get('short_note','').strip()
            if reason not in REASONS or (reason=='Other' and not note) or len(note)>500:
                abort(400, 'Choose a reason. For Other, describe why in 500 characters or fewer.')
            event(ticket_id, 'stock_closed_short', json.dumps(dict(
                ordered=ticket['quantity'], stored=delivery['stored'], short=delivery['remaining'],
                destination=destination['name'], reason=reason, note=note)))
            db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?', (tenant,ticket_id))
        return redirect(url_for('ticket_detail',ticket_id=ticket_id))
