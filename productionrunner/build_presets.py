"""Organization route starters, copied into reviewed part build plans."""
import json
import secrets
from flask import abort,g,request,render_template,redirect,url_for
from .operation_templates import current as operations

STARTERS = (
    ('flat','Flat plate',('laser','deburr')),
    ('flat-machined','Flat plate — countersunk and tapped',('laser','countersink','tap','deburr')),
    ('strike','Strike — countersunk',('laser','deburr','countersink')),
    ('strike-formed','Strike — formed',('laser','deburr','countersink','bend')),
)
STAGES=('inspection','packing','shipping')


def catalog(conn,tenant):
    result={key:dict(id=key,name=name,steps=[dict(key=k,station_id=0) for k in keys],
                    stages={k:dict(key=k,station_id=0) for k in STAGES},active=True,version=0)
            for key,name,keys in STARTERS}
    for row in conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='build_preset_saved' ORDER BY id",(tenant,)):
        value=json.loads(row['detail']);result[value['id']]=dict(value,version=row['id'])
    return result


def resolved(conn,tenant):
    library={v['key']:v for v in operations(conn,tenant)}
    stations={r['id'] for r in conn.execute('SELECT id FROM stations WHERE tenant_id=? AND active=1',(tenant,))}
    results=[]
    for preset in catalog(conn,tenant).values():
        if not preset['active']:continue
        missing=[];dxf=False
        def step(ref,kind):
            nonlocal dxf
            op=library.get(ref['key'])
            if not op or op['kind']!=kind:
                missing.append(ref['key']);return {}
            sid=ref['station_id'] or op['station_id']
            candidates=[s for s in op.get('station_ids',[]) if s in stations]
            if not sid and len(candidates)==1:sid=candidates[0]
            if sid not in stations or (kind=='production' and op.get('station_ids') and sid not in op['station_ids']):sid=0
            if kind=='production':dxf=dxf or op['dxf_required']
            return dict(name=op['name'],instructions=op['instructions'],criteria=op['criteria'],
                        station_id=sid,outside=False,first_piece=op['first_piece'],
                        operation_template=op['key'],operation_template_version=op['version'])
        plan=dict(steps=[step(ref,'production') for ref in preset['steps']])
        plan.update({kind:step(preset['stages'][kind],kind) for kind in STAGES})
        plan['dxf_required']=dxf
        results.append(dict(preset,plan=plan,unavailable=bool(missing)))
    return results


def register(app,db,roles_required,now):
    @app.context_processor
    def context():
        return dict(build_presets=lambda:resolved(db(),g.tenant['id']))

    @app.route('/admin/build-presets',methods=['GET','POST'])
    @roles_required('admin')
    def build_presets_admin():
        tenant=g.tenant['id']
        if request.method=='POST':
            from .intake import actor
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),tenant,g.user['id'],('admin',))
                items=catalog(db(),tenant);ident=request.form.get('preset_id','')
                old=items.get(ident)
                if ident and not old:abort(404)
                if request.form.get('version')!=str(old['version'] if old else 0):abort(409,'Preset changed. Reload before saving.')
                if request.form.get('action')=='retire':
                    if not old:abort(404)
                    value={k:v for k,v in old.items() if k!='version'};value['active']=False
                else:
                    name=request.form.get('name','').strip()
                    if not 1<=len(name)<=120:abort(400,'Enter a preset name of up to 120 characters.')
                    if any(p['id']!=ident and p['name'].casefold()==name.casefold() for p in items.values()):abort(409,'A preset with that name already exists.')
                    library={v['key']:v for v in operations(db(),tenant)}
                    def parse(key,sid,kind):
                        op=library.get(key)
                        if not op or op['kind']!=kind:abort(400,'Choose an active operation of the correct type from this organization.')
                        try:sid=int(sid or 0)
                        except ValueError:abort(400,'Choose a valid station.')
                        if sid and not db().execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1',(tenant,sid)).fetchone():abort(400,'Choose an active station in this organization.')
                        if kind=='production' and sid and op.get('station_ids') and sid not in op['station_ids']:
                            abort(400,f"{op['name']}: choose a supported station or Automatic / planner chooses. Station choices can be updated in the operation library.")
                        return dict(key=key,station_id=sid)
                    keys=request.form.getlist('operation_key');sids=request.form.getlist('station_id')
                    if not 1<=len(keys)<=20 or len(keys)!=len(sids):abort(400,'Choose 1–20 ordered production operations.')
                    value=dict(id=ident or 'PRE-'+secrets.token_hex(8),name=name,active=True,
                               steps=[parse(k,s,'production') for k,s in zip(keys,sids)],
                               stages={k:parse(request.form.get(k+'_key'),request.form.get(k+'_station'),k) for k in STAGES})
                db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',
                             (tenant,g.user['id'],'build_preset_saved','user:'+str(g.user['id']),json.dumps(value),now()))
            return redirect(url_for('build_presets_admin'))
        items=catalog(db(),tenant);editing=items.get(request.args.get('edit'))
        if request.args.get('edit') and not editing:abort(404)
        return render_template('build_presets.html',presets=items.values(),editing=editing,library=operations(db(),tenant),
                               stations=db().execute('SELECT id,name FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(tenant,)).fetchall(),stages=STAGES)
