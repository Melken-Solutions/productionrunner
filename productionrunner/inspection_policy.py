"""Organization inspection policy, explicit self-inspection, and touch checklists."""
import json
import re
from decimal import Decimal, InvalidOperation
from flask import abort,g,request,render_template,redirect,url_for


FAILURE_REASONS=('Dimension out of tolerance','Wrong part or revision','Burrs or sharp edges','Surface damage or finish','Marking problem','Quantity discrepancy','Other quality issue')
MEASUREMENT_UNITS=('mm','in','degrees','pcs')

def policy(conn,tenant):
    row=conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='inspection_policy_saved' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    return dict(mode=json.loads(row['detail'])['mode'],version=row['id']) if row else dict(mode='independent',version=0)


def legacy_default(cfg):
    from .operation_templates import LEGACY_INSPECTION_CRITERIA
    return (cfg.get('operation_template')=='inspection' and cfg.get('operation_template_version')==0
            and cfg.get('criteria')==LEGACY_INSPECTION_CRITERIA)


def policy_criteria(cfg):
    text=cfg.get('criteria','')
    if legacy_default(cfg):
        text=text.replace('acceptance requires an authorized independent inspector.',
                          'acceptance requires an authorized inspector under the job’s inspection policy.')
    return text


def assessment(conn,tenant,tid,user,unit=None,*,rework=False):
    from .work_tracking import contributed
    from .job_plan import current
    p=current(conn,tenant,tid);cfg=p['data'].get('inspection',{}) if p else {}
    requirement=conn.execute("SELECT id,detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='inspection_requirement_saved' ORDER BY id DESC LIMIT 1",(tenant,tid)).fetchone()
    override=json.loads(requirement['detail']) if requirement else {}
    strict=bool(cfg.get('independent_required') or override.get('independent_required') or re.search(r'\bindependent\b|different inspector',policy_criteria(cfg),re.I))
    measured=bool(cfg.get('measurements_required') or override.get('measurements_required') or re.search(r'(?:record|document|capture)\s+(?:the\s+|actual\s+)?(?:measured|measurements|dimensions|numeric)',cfg.get('criteria',''),re.I))
    original=conn.execute('SELECT 1 FROM unit_completions WHERE tenant_id=? AND unit_id=? AND actor_id=?',(tenant,unit,user)).fetchone() if unit else conn.execute('SELECT 1 FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by=?',(tenant,tid,user)).fetchone()
    repair=conn.execute('SELECT 1 FROM rework_cases WHERE tenant_id=? AND ticket_id=? AND unit_id IS ? AND completed_by=?',(tenant,tid,unit,user)).fetchone()
    own=bool(original or repair or contributed(conn,tenant,tid,unit,user) or any(person['id']==user for person in contributors(conn,tenant,tid,unit)))
    for case in conn.execute('SELECT criteria FROM rework_cases WHERE tenant_id=? AND ticket_id=? AND unit_id IS ?',(tenant,tid,unit)):
        strict = strict or bool(re.search(r'\bindependent\b|different inspector',case['criteria'],re.I))
    from .quality_levels import level
    if not rework and level(conn,tenant,tid)=='standard':strict=measured=False
    selected=policy(conn,tenant)
    return dict(**selected,legacy_default_policy=legacy_default(cfg),self_inspection=own,allowed=not own or (selected['mode']=='small_shop' and not strict),independent_required=strict,measurements_required=measured,requirement_version=requirement['id'] if requirement else 0,plan_id=p['id'] if p else 0)


def checks(conn,tenant,tid):
    from .job_plan import current
    p=current(conn,tenant,tid)
    items=['Part number and drawing revision match the work order','Quantity matches the traveler','Parts are free from unacceptable damage or defects']
    if p:
        items += [line.strip() for line in policy_criteria(p['data']['inspection']).splitlines() if line.strip()]
    return items


def touch_evidence(conn,tenant,tid):
    items=checks(conn,tenant,tid);result=request.form.get('result')
    values=request.form.getlist('check_result')
    if not values:values=[request.form.get(f'check_result_{i}','') for i in range(len(items))]
    reasons=request.form.getlist('check_na_reason') or ['']*len(items)
    if len(values)!=len(items) or len(reasons)!=len(items):abort(400,'Complete each inspection check.')
    allowed_na={'No applicable feature','Not required by this drawing','Not required by this order'}
    for i,value in enumerate(values):
        if value not in {'pass','fail','na'}:abort(400,'Choose a result for every check.')
        if value=='na' and (i<3 or reasons[i] not in allowed_na):abort(400,'Required checks cannot be skipped. Explain each optional N/A result.')
    if result=='pass' and 'fail' in values:abort(400,'A failed check must be held for correction.')
    if result not in {'pass','fail'}:abort(400,'Choose Accept or Hold.')
    notes=request.form.get('notes','').strip()
    if len(notes)>3000:abort(400,'Keep inspection details within 3000 characters.')
    details=[dict(check=item,result=value,reason=reasons[i] if value=='na' else '') for i,(item,value) in enumerate(zip(items,values))]
    failure=request.form.get('failure_reason','')
    if result=='fail' and failure not in FAILURE_REASONS:abort(400,'Choose a reason for the hold.')
    values=request.form.getlist('measurement_value');units=request.form.getlist('measurement_unit');refs=request.form.getlist('measurement_check')
    if len(values)!=len(units) or len(values)!=len(refs) or len(values)>30:abort(400,'Review the measurement entries.')
    measurements=[]
    for value,unit,ref in zip(values,units,refs):
        try:
            number=Decimal(value)
            valid=number.is_finite() and len(value)<=40 and unit in MEASUREMENT_UNITS and ref.isdigit() and int(ref)<len(items)
        except InvalidOperation:valid=False
        if not valid:abort(400,'Enter a valid measurement, unit and check.')
        measurements.append(dict(check=items[int(ref)],value=value,unit=unit))
    return json.dumps(dict(checks=details,details=notes,failure_reason=failure if result=='fail' else '',measurements=measurements))


def contributors(conn,tenant,tid,unit=None):
    from .lots import ancestors
    ids={unit,*ancestors(conn,tenant,unit)} if unit else {r['unit_id'] for r in conn.execute('SELECT unit_id FROM lot_batch_sources WHERE tenant_id=? AND ticket_id=?',(tenant,tid))}
    from .partial_fulfillment import converted
    if unit and converted(conn,tenant,tid):ids.add(None)
    actors=set()
    for row in conn.execute('SELECT unit_id,actor_id FROM unit_completions WHERE tenant_id=? AND ticket_id=?',(tenant,tid)):
        if row['unit_id'] in ids:actors.add(row['actor_id'])
    if not unit:actors.update(r['completed_by'] for r in conn.execute('SELECT completed_by FROM operations WHERE tenant_id=? AND ticket_id=? AND completed_by IS NOT NULL',(tenant,tid)))
    for row in conn.execute("SELECT s.unit_id,e.actor_id FROM work_sessions s JOIN work_events e ON e.tenant_id=s.tenant_id AND e.session_id=s.id WHERE s.tenant_id=? AND s.ticket_id=? AND e.action IN ('start','resume')",(tenant,tid)):
        if row['unit_id']==unit or row['unit_id'] in ids:actors.add(row['actor_id'])
    for row in conn.execute('SELECT unit_id,completed_by FROM rework_cases WHERE tenant_id=? AND ticket_id=? AND completed_by IS NOT NULL',(tenant,tid)):
        if row['unit_id']==unit or row['unit_id'] in ids:actors.add(row['completed_by'])
    for row in conn.execute('SELECT unit_ids,actor_id FROM outside_moves WHERE tenant_id=? AND ticket_id=?',(tenant,tid)):
        if unit is None or ids.intersection(json.loads(row['unit_ids'])):actors.add(row['actor_id'])
    return [dict(r) for r in conn.execute('SELECT u.id,u.username FROM users u JOIN memberships m ON m.user_id=u.id WHERE m.tenant_id=?',(tenant,)) if r['id'] in actors]


def authorize(conn,tenant,tid,user,stamp,unit=None,*,rework=False):
    from .intake import actor
    actor(conn,tenant,user,('inspector',))
    state=assessment(conn,tenant,tid,user,unit,rework=rework)
    if not state['allowed']:abort(403,'This job requires an inspector who did not perform its production or repair work.')
    from .quality_levels import level
    qc='full' if rework else level(conn,tenant,tid)
    if qc=='none':abort(409,'This job does not require inspection.')
    if qc=='standard':
        result=request.form.get('result')
        if result not in {'pass','fail'}:abort(400,'Choose Pass or Hold.')
        failure=request.form.get('failure_reason','')
        if result=='fail' and failure not in FAILURE_REASONS:abort(400,'Choose a hold reason.')
        from .lots import quantity
        amount=quantity(conn,tenant,unit) if unit else conn.execute('SELECT quantity FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()[0]
        if request.form.get('inspected_quantity')!=str(amount):abort(400,'Traveler quantity changed. Reload.')
        evidence=json.dumps(dict(level=qc,result=result,quantity=amount,failure_reason=failure if result=='fail' else '',self_inspection=state['self_inspection']))
        entry=conn.execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,tid,user,'inspection_accountability_recorded',evidence,stamp))
        if unit:conn.execute('INSERT INTO unit_event_links VALUES(?,?,?,?)',(tenant,tid,unit,entry.lastrowid))
        return evidence
    if state['self_inspection'] and request.form.get('self_inspection_confirm')!='yes':abort(400,'Confirm that this will be recorded as self-inspection.')
    touch=request.form.get('touch_inspection')=='yes'
    if touch:
        expected=f"{state['version']}:{state['requirement_version']}:{state['plan_id']}"
        if request.form.get('inspection_policy_version')!=expected:abort(409,'Inspection requirements changed. Reload and review.')
        evidence=touch_evidence(conn,tenant,tid)
        from .lots import quantity
        t=conn.execute('SELECT quantity FROM tickets WHERE tenant_id=? AND id=?',(tenant,tid)).fetchone()
        if request.form.get('inspected_quantity')!=str(quantity(conn,tenant,unit) if unit else t['quantity']):abort(400,'Confirm the entire traveler quantity. Split partial runs before inspection.')
        if state['measurements_required'] and request.form.get('result')=='pass' and not (json.loads(evidence)['measurements'] or request.form.get('notes','').strip()):abort(400,'This plan requires recorded measurements. Enter the measured values before accepting.')
    else:evidence=request.form.get('notes','').strip()
    if not 1<=len(evidence)<=4000:abort(400,'Record inspection evidence, up to 4000 characters.')
    record=dict(**state,unit_id=unit,inspector_id=user,production_contributors=contributors(conn,tenant,tid,unit),result=request.form.get('result'),evidence=evidence,inspection_type='self-inspected' if state['self_inspection'] else 'independent')
    entry=conn.execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,tid,user,'inspection_accountability_recorded',json.dumps(record),stamp))
    if unit:conn.execute('INSERT INTO unit_event_links VALUES(?,?,?,?)',(tenant,tid,unit,entry.lastrowid))
    return evidence


def register(app,db,roles_required,now,lock_ticket):
    @app.context_processor
    def inspection_context():
        return dict(inspection_assessment=lambda ticket,unit=None:assessment(db(),g.tenant['id'],ticket['id'],g.user['id'],unit),inspection_policy=lambda:policy(db(),g.tenant['id']))

    @app.route('/admin/inspection-policy',methods=['GET','POST'])
    @roles_required('admin')
    def inspection_policy_admin():
        if request.method=='POST':
            mode=request.form.get('mode')
            if mode not in {'independent','small_shop'}:abort(400,'Choose an inspection policy.')
            with db():
                db().execute('BEGIN IMMEDIATE')
                from .intake import actor
                actor(db(),g.tenant['id'],g.user['id'],('admin',))
                old=policy(db(),g.tenant['id'])
                if request.form.get('version')!=str(old['version']):abort(409,'Policy changed. Reload before saving.')
                db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'inspection_policy_saved','user:'+str(g.user['id']),json.dumps(dict(mode=mode,before=old)),now()))
            return redirect(url_for('inspection_policy_admin'))
        return render_template('inspection_policy.html',policy=policy(db(),g.tenant['id']))

    @app.post('/tickets/<ticket_id>/inspection-requirements')
    @roles_required('admin','planner')
    def inspection_requirements(ticket_id):
        with db():
            ticket=lock_ticket(ticket_id)
            from .intake import actor
            actor(db(),g.tenant['id'],g.user['id'],('admin','planner'))
            state=assessment(db(),g.tenant['id'],ticket_id,g.user['id'])
            strict=request.form.get('independent_required')=='yes';measured=request.form.get('measurements_required')=='yes'
            if (state['independent_required'] and not strict) or (state['measurements_required'] and not measured):abort(409,'Existing job requirements cannot be relaxed here.')
            db().execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],ticket_id,g.user['id'],'inspection_requirement_saved',json.dumps(dict(independent_required=strict,measurements_required=measured)),now()))
            db().execute('UPDATE tickets SET version=version+1 WHERE tenant_id=? AND id=?',(g.tenant['id'],ticket_id))
        return redirect(url_for('ticket_detail',ticket_id=ticket_id))

    @app.get('/inspection/<code>')
    @roles_required('inspector','admin','planner','operator')
    def inspection_work(code):
        unit=db().execute('SELECT * FROM active_serial_units WHERE tenant_id=? AND id=?',(g.tenant['id'],code)).fetchone()
        tid=unit['ticket_id'] if unit else code
        ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],tid)).fetchone()
        if not ticket:abort(404)
        if not unit and db().execute('SELECT 1 FROM active_serial_units WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],tid)).fetchone():return redirect(url_for('ticket_detail',ticket_id=tid))
        from .lots import quantity
        state=assessment(db(),g.tenant['id'],tid,g.user['id'],unit['id'] if unit else None)
        recorded=None
        if (unit or ticket)['state'] in {'accepted','held'} and not db().execute('SELECT 1 FROM ticket_cancellations WHERE tenant_id=? AND ticket_id=?',(g.tenant['id'],tid)).fetchone():
            table,key=('unit_inspections','unit_id') if unit else ('inspections','ticket_id')
            recorded=db().execute(f'SELECT i.*,u.username FROM {table} i JOIN users u ON u.id=i.inspector_id WHERE i.tenant_id=? AND i.{key}=? ORDER BY i.created_at DESC LIMIT 1',(g.tenant['id'],code)).fetchone()
            if recorded and recorded['result']!=('pass' if (unit or ticket)['state']=='accepted' else 'fail'):recorded=None
        return render_template('inspection_work.html',recorded=recorded,ticket=ticket,unit=unit,target=unit or ticket,quantity=quantity(db(),g.tenant['id'],unit['id']) if unit else ticket['quantity'],assessment=state,checks=checks(db(),g.tenant['id'],tid),failure_reasons=FAILURE_REASONS,measurement_units=MEASUREMENT_UNITS)
