"""Shared priority changes and atomic multi-job HOT updates."""
import re
from urllib.parse import urlsplit
from flask import abort, g, request, redirect, url_for, session
from .intake import actor


def apply_priority(conn, tenant, ticket, priority, now, event):
    ticket_id=ticket['id']
    if priority != ticket['hot_priority']:
        if priority is None:
            conn.execute('DELETE FROM ticket_priorities WHERE tenant_id=? AND ticket_id=?', (tenant, ticket_id))
        else:
            conn.execute('INSERT INTO ticket_priorities(tenant_id,ticket_id,priority,hot_since) VALUES(?,?,?,?) '
                         'ON CONFLICT(ticket_id) DO UPDATE SET priority=excluded.priority',
                         (tenant, ticket_id, priority, now()))
        conn.execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?', (tenant, ticket_id))
        before = f"HOT {ticket['hot_priority']}" if ticket['hot_priority'] is not None else 'Normal'
        after = f'HOT {priority}' if priority is not None else 'Normal'
        event(ticket_id, 'priority_changed', f'{before} → {after}')
        if ticket['hot_priority'] is None and priority is not None:
            from .hot_alerts import emit
            emit(conn,tenant,ticket_id,event)


def eligible(conn, tenant):
    return {t['id']:t for t in conn.execute("SELECT t.id,t.version,p.priority AS hot_priority FROM tickets t LEFT JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id WHERE t.tenant_id=? AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) AND t.quantity>COALESCE((SELECT SUM(f.quantity) FROM fulfillment_active_records f WHERE f.tenant_id=t.tenant_id AND f.ticket_id=t.id AND f.kind='depart'),0)",(tenant,))}


def register(app, db, roles_required, now, event):
    @app.context_processor
    def context():
        return dict(bulk_hot_candidates=lambda:eligible(db(),g.tenant['id']) if {'admin','planner'} & set(g.roles) else {})

    @app.post('/tickets/bulk-hot')
    @roles_required('planner','admin')
    def bulk_hot():
        chosen=request.form.getlist('job')
        if not 1<=len(chosen)<=100 or len(chosen)!=len(set(chosen)):abort(400,'Select between 1 and 100 different jobs.')
        raw=request.form.get('priority','10')
        if not re.fullmatch(r'[0-9]{1,2}',raw) or not 1<=int(raw)<=99:abort(400,'Choose HOT priority 1–99 (1 is highest).')
        priority=int(raw)
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(),g.tenant['id'],g.user['id'])
            available=eligible(db(),g.tenant['id'])
            selected=[]
            for tid in chosen:
                ticket=available.get(tid)
                if not ticket:abort(409,'A selected job is closed, cancelled or unavailable. Reload the list; nothing was changed.')
                if str(ticket['version'])!=request.form.get('version_'+tid):abort(409,'A selected job changed. Reload the list; nothing was changed.')
                selected.append(ticket)
            changed=sum(t['hot_priority']!=priority for t in selected)
            for ticket in selected:apply_priority(db(),g.tenant['id'],ticket,priority,now,event)
        session['bulk_hot_feedback']=f'{len(selected)} selected jobs are HOT {priority}. {changed} updated.'
        destination=request.form.get('return_to','/')
        try:parsed=urlsplit(destination)
        except ValueError:destination='/';parsed=urlsplit(destination)
        if parsed.scheme or parsed.netloc or parsed.path not in {'/','/requests'}:destination=url_for('index')
        return redirect(destination)
