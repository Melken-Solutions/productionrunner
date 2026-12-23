"""Shared request checks and a fingerprint of the exact release review."""
import hashlib
import json
from flask import abort, url_for
from werkzeug.exceptions import HTTPException
from . import request_job_plan, materials, vendors, delivery_schedule, custom_fields, erp
from .intake import document_state
from .request_outside import get_plan
from .workflow_defaults import settings as workflow_settings


def assess(conn, tenant, row, *, stage='release', require_plan=True):
    rid=row['id'];issues=[]
    plan=request_job_plan.get(conn,tenant,rid)
    docs=document_state(conn,tenant,row)
    def add(label,message,documents=False):
        endpoint='intake_detail' if documents else 'intake_edit'
        link=url_for(endpoint,rid=rid)+('#documents' if documents else '')
        issues.append(dict(label=label,message=message,url=link))
    def check(label,fn):
        try:fn()
        except HTTPException as error:add(label,error.description)
    if require_plan and not plan:add('Job Plan','Create a complete Job Plan before using guided release.')
    check('Job Plan',lambda:request_job_plan.validate(conn,tenant,rid))
    from . import part_variants
    check('Finish / variant',lambda:part_variants.validate(conn,tenant,rid))
    check('Material',lambda:materials.validate_request(conn,tenant,rid))
    check('Outside vendor',lambda:vendors.validate_request(conn,tenant,rid))
    check('Delivery schedule',lambda:delivery_schedule.validate_request(conn,tenant,row))
    check('Shop details',lambda:custom_fields.validate(conn,tenant,rid))
    check('ERP references',lambda:erp.validate(conn,tenant,row,stage))
    for problem in docs['missing']:add('Documents',problem,True)
    if not row['requester'] or not row['destination']:add('Order details','Enter the customer and destination.')
    outside=get_plan(conn,tenant,rid)
    if outside and not outside['due_date']:add('Outside return','Enter the new vendor return date.')
    if docs['part'] and stage=='release':
        from .catalog import active
        check('Catalog revision',lambda:active(conn,tenant,docs['part']['id']))
    return dict(issues=issues,plan=plan,docs=docs,outside=outside)


def require_ready(result):
    if result['issues']:
        abort(409,'; '.join(item['label']+': '+item['message'] for item in result['issues']))


def fingerprint(conn,tenant,row,result):
    """Cover referenced settings/documents as well as the request version."""
    from .production_calendar import request_start
    from . import part_variants, finish_profiles
    plan=result['plan'];ids=set()
    if plan:
        ids={step.get('station_id') for step in plan['steps']+[plan[k] for k in ('inspection','packing','shipping')]}
    stations=[dict(r) for r in conn.execute('SELECT * FROM stations WHERE tenant_id=? ORDER BY id',(tenant,)) if r['id'] in ids]
    outside=result['outside']
    vendor=[v for v in vendors.catalog(conn,tenant,False) if outside and v['name']==outside['vendor']]
    data=dict(finish_profiles=finish_profiles.catalog(conn,tenant),variant=part_variants.saved(conn,tenant,row['id']),variant_catalog=part_variants.catalog(conn,tenant),request=dict(row),plan=plan,documents={k:dict(v) if v is not None else None for k,v in result['docs'].items() if k in {'part','dxf'}},
              material=materials.request_material(conn,tenant,row['id']),outside=outside,vendor=vendor,stations=stations,
              workflow=workflow_settings(conn,tenant),erp_config=erp.settings(conn,tenant),erp=erp.saved(conn,tenant,row['id']),
              custom_revision=custom_fields.revision(conn,tenant),custom_values=custom_fields.saved(conn,tenant,row['id']),
              schedule=delivery_schedule.request_schedule(conn,tenant,row['id']),start=request_start(conn,tenant,row['id']))
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def ticket_checks(conn,tenant,ticket):
    from .parts import ticket_drawing
    from .materials import ticket_material,require_service
    from .vendors import validate_ticket
    from .job_plan import current
    tid=ticket['id'];plan=current(conn,tenant,tid);part=ticket_drawing(conn,tenant,tid);checks=[]
    def add(label,ok,detail,endpoint='job_plan_detail',warning=False):
        checks.append(dict(label=label,ok=bool(ok),detail=detail,url=url_for(endpoint,ticket_id=tid),warning=warning))
    add('Controlled Job Plan',plan,'Save the route, acceptance criteria and final-stage requirements.')
    route=conn.execute('SELECT id FROM operations WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchall()
    add('Route acceptance criteria',plan and route and all(plan['data'].get('operations',{}).get(str(op['id']),{}).get('criteria') for op in route),'Save acceptance criteria for every operation in the current route.')
    external=conn.execute('SELECT operation_id FROM outside_steps WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchall()
    add('Outside inspection requirements',not plan or not any(plan['data'].get('operations',{}).get(str(op['operation_id']),{}).get('first_piece') for op in external),'Outside work uses vendor return inspection, not internal first-piece approval.')
    add('Approved drawing',part,'Attach the correct part drawing and revision.','ticket_detail')
    dxf=part and conn.execute('SELECT 1 FROM part_dxf WHERE tenant_id=? AND part_revision_id=?',(tenant,part['id'])).fetchone()
    required=bool(plan and plan['data'].get('dxf_required'))
    add('DXF',not required or dxf,'Required DXF must be attached.' if required else 'Not required by the saved plan.','ticket_detail')
    material=ticket_material(conn,tenant,tid)
    add('Material',material,'Review the selected material.' if material else 'No material selected; verify whether this job needs one.','ticket_detail',True)
    from .local_stock import stages
    for stage in stages(conn,tenant,tid=tid):
        cfg=plan['data'].get(stage,{}) if plan else {}
        station=conn.execute('SELECT name FROM stations WHERE tenant_id=? AND id=? AND active=1',(tenant,cfg.get('station_id'))).fetchone()
        add(stage.capitalize()+' station and checks',station and station['name']==cfg.get('station_name') and cfg.get('criteria'),'Choose an active station and save its acceptance criteria.')
    ops=conn.execute('SELECT o.id,o.name,a.station_id,s.active FROM operations o LEFT JOIN operation_assignments a ON a.tenant_id=o.tenant_id AND a.operation_id=o.id LEFT JOIN stations s ON s.tenant_id=a.tenant_id AND s.id=a.station_id WHERE o.tenant_id=? AND o.ticket_id=? AND NOT EXISTS(SELECT 1 FROM outside_steps x WHERE x.tenant_id=o.tenant_id AND x.operation_id=o.id)',(tenant,tid)).fetchall()
    for op in ops:
        add('Station: '+op['name'],op['station_id'] and op['active'],'Assign an active station.' if op['station_id'] else 'Assign a station, or explicitly authorize unassigned pickup when releasing.','route_assignments',not op['station_id'])
    for label,fn,endpoint in [('Material outside-process rule',require_service,'outside_detail'),('Approved outside vendors',validate_ticket,'outside_detail')]:
        try:fn(conn,tenant,tid);add(label,True,'Requirements satisfied or not applicable.',endpoint)
        except HTTPException as e:add(label,False,e.description,endpoint)
    req=conn.execute('SELECT required_date FROM intake_requests WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchone()
    add('Delivery date',req and req['required_date'],'Review the delivery target and staged shipment dates.','delivery_detail',True)
    from .erp import require_release
    try:require_release(conn,tenant,ticket);add('ERP references and clearance',True,'Verified or not required by organization policy.','erp_review')
    except HTTPException as e:add('ERP references and clearance',False,e.description,'erp_review')
    return checks

