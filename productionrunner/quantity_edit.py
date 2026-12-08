"""Audited quantity corrections for untouched whole-batch travelers."""
import json
from flask import abort,g,request,render_template,redirect,url_for

REASONS=('Entry correction','ERP order quantity changed','Customer quantity changed')


def blocker(conn,tenant,ticket):
    tid=ticket['id']
    from .pack_groups import active_for
    if active_for(conn,tenant,tid):return 'Release the pack-together grouping before changing its required quantities.'
    if ticket['state']!='ready':return 'Production has progressed. Use a controlled disposition instead of changing historical quantities.'
    if ticket['tracking']!='batch' or ticket['serials'] not in ('','[]'):return 'Serialized travelers require a controlled traveler change.'
    for table in ('serial_units','work_sessions','inspections','fulfillment_records','outside_moves','first_piece_results','rework_cases','lot_batch_conversions'):
        if conn.execute(f'SELECT 1 FROM {table} WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone():return 'This job has traveler or execution history. Its quantities cannot be rewritten here.'
    if conn.execute('SELECT 1 FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by IS NOT NULL',(tenant,tid)).fetchone():return 'An operation has already been completed.'
    if conn.execute('SELECT 1 FROM return_repairs WHERE tenant_id=? AND repair_ticket_id=?',(tenant,tid)).fetchone():return 'Repair-job quantities must match their return receipt.'
    if conn.execute('SELECT 1 FROM fulfillment_checks c JOIN fulfillment_check_results r ON r.tenant_id=c.tenant_id AND r.check_id=c.id WHERE c.tenant_id=? AND c.ticket_id=?',(tenant,tid)).fetchone():return 'An ERP/business checkpoint is already confirmed for this quantity.'
    if conn.execute("SELECT 1 FROM events WHERE tenant_id=? AND ticket_id=? AND action IN ('delivery_schedule_saved','shipment_target_set')",(tenant,tid)).fetchone():return 'This job has a staged shipment plan. Revise that plan through its controlled workflow.'
    from .delivery_schedule import request_schedule
    for req in conn.execute('SELECT id FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)):
        if request_schedule(conn,tenant,req['id'])['mode']=='staged':return 'This request has staged shipment quantities.'
    return ''


def correct(conn,tenant,tid,user,quantity,reason,stamp,expected_version,source='planner'):
    from .production_controls import require_active
    require_active(conn,tenant,tid)
    member=conn.execute('SELECT roles FROM memberships WHERE tenant_id=? AND user_id=?',(tenant,user)).fetchone()
    if not member or not set(member['roles'].split(','))&{'admin','planner'}:abort(403)
    ticket=conn.execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()
    if not ticket:abort(404)
    if str(ticket['version'])!=str(expected_version):abort(409,'This job changed. Reload before saving.')
    issue=blocker(conn,tenant,ticket)
    if issue:abort(409,issue)
    if not isinstance(quantity,int) or not 1<=quantity<=10000 or reason not in REASONS:abort(400,'Choose a whole quantity from 1 to 10000 and a reason.')
    if quantity==ticket['quantity']:return
    detail=dict(before=ticket['quantity'],after=quantity,reason=reason,source=source,order_review_confirmed=True,reprint_required=True)
    reqs=conn.execute('SELECT id,quantity FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchall()
    conn.execute('UPDATE tickets SET quantity=?,version=version+1 WHERE tenant_id=? AND id=?',(quantity,tenant,tid))
    conn.execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,tid,user,'quantity_corrected',json.dumps(detail),stamp))
    from .intake import log
    for req in reqs:
        log(conn,tenant,user,req['id'],'quantity_corrected',dict(detail,ticket_id=tid),stamp)


def register(app,db,roles_required,now,lock_ticket):
    @app.context_processor
    def context():
        def current_quantity(tid):
            row=db().execute('SELECT quantity FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],tid)).fetchone()
            return row['quantity'] if row else None
        return dict(current_ticket_quantity=current_quantity)

    @app.route('/tickets/<ticket_id>/quantity',methods=['GET','POST'])
    @roles_required('planner','admin')
    def edit_ticket_quantity(ticket_id):
        if request.method=='POST':
            if request.form.get('confirm')!='yes':abort(400,'Confirm the corrected quantity against the production request/ERP order.')
            try:amount=int(request.form.get('quantity',''))
            except ValueError:abort(400,'Enter a whole quantity.')
            with db():
                ticket=lock_ticket(ticket_id)
                from .intake import actor
                actor(db(),g.tenant['id'],g.user['id'])
                correct(db(),g.tenant['id'],ticket_id,g.user['id'],amount,request.form.get('reason'),now(),ticket['version'])
            return redirect(url_for('ticket_detail',ticket_id=ticket_id))
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        if not ticket:abort(404)
        return render_template('quantity_edit.html',ticket=ticket,issue=blocker(db(),g.tenant['id'],ticket),reasons=REASONS)
