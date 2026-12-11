"""Validate manufacturing defaults directly against the catalog, without an order."""
from flask import abort
from . import request_job_plan
from .materials import select_material
from .vendors import validate as validate_vendor


def content_from_form(conn,tenant,part,form):
    plan=request_job_plan.parse(form)
    if not plan or not plan['steps']:abort(400,'Add the manufacturing route.')
    plan.pop('template_id',None)
    material=select_material(conn,tenant,form)
    outside=None
    if form.get('outside_required')=='yes':
        outside={k:form.get('outside_'+k,'').strip() for k in ('vendor','service','instructions','inspection_requirements')}
        if any(not v or len(v)>(200 if k in ('vendor','service') else 4000) for k,v in outside.items()):abort(400,'Complete vendor, service, outside instructions and inbound inspection requirements.')
        validate_vendor(conn,tenant,outside['vendor'],outside['service'])
    external=[s for s in plan['steps'] if s['outside']]
    if len(external)!=(1 if outside else 0) or external and not plan['steps'][-1]['outside']:abort(409,'Use exactly one final outside operation when the vendor plan is selected.')
    for step in plan['steps']+[plan[k] for k in request_job_plan.STAGES]:
        if not step['criteria']:abort(409,'Enter checks for every operation and final stage.')
        if step.get('outside'):
            if step['station_id'] or step['first_piece']:abort(409,'Outside work uses the vendor, not an internal station or first-piece check.')
        elif not conn.execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1',(tenant,step['station_id'])).fetchone():abort(409,'Choose an active station from this organization for every internal step and final stage.')
        key=step.get('operation_template')
        if key:
            from .operation_templates import STARTERS
            version=step['operation_template_version']
            valid=any(t[0]==key for t in STARTERS) if version==0 else conn.execute('SELECT 1 FROM operation_templates WHERE tenant_id=? AND template_key=? AND version=?',(tenant,key,version)).fetchone()
            if not valid:abort(400,'Choose an operation template from this organization.')
    if any(not s['name'] or not s['instructions'] for s in plan['steps']):abort(409,'Name each operation and provide its instructions.')
    if material and material['spec']['required_service']:
        if not outside or outside['service'].casefold()!=material['spec']['required_service'].casefold():abort(409,'Include the material-required outside service.')
    if plan['dxf_required'] and not conn.execute('SELECT 1 FROM part_dxf WHERE tenant_id=? AND part_revision_id=?',(tenant,part['id'])).fetchone():abort(409,'Attach the DXF to this part revision before approving its build template.')
    return dict(plan=plan,material={k:material[k] for k in ('material_id','material_version','spec','notes')} if material else None,outside=outside)
