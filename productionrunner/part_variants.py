"""Organization-owned finish variants and immutable per-order selections.

Configuration and snapshots use the existing append-only audit ledgers, so no
schema migration or rewriting of historical jobs is required.
"""
import json
import secrets
from flask import abort,g,request,render_template,redirect,url_for


def catalog(conn,tenant):
    result={}
    for row in conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='part_variant_saved' ORDER BY id",(tenant,)):
        data=json.loads(row['detail']);result[data['id']]=dict(data,version=row['id'])
    return result


def saved(conn,tenant,rid):
    row=conn.execute("SELECT detail FROM intake_events WHERE tenant_id=? AND request_id=? AND action='part_variant_selected' ORDER BY id DESC LIMIT 1",(tenant,rid)).fetchone()
    return json.loads(row['detail']) if row else None


def jobs(conn,tenant):
    return {r['ticket_id']:json.loads(r['detail']) for r in conn.execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND action='part_variant_applied' ORDER BY id",(tenant,))}


def material_valid(conn,tenant,v):
    row=conn.execute('SELECT * FROM materials WHERE tenant_id=? AND id=? AND active=1',(tenant,v['material_id'])).fetchone()
    if not row or row['version']!=v['material_version']:abort(409,'Variant material changed or is inactive. Ask Admin to review the variant.')
    return row


def collect(conn,tenant,data,form,previous=None):
    from .parts import matching_part
    part=matching_part(conn,tenant,data['pn'],data['revision'])
    ident=form.get('variant_id',previous['id'] if previous else '')
    if not ident:return None
    if ident.startswith('FIN-'):
        if not part:abort(400,'Choose a catalog part and drawing revision before selecting a finish.')
        from .production_finishes import collect as shared_collect
        return shared_collect(conn,tenant,part,form,previous)
    v=catalog(conn,tenant).get(ident)
    if not v or not v['active'] or not part or v['part_id']!=part['id']:abort(400,'Choose an active variant for this part and drawing revision.')
    version=form.get('variant_version',str(previous['version']) if previous else '')
    if version!=str(v['version']):abort(409,'Variant changed. Reload and select it again before saving.')
    from .finish_profiles import require_current
    require_current(conn,tenant,v)
    material_valid(conn,tenant,v)
    from .vendors import validate
    if v['outside']:validate(conn,tenant,v['outside']['vendor'],v['outside']['service'])
    return v


def save(conn,tenant,user,rid,value,stamp):
    from .intake import log
    log(conn,tenant,user,rid,'part_variant_selected',value,stamp)


def validate(conn,tenant,rid):
    from .parts import matching_part
    from .materials import request_material
    from .request_outside import get_plan
    row=conn.execute('SELECT * FROM intake_requests WHERE tenant_id=? AND id=?',(tenant,rid)).fetchone()
    v=saved(conn,tenant,rid)
    part=matching_part(conn,tenant,row['pn'],row['revision'])
    choices=[x for x in catalog(conn,tenant).values() if part and x['part_id']==part['id']]
    if not v:
        if choices:abort(409,'Choose a finish / variant for this part before approval.')
        return
    live=catalog(conn,tenant).get(v['id'])
    if not part or v['part_id']!=part['id']:abort(409,'The selected finish no longer matches this part.')
    if v.get('selection_kind')=='production_finish_profile':
        from .production_finishes import validate as shared_validate
        shared_validate(conn,tenant,part,v)
    elif not live or not live['active'] or live['version']!=v['version']:abort(409,'The selected variant changed or no longer matches. Edit this request and select it again.')
    from .finish_profiles import require_current
    require_current(conn,tenant,v)
    material_valid(conn,tenant,v)
    m=request_material(conn,tenant,rid)
    if not m or m['material_id']!=v['material_id'] or m['material_version']!=v['material_version']:abort(409,'Use the material configured for the selected variant.')
    if v['outside']:
        outside=get_plan(conn,tenant,rid)
        if not outside or any(outside[k]!=v['outside'][k] for k in ('vendor','service','instructions','inspection_requirements')):abort(409,'Apply the selected variant’s outside process and inspection requirements.')


def snapshot(conn,tenant,user,req,tid,stamp):
    validate(conn,tenant,req['id'])
    value=saved(conn,tenant,req['id'])
    if value:conn.execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'part_variant_applied',?,?)",(tenant,tid,user,json.dumps(value),stamp))


def require_service(conn,tenant,tid):
    row=conn.execute("SELECT detail FROM events WHERE tenant_id=? AND ticket_id=? AND action='part_variant_applied' ORDER BY id DESC LIMIT 1",(tenant,tid)).fetchone()
    if not row:return
    v=json.loads(row['detail'])
    if not v['outside']:return
    # Finished shelf stock does not repeat manufacturing.
    if conn.execute("SELECT 1 FROM events WHERE tenant_id=? AND ticket_id=? AND action='stock_order_created'",(tenant,tid)).fetchone():return
    options=conn.execute('SELECT * FROM outside_steps WHERE tenant_id=? AND ticket_id=?',(tenant,tid)).fetchall()
    if not any(all(outside[k]==v['outside'][k] for k in ('vendor','service','instructions','inspection_requirements')) for outside in options):abort(409,'Keep this job’s approved variant finishing process in the production route.')


def register(app,db,roles_required,now):
    @app.context_processor
    def context():
        def job(ticket):
            if not hasattr(g,'job_variants'):g.job_variants=jobs(db(),g.tenant['id'])
            return g.job_variants.get(ticket['id'])
        def choices():
            if not hasattr(g,'part_variants'):g.part_variants=list(catalog(db(),g.tenant['id']).values())
            return g.part_variants
        def attention(value):
            from .finish_profiles import display_default,needs_attention
            if not hasattr(g,'finish_display_default'):g.finish_display_default=display_default(db(),g.tenant['id'])
            return needs_attention(value,g.finish_display_default)
        from .production_finishes import catalog as production_choices
        from .finish_profiles import default_finish
        return dict(finish_needs_attention=attention,production_finishes=lambda:production_choices(db(),g.tenant['id']),production_default_finish=lambda:default_finish(db(),g.tenant['id'])['profile_id'],part_variants=choices,request_variant=lambda rid:saved(db(),g.tenant['id'],rid),job_variant=job)

    @app.post('/parts/<part_id>/stock-finishes')
    @roles_required('admin')
    def stock_finish_policy(part_id):
        from .parts import find_part
        from .intake import actor
        from .stock_finishes import policy
        from .finish_profiles import write
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(),g.tenant['id'],g.user['id'],('admin',))
            find_part(db(),g.tenant['id'],part_id)
            current=policy(db(),g.tenant['id'],part_id)
            if request.form.get('version')!=str(current['version']):abort(409,'Stock finish policy changed. Reload before saving.')
            write(db(),g.tenant['id'],g.user['id'],'stock_finish_policy_saved',dict(part_id=part_id,restricted=request.form.get('restricted')=='yes'),now())
        return redirect(url_for('part_variants_admin',part_id=part_id))

    @app.route('/parts/<part_id>/variants',methods=['GET','POST'])
    @roles_required('admin')
    def part_variants_admin(part_id):
        from .parts import find_part
        from .materials import catalog as materials
        from .vendors import catalog as vendors
        from .intake import actor
        part=find_part(db(),g.tenant['id'],part_id)
        if request.method=='POST':
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('admin',))
                from .catalog import active
                active(db(),g.tenant['id'],part_id)
                all_rows=catalog(db(),g.tenant['id']);ident=request.form.get('variant_id')
                old=all_rows.get(ident) if ident else None
                if ident and (not old or old['part_id']!=part_id):abort(404)
                if request.form.get('version')!=str(old['version'] if old else 0):abort(409,'Variant changed. Reload before editing.')
                if request.form.get('action')=='deactivate':
                    if not old:abort(404)
                    value={k:v for k,v in old.items() if k!='version'}
                    value.update(active=False,reason='Admin retired this variant')
                    db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'part_variant_saved','user:'+str(g.user['id']),json.dumps(value),now()))
                    return redirect(url_for('part_variants_admin',part_id=part_id))
                from .finish_profiles import selected as select_profile
                profile_id=request.form.get('profile_id',old.get('profile_id','') if old else '')
                profile=select_profile(db(),g.tenant['id'],profile_id,request.form.get('profile_version',old.get('profile_version','') if old else '')) if profile_id else None
                if profile and any(x['part_id']==part_id and x.get('profile_id')==profile['id'] and x['id']!=ident for x in all_rows.values()):abort(409,'This part already has an assignment for this finish profile. Edit that variant instead.')
                label=profile['label'] if profile else request.form.get('label','').strip()
                erp=request.form.get('erp_pn','').strip();why=request.form.get('reason','').strip()
                if not 1<=len(label)<=100 or len(erp)>100 or not 1<=len(why)<=500:abort(400,'Provide a finish / variant name and change reason within the field limits.')
                if any(x['part_id']==part_id and x['label'].casefold()==label.casefold() and x['id']!=ident for x in all_rows.values()):abort(409,'A variant with that name already exists for this revision.')
                material=next((m for m in materials(db(),g.tenant['id']) if str(m['id'])==request.form.get('material_id')),None)
                if not material:abort(400,'Choose an active organization material.')
                from .finish_profiles import parse_outside
                outside=profile['outside'] if profile else parse_outside(db(),g.tenant['id'],request.form)
                if material['required_service'] and (not outside or outside['service'].casefold()!=material['required_service'].casefold()):abort(400,'This material requires its outside service. Select the vendor/service and checks.')
                value=dict(id=ident or 'VAR-'+secrets.token_hex(8),part_id=part_id,label=label,erp_pn=erp,material_id=material['id'],material_version=material['version'],material_name=material['name'],outside=outside,active=request.form.get('active')=='1',reason=why)
                if profile:value.update(profile_id=profile['id'],profile_version=profile['version'])
                db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'part_variant_saved','user:'+str(g.user['id']),json.dumps(value),now()))
            return redirect(url_for('part_variants_admin',part_id=part_id))
        from .finish_profiles import catalog as profile_catalog,review_needed
        profiles=profile_catalog(db(),g.tenant['id'])
        entries=[dict(v,needs_review=review_needed(v,profiles)) for v in catalog(db(),g.tenant['id']).values() if v['part_id']==part_id]
        editing=next((v for v in entries if v['id']==request.args.get('edit')),None)
        if request.args.get('edit') and not editing:abort(404)
        from .stock_finishes import policy
        return render_template('part_variants.html',stock_policy=policy(db(),g.tenant['id'],part_id),part=part,variants=entries,editing=editing,profiles=list(profiles.values()),materials=materials(db(),g.tenant['id']),vendors=vendors(db(),g.tenant['id']))
