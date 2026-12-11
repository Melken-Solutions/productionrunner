"""Reviewed, optional starter configuration for different manufacturing shops."""
import json
from flask import abort,g,request,render_template,redirect,url_for
from .intake import actor
from .pin_auth import audit
from .materials import FIELDS

VERSION='sheet-metal-v2'
STATIONS=('Laser 1','Laser 2','Drill press','Timesaver','Bending','Inspection','Packing')
MATERIALS=[dict(name=f'{gauge} {metal} {finish}',metal=metal,gauge=gauge,finish=finish,alloy='',thickness_mm='',stock_size='',handling='',required_service='') for metal,finish in [('Stainless steel','Satin'),('Stainless steel','Mirror'),('Brass','Satin')] for gauge in ['14 ga','20 ga']]

PROFILES={'general':dict(name='General manufacturing',version='general-v1',stations=('Production','Assembly','Inspection','Packing'),materials=[]),'sheet-metal':dict(name='Sheet-metal fabrication',version=VERSION,stations=STATIONS,materials=MATERIALS)}

def register(app,db,roles_required):
    @app.route('/admin/shop-setup',methods=['GET','POST'])
    @roles_required('admin')
    def shop_setup():
        profile=request.values.get('profile','general')
        if profile not in PROFILES:abort(400,'Choose a supported setup profile.')
        selected=PROFILES[profile]
        if request.method=='POST':
            groups=set(request.form.getlist('groups'));reason=request.form.get('reason','').strip()
            if request.form.get('starter_version')!=selected['version']:abort(409,'Starter setup changed. Review the current preview.')
            if not groups or not groups<={'stations','materials'} or request.form.get('confirm')!='yes' or not 1<=len(reason)<=500:abort(400,'Select setup sections, review the preview and record a reason.')
            created=[];skipped=[]
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('admin',))
                def insert(table,columns,values,label):
                    cursor=db().execute('INSERT OR IGNORE INTO '+table+'('+','.join(columns)+') VALUES('+','.join('?' for _ in values)+')',values)
                    (created if cursor.rowcount else skipped).append(label)
                if 'stations' in groups:
                    for name in selected['stations']:insert('stations',['tenant_id','name'],[g.tenant['id'],name],'Station: '+name)
                if 'materials' in groups:
                    from .material_choices import LABELS,SCOPED
                    for m in selected['materials']:
                        for field in LABELS:
                            if m[field]:insert('material_choices',['tenant_id','field','value','metal'],[g.tenant['id'],field,m[field],m['metal'] if field in SCOPED else ''],'Choice: '+field+' / '+m[field])
                        # Never create a new material using a previously retired option.
                        blocked=False
                        for field in LABELS:
                            if m[field]:
                                row=db().execute('SELECT active FROM material_choices WHERE tenant_id=? AND field=? AND value=? AND metal=?',(g.tenant['id'],field,m[field],m['metal'] if field in SCOPED else '')).fetchone()
                                blocked=blocked or not row['active']
                        if blocked:skipped.append('Material (retired choice): '+m['name']);continue
                        insert('materials',['tenant_id']+list(FIELDS),[g.tenant['id']]+[m[k] for k in FIELDS],'Material: '+m['name'])
                audit(db(),g.tenant['id'],g.user['id'],'shop_starter_applied',f"user:{g.user['id']}",app.config['AUTH_CLOCK'](),json.dumps(dict(profile=profile,starter_version=selected['version'],groups=sorted(groups),created=created,skipped=skipped,reason=reason)))
            return redirect(url_for('shop_setup',profile=profile,saved='1'))
        stations={r['name']:dict(r) for r in db().execute('SELECT * FROM stations WHERE tenant_id=?',(g.tenant['id'],))}
        materials={r['name']:dict(r) for r in db().execute('SELECT * FROM materials WHERE tenant_id=?',(g.tenant['id'],))}
        return render_template('shop_setup.html',profile=profile,profiles=PROFILES,starter_version=selected['version'],starter_stations=selected['stations'],starter_materials=selected['materials'],existing_stations=stations,existing_materials=materials,saved=request.args.get('saved')=='1')
