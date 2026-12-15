"""Reusable organization finishing definitions; part assignments are reviewed snapshots."""
import json
import secrets
from flask import abort,g,request,render_template,redirect,url_for


def catalog(conn,tenant):
    rows={}
    for row in conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='finish_profile_saved' ORDER BY id",(tenant,)):
        value=json.loads(row['detail']);rows[value['id']]=dict(value,version=row['id'])
    return rows


def default_finish(conn,tenant):
    row=conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='stock_default_finish_saved' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    return dict(profile_id=json.loads(row['detail'])['profile_id'],version=row['id']) if row else dict(profile_id='',version=0)


def display_default(conn,tenant):
    profile=catalog(conn,tenant).get(default_finish(conn,tenant)['profile_id'])
    return profile if profile and profile['active'] else None


def needs_attention(value,default):
    # Compare the saved finish text, not a mutable catalog label.
    return bool(value and (not default or value['label'].strip().casefold()!=default['label'].strip().casefold()))


def review_needed(variant,profiles):
    ident=variant.get('profile_id')
    if not ident:return False
    profile=profiles.get(ident)
    return not profile or not profile['active'] or profile['version']!=variant.get('profile_version')


def require_current(conn,tenant,variant):
    if review_needed(variant,catalog(conn,tenant)):
        abort(409,'This finish profile changed or was deactivated. Ask Admin to review and reapply it to this part before planning new work.')


def selected(conn,tenant,ident,version):
    profile=catalog(conn,tenant).get(ident)
    if not profile or not profile['active']:abort(400,'Choose an active finish profile from this organization.')
    if str(profile['version'])!=str(version):abort(409,'Finish profile changed. Reload and review before applying it.')
    from .vendors import validate
    if profile['outside']:validate(conn,tenant,profile['outside']['vendor'],profile['outside']['service'])
    return profile


def write(conn,tenant,user,action,value,stamp):
    return conn.execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,user,action,'user:'+str(user),json.dumps(value),stamp)).lastrowid


def parse_outside(conn,tenant,form):
    from .vendors import catalog as vendors
    selection=form.get('outside_choice','')
    if not selection:return None
    for vendor in vendors(conn,tenant):
        for index,service in enumerate(vendor['services']):
            if selection==f"{vendor['id']}:{index}":
                instructions=form.get('instructions','').strip();checks=form.get('inspection_requirements','').strip()
                if not 1<=len(instructions)<=350 or not 1<=len(checks)<=2000:abort(400,'Enter outside work instructions and inspection checks within the field limits.')
                return dict(vendor=vendor['name'],service=service,instructions=instructions,inspection_requirements=checks)
    abort(400,'Choose an active approved vendor and service.')


def register(app,db,roles_required,now):
    from .intake import actor
    from . import part_variants
    from .materials import catalog as materials
    from .vendors import catalog as vendors

    @app.post('/admin/finish-profiles/default')
    @roles_required('admin')
    def default_stock_finish():
        tenant=g.tenant['id']
        with db():
            db().execute('BEGIN IMMEDIATE');actor(db(),tenant,g.user['id'],('admin',))
            current=default_finish(db(),tenant)
            if request.form.get('version')!=str(current['version']):abort(409,'Default finish changed. Reload before saving.')
            ident=request.form.get('profile_id','')
            profile=catalog(db(),tenant).get(ident)
            if ident and (not profile or not profile['active']):abort(400,'Choose an active shared finish for this organization.')
            write(db(),tenant,g.user['id'],'stock_default_finish_saved',dict(profile_id=ident,previous_profile_id=current['profile_id']),now())
        return redirect(url_for('finish_profiles_admin'))

    @app.route('/admin/finish-profiles',methods=['GET','POST'])
    @roles_required('admin')
    def finish_profiles_admin():
        tenant=g.tenant['id']
        if request.method=='POST':
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),tenant,g.user['id'],('admin',))
                profiles=catalog(db(),tenant);ident=request.form.get('profile_id')
                old=profiles.get(ident) if ident else None
                if ident and not old:abort(404)
                if request.form.get('version')!=str(old['version'] if old else 0):abort(409,'Profile changed. Reload before saving.')
                if request.form.get('action')=='deactivate':
                    if not old:abort(404)
                    value={k:v for k,v in old.items() if k!='version'};value.update(active=False,reason='Admin retired this finish profile')
                else:
                    label=request.form.get('label','').strip();reason=request.form.get('reason','').strip()
                    if not 1<=len(label)<=100 or not 1<=len(reason)<=500:abort(400,'Enter a profile name and change reason within the field limits.')
                    if any(p['id']!=ident and p['label'].casefold()==label.casefold() for p in profiles.values()):abort(409,'A finish profile with that name already exists.')
                    value=dict(id=ident or 'FIN-'+secrets.token_hex(8),label=label,outside=parse_outside(db(),tenant,request.form),active=request.form.get('active')=='1',reason=reason)
                write(db(),tenant,g.user['id'],'finish_profile_saved',value,now())
            return redirect(url_for('finish_profiles_admin'))
        profiles=catalog(db(),tenant);variants=part_variants.catalog(db(),tenant)
        counts={p['id']:dict(total=sum(v.get('profile_id')==p['id'] for v in variants.values()),review=sum(v.get('profile_id')==p['id'] and v['active'] and review_needed(v,profiles) for v in variants.values())) for p in profiles.values()}
        editing=profiles.get(request.args.get('edit'))
        if request.args.get('edit') and not editing:abort(404)
        if not editing and request.args.get('source_variant'):
            source=variants.get(request.args['source_variant'])
            if not source:abort(404)
            editing=dict(id='',version=0,label=source['label'],outside=source['outside'],active=True)
        return render_template('finish_profiles.html',default_finish=default_finish(db(),tenant),profiles=list(profiles.values()),editing=editing,counts=counts,vendors=vendors(db(),tenant))

    @app.route('/admin/finish-profiles/<profile_id>/apply',methods=['GET','POST'])
    @roles_required('admin')
    def apply_finish_profile(profile_id):
        tenant=g.tenant['id']
        if request.method=='POST':
            ids=request.form.getlist('part_id')
            if not 1<=len(ids)<=100 or len(set(ids))!=len(ids):abort(400,'Choose 1–100 distinct part revisions.')
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),tenant,g.user['id'],('admin',))
                profile=selected(db(),tenant,profile_id,request.form.get('profile_version'))
                variants=part_variants.catalog(db(),tenant);stock={str(m['id']):m for m in materials(db(),tenant)}
                from .parts import find_part
                from .catalog import active
                pending=[]
                for pid in ids:
                    find_part(db(),tenant,pid);active(db(),tenant,pid)
                    old=next((v for v in variants.values() if v['part_id']==pid and v.get('profile_id')==profile_id),None)
                    if request.form.get('version_'+pid)!=str(old['version'] if old else 0):abort(409,'A selected part assignment changed. Reload and review the selection.')
                    if any(v['part_id']==pid and v['label'].casefold()==profile['label'].casefold() and (not old or v['id']!=old['id']) for v in variants.values()):abort(409,'A selected part already has a variant with this name. Open that variant and link it to this profile instead of overwriting it.')
                    material=stock.get(request.form.get('material_'+pid));erp=request.form.get('erp_'+pid,'').strip()
                    if not material or len(erp)>100:abort(400,'Choose an active material and an ERP item number of up to 100 characters for each selected part.')
                    if material['required_service'] and (not profile['outside'] or material['required_service'].casefold()!=profile['outside']['service'].casefold()):abort(400,'A selected material requires a different outside service. Nothing was applied.')
                    pending.append(dict(id=old['id'] if old else 'VAR-'+secrets.token_hex(8),part_id=pid,label=profile['label'],erp_pn=erp,material_id=material['id'],material_version=material['version'],material_name=material['name'],outside=profile['outside'],active=True,profile_id=profile_id,profile_version=profile['version'],reason='Admin reviewed and applied reusable finish profile'))
                for value in pending:write(db(),tenant,g.user['id'],'part_variant_saved',value,now())
            return redirect(url_for('apply_finish_profile',profile_id=profile_id,applied=len(ids)))
        profile=catalog(db(),tenant).get(profile_id)
        if not profile:abort(404)
        variants=part_variants.catalog(db(),tenant)
        parts=db().execute('SELECT p.id,p.pn,p.revision FROM part_revisions p WHERE p.tenant_id=? AND NOT EXISTS(SELECT 1 FROM part_catalog_controls c WHERE c.tenant_id=p.tenant_id AND c.part_id=p.id AND c.archived=1) ORDER BY p.pn,p.revision',(tenant,)).fetchall()
        assignments={v['part_id']:v for v in variants.values() if v.get('profile_id')==profile_id}
        return render_template('finish_profile_apply.html',profile=profile,parts=parts,assignments=assignments,materials=materials(db(),tenant))
