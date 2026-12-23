"""Organization-owned category trees and PN-level assignments, audited separately from drawings."""
import json,secrets
from flask import abort,g,request,render_template,redirect,url_for


def state(conn,tenant):
    categories={};assignments={};version=0
    for row in conn.execute("SELECT id,action,detail FROM auth_events WHERE tenant_id=? AND action IN ('part_category_saved','part_categories_assigned') ORDER BY id",(tenant,)):
        data=json.loads(row['detail']);version=row['id']
        if row['action']=='part_category_saved':categories[data['id']]=data
        else:
            for pn in data['parts']:assignments[pn]=data['category']
    return dict(categories=categories,assignments=assignments,version=version)


def options(data):
    active={k:v for k,v in data['categories'].items() if v['active']}
    def path(k):
        parts=[]
        while k:
            item=active[k];parts.append(item['name']);k=item['parent']
        return ' / '.join(reversed(parts))
    return sorted([dict(v,path=path(k),depth=path(k).count(' / ')) for k,v in active.items()],key=lambda v:v['path'].casefold())


def assign(conn,tenant,user,pns,category,stamp,data=None):
    data=data or state(conn,tenant)
    if category and not any(c['id']==category for c in options(data)):abort(400,'Choose an active category in this organization.')
    value=dict(parts=sorted(set(pns)),category=category,before={pn:data['assignments'].get(pn,'') for pn in pns})
    conn.execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(tenant,user,'part_categories_assigned','user:'+str(user),json.dumps(value),stamp))


def register(app,db,roles_required,now):
    from .intake import actor
    @app.context_processor
    def context():
        def data():
            if not hasattr(g,'part_categories'):g.part_categories=state(db(),g.tenant['id'])
            return g.part_categories
        def category_path(pn):
            if not hasattr(g,'part_category_paths'):g.part_category_paths={c['id']:c['path'] for c in options(data())}
            return g.part_category_paths.get(data()['assignments'].get(pn),'Uncategorized')
        return dict(part_category_options=lambda:options(data()),part_category_version=lambda:data()['version'],part_category_for=category_path)

    @app.route('/admin/part-categories',methods=['GET','POST'])
    @roles_required('admin')
    def part_categories_admin():
        if request.method=='POST':
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('admin',))
                data=state(db(),g.tenant['id'])
                if request.form.get('version')!=str(data['version']):abort(409,'Categories changed. Reload before saving.')
                ident=request.form.get('category_id') or 'CAT-'+secrets.token_hex(8)
                old=data['categories'].get(ident)
                if request.form.get('category_id') and (not old or not old['active']):abort(404)
                if request.form.get('action')=='remove':
                    if not old:abort(404)
                    if any(v['active'] and v['parent']==ident for v in data['categories'].values()) or ident in data['assignments'].values():abort(409,'Move the parts and subcategories before removing this category.')
                    value=dict(old,active=False)
                else:
                    name=request.form.get('name','').strip();parent=request.form.get('parent','')
                    if not name or len(name)>80 or '/' in name:abort(400,'Use a category name of 1–80 characters without /.')
                    active={v['id']:v for v in options(data)}
                    if parent and parent not in active:abort(400,'Choose an active parent category.')
                    cursor=parent
                    while cursor:
                        if cursor==ident:abort(400,'A category cannot be inside itself or its descendants.')
                        cursor=active[cursor]['parent']
                    if any(v['id']!=ident and v['parent']==parent and v['name'].casefold()==name.casefold() for v in active.values()):abort(409,'That category name already exists here.')
                    value=dict(id=ident,name=name,parent=parent,active=True)
                db().execute('INSERT INTO auth_events(tenant_id,user_id,action,actor,detail,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],g.user['id'],'part_category_saved','user:'+str(g.user['id']),json.dumps(value),now()))
            return redirect(url_for('part_categories_admin'))
        data=state(db(),g.tenant['id']);editing=data['categories'].get(request.args.get('edit'))
        if request.args.get('edit') and (not editing or not editing['active']):abort(404)
        return render_template('part_categories.html',categories=options(data),version=data['version'],editing=editing)

    @app.post('/parts/categories/assign')
    @roles_required('planner','admin')
    def assign_part_categories():
        with db():
            db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('planner','admin'))
            data=state(db(),g.tenant['id'])
            if request.form.get('version')!=str(data['version']):abort(409,'Categories or assignments changed. Reload before moving parts.')
            ids=request.form.getlist('part_id')
            if not ids or len(ids)>500 or len(set(ids))!=len(ids):abort(400,'Select up to 500 distinct part revisions.')
            catalog={p['id']:p['pn'] for p in db().execute('SELECT id,pn FROM part_revisions WHERE tenant_id=?',(g.tenant['id'],))}
            if any(i not in catalog for i in ids):abort(400,'Select parts from this organization.')
            assign(db(),g.tenant['id'],g.user['id'],[catalog[i] for i in ids],request.form.get('category',''),now(),data)
        return redirect(url_for('parts_library',category=request.form.get('category','') or 'uncategorized'))
