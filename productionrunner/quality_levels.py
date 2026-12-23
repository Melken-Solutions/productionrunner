"""Tenant QC defaults, job-scoped policy and explicit production release without inspection."""
import json
from flask import abort,g,request,render_template,redirect,url_for

LEVELS={'full':'Full QC','standard':'Standard QC','none':'No QC'}


PLANS={'essentials':('Essentials',('none',)), 'professional':('Professional',('none','standard')), 'quality_plus':('Quality Plus',('none','standard','full'))}


def subscription(conn,tenant,before=None):
    sql="SELECT id,detail FROM platform_events WHERE tenant_id=? AND action='quality_plan_saved'"
    args=[tenant]
    if before is not None:sql+=' AND created_at<=?';args.append(before)
    row=conn.execute(sql+' ORDER BY id DESC LIMIT 1',args).fetchone()
    if not row:return dict(plan='legacy',name='Existing access — unchanged',levels=tuple(LEVELS),version=0)
    key=json.loads(row['detail'])['plan'];name,levels=PLANS[key]
    return dict(plan=key,name=name,levels=levels,version=row['id'])


def require_level(conn,tenant,chosen):
    if chosen not in subscription(conn,tenant)['levels']:
        abort(403,'This QC level is not included in your plan. Contact your platform admin to change plans.')


def organization(conn,tenant,before=None):
    sql="SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='quality_level_saved'"
    args=[tenant]
    if before is not None:sql+=' AND created_at<=?';args.append(before)
    row=conn.execute(sql+' ORDER BY id DESC LIMIT 1',args).fetchone()
    result=dict(level=json.loads(row['detail'])['level'],version=row['id']) if row else dict(level='full',version=0)
    allowed=subscription(conn,tenant,before)['levels']
    if result['level'] not in allowed:result['level']=allowed[-1]
    return result


def policy(conn,tenant,tid):
    row=conn.execute("SELECT id,detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='job_quality_level_changed' ORDER BY id DESC LIMIT 1",(tenant,tid)).fetchone()
    if row:return dict(level=json.loads(row['detail'])['level'],version=row['id'])
    ticket=conn.execute('SELECT created_at FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()
    if not ticket:abort(404)
    return organization(conn,tenant,ticket['created_at'])


def level(conn,tenant,tid):return policy(conn,tenant,tid)['level']


def finish_state(conn,tenant,tid,event,unit=None):
    """Called only after the last operation has been recorded in the same transaction."""
    p=policy(conn,tenant,tid)
    if p['level']!='none':return 'awaiting_inspection'
    from .lots import quantity
    amount=quantity(conn,tenant,unit) if unit else conn.execute('SELECT quantity FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()[0]
    event(tid,'production_completed_without_qc',json.dumps(dict(unit_id=unit,quantity=amount,policy=p,inspection_performed=False)))
    from .local_stock import receive
    recorded=conn.execute("SELECT actor_id,created_at FROM events WHERE tenant_id=? AND ticket_id=? AND action='production_completed_without_qc' ORDER BY id DESC LIMIT 1",(tenant,tid)).fetchone()
    receive(conn,tenant,tid,recorded['actor_id'],recorded['created_at'],unit)
    return 'accepted'


def register(app,db,roles_required,now,lock_ticket,event):
    @app.context_processor
    def context():return dict(quality_level=lambda tid:level(db(),g.tenant['id'],tid),quality_labels=LEVELS)

    @app.route('/admin/quality-control',methods=['GET','POST'])
    @roles_required('admin')
    def quality_control_admin():
        if request.method=='POST':
            with db():
                db().execute('BEGIN IMMEDIATE')
                old=organization(db(),g.tenant['id']);chosen=request.form.get('level')
                if chosen not in LEVELS:abort(400,'Choose a QC level.')
                require_level(db(),g.tenant['id'],chosen)
                if request.form.get('version')!=str(old['version']):abort(409,'Quality settings changed. Reload.')
                db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'quality_level_saved','user:'+str(g.user['id']),json.dumps(dict(level=chosen,before=old)),now()))
            return redirect(url_for('quality_control_admin'))
        return render_template('quality_control.html',policy=organization(db(),g.tenant['id']),subscription=subscription(db(),g.tenant['id']))

    @app.route('/tickets/<ticket_id>/quality-control',methods=['GET','POST'])
    @roles_required('admin')
    def job_quality_control(ticket_id):
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id)).fetchone()
        if not ticket:abort(404)
        if request.method=='POST':
            with db():
                ticket=lock_ticket(ticket_id)
                from .production_controls import require_active
                from .work_tracking import open_sessions
                require_active(db(),g.tenant['id'],ticket_id)
                chosen=request.form.get('level');reason=request.form.get('reason','')
                if chosen not in LEVELS or reason not in {'Match organization policy','Customer requirement changed','Correct planning setup'}:abort(400,'Choose a QC level and reason.')
                require_level(db(),g.tenant['id'],chosen)
                units=db().execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchall()
                if ticket['state'] in {'accepted','held'} or any(u['state'] in {'accepted','held'} for u in units):abort(409,'Accepted or held work keeps its QC history. Resolve it through the existing disposition process.')
                if any(s['ticket_id']==ticket_id for s in open_sessions(db(),g.tenant['id'])):abort(409,'Stop open work sessions before changing this job’s QC level.')
                for table in ('inspections','unit_inspections','outside_moves','rework_cases','fulfillment_records'):
                    if db().execute(f'SELECT 1 FROM {table} WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],ticket_id)).fetchone():abort(409,'This job has inspection, vendor, rework or shipping history. Keep its current QC level.')
                if db().execute("SELECT 1 FROM first_piece_results WHERE tenant_id=? AND ticket_id=? AND result='fail'",(g.tenant['id'],ticket_id)).fetchone():abort(409,'Resolve failed first-piece work before changing QC.')
                event(ticket_id,'job_quality_level_changed',json.dumps(dict(level=chosen,before=policy(db(),g.tenant['id'],ticket_id),reason=reason)))
                if chosen=='none':
                    from .serials import update_unit_state
                    for u in units:
                        if u['state']=='awaiting_inspection':update_unit_state(db(),u,finish_state(db(),g.tenant['id'],ticket_id,event,u['id']))
                    if not units and ticket['state']=='awaiting_inspection':
                        db().execute('UPDATE tickets SET state=? WHERE tenant_id=? AND id=?',(finish_state(db(),g.tenant['id'],ticket_id,event),g.tenant['id'],ticket_id))
                db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id))
            return redirect(url_for('ticket_detail',ticket_id=ticket_id))
        return render_template('quality_control.html',policy=policy(db(),g.tenant['id'],ticket_id),ticket=ticket,subscription=subscription(db(),g.tenant['id']))
