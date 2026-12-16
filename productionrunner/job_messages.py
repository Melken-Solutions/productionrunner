"""In-app job conversations; communication never changes production state."""
import json
from flask import abort,g,request,render_template,redirect,url_for,session,jsonify
from .intake import actor

from .message_snippets import CATEGORIES, available, selected
REPLIES=['Checking now','Please pause work and wait for guidance','Please review the updated drawing','Please contact me','Issue resolved at the station']
ROLES=('operator','planner','admin','management')


def threads(conn,tenant,user,roles,station=None):
    sql="""SELECT t.*,j.pn,j.revision,s.name AS station_name,u.username AS creator,owner.username AS owner_name,
    (SELECT MAX(m.id) FROM job_messages m WHERE m.tenant_id=t.tenant_id AND m.thread_id=t.id) AS latest,
    COALESCE(r.last_message_id,0) AS seen
    FROM job_threads t LEFT JOIN tickets j ON j.tenant_id=t.tenant_id AND j.id=t.ticket_id
    JOIN users u ON u.id=t.created_by LEFT JOIN users owner ON owner.id=t.owner_id LEFT JOIN stations s ON s.tenant_id=t.tenant_id AND s.id=t.station_id
    LEFT JOIN job_message_reads r ON r.tenant_id=t.tenant_id AND r.thread_id=t.id AND r.user_id=?
    WHERE t.tenant_id=?"""
    args=[user,tenant]
    rows=conn.execute(sql+" ORDER BY CASE t.status WHEN 'new' THEN 0 WHEN 'acknowledged' THEN 1 ELSE 2 END,latest DESC",args).fetchall()
    if {'admin','planner','management'} & set(roles):return rows
    participant={r[0] for r in conn.execute('SELECT DISTINCT thread_id FROM job_messages WHERE tenant_id=? AND actor_id=?',(tenant,user))}
    jobs={r[0] for r in conn.execute('SELECT DISTINCT ticket_id FROM operation_assignments WHERE tenant_id=? AND station_id=?',(tenant,station))} if station else set()
    if station:
        for p in conn.execute('SELECT p.ticket_id,p.data FROM job_plans p WHERE tenant_id=? AND NOT EXISTS(SELECT 1 FROM job_plans newer WHERE newer.tenant_id=p.tenant_id AND newer.ticket_id=p.ticket_id AND newer.id>p.id)',(tenant,)):
            if any(json.loads(p['data']).get(stage,{}).get('station_id')==station for stage in ('inspection','packing','shipping')):jobs.add(p['ticket_id'])
    return [r for r in rows if r['created_by']==user or r['id'] in participant or (station and r['station_id']==station) or (r['station_id'] is None and r['ticket_id'] in jobs)]


def has_job_stations(conn,tenant,tid):
    from .job_plan import current
    plan=current(conn,tenant,tid)
    return bool(conn.execute('SELECT 1 FROM operation_assignments WHERE tenant_id=? AND ticket_id=? AND station_id IS NOT NULL',(tenant,tid)).fetchone() or (plan and any(plan['data'].get(stage,{}).get('station_id') for stage in ('inspection','packing','shipping'))))


def register(app,db,roles_required,now):
    def station():
        from .admin import primary_station
        primary=primary_station(db(),g.tenant['id'],g.user['id'])
        value=session.get('shop_station_'+str(g.tenant['id']),str(primary['id']) if primary else '')
        return int(value) if str(value).isdigit() else None

    def inbox():return threads(db(),g.tenant['id'],g.user['id'],g.roles,station())

    def unread_count():
        if not g.tenant or not set(g.roles)&set(ROLES):return 0
        return sum(1 for row in inbox() if row['latest'] and row['latest']>row['seen'])

    @app.context_processor
    def message_context():return dict(job_message_count=unread_count)

    def ticket(tid):
        row=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],tid)).fetchone()
        if not row:abort(404,'Job unavailable.')
        return row

    def seen(thread,last):
        db().execute('INSERT INTO job_message_reads(tenant_id,ticket_id,thread_id,user_id,last_message_id) VALUES(?,?,?,?,?) ON CONFLICT(tenant_id,thread_id,user_id) DO UPDATE SET last_message_id=CASE WHEN excluded.last_message_id>job_message_reads.last_message_id THEN excluded.last_message_id ELSE job_message_reads.last_message_id END',(g.tenant['id'],thread['ticket_id'],thread['id'],g.user['id'],last))

    @app.get('/messages')
    @roles_required(*ROLES)
    def job_inbox():
        selected=request.args.get('ticket','')
        job=ticket(selected) if selected else None
        items=inbox()
        if selected:items=[r for r in items if r['ticket_id']==selected]
        return render_template('job_inbox.html',threads=items,selected_job=job)

    @app.get('/messages/unread')
    @roles_required(*ROLES)
    def job_unread():
        unread=[row for row in inbox() if row['latest'] and row['latest']>row['seen']]
        return jsonify(count=len(unread),latest=max((row['latest'] for row in unread),default=0))

    @app.route('/messages/new',methods=['GET','POST'])
    @roles_required('planner','admin','management')
    def new_floor_message():
        stations=db().execute('SELECT id,name FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall()
        jobs=db().execute("SELECT id,pn FROM tickets t WHERE tenant_id=? AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY created_at DESC",(g.tenant['id'],)).fetchall()
        if request.method=='POST':
            sid=request.form.get('station','');tid=request.form.get('ticket_id','')
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],('planner','admin','management'))
                if sid and not db().execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1',(g.tenant['id'],sid)).fetchone():abort(400,'Choose an active station in your organization.')
                if tid:ticket(tid)
                if not sid and not tid:abort(400,'Choose a station or job to receive the message.')
                if tid and not sid and not has_job_stations(db(),g.tenant['id'],tid):abort(400,'This job has no assigned stations. Choose a receiving station.')
                category,body=selected(db(),g.tenant['id'],'reply')
                thread_id=db().execute('INSERT INTO job_threads(tenant_id,ticket_id,station_id,category,created_by,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],tid or None,int(sid) if sid else None,category,g.user['id'],now())).lastrowid
                mid=db().execute('INSERT INTO job_messages(tenant_id,ticket_id,thread_id,actor_id,body,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],tid or None,thread_id,g.user['id'],body,now())).lastrowid
                seen(dict(id=thread_id,ticket_id=tid or None),mid)
            return redirect(url_for('job_conversation',thread_id=thread_id))
        return render_template('new_floor_message.html',stations=stations,jobs=jobs,snippets=available(db(),g.tenant['id'],'reply'))

    @app.route('/tickets/<ticket_id>/messages/new',methods=['GET','POST'])
    @roles_required(*ROLES)
    def new_job_message(ticket_id):
        job=ticket(ticket_id)
        usage='reply' if {'admin','planner'} & set(g.roles) else 'request'
        stations=db().execute('SELECT id,name FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall()
        unit=request.values.get('unit','');picked=request.values.get('station',str(station() or ''))
        if unit and not db().execute('SELECT 1 FROM active_serial_units WHERE tenant_id=? AND ticket_id=? AND id=?',(g.tenant['id'],ticket_id,unit)).fetchone():abort(404,'Unknown unit traveler.')
        if picked and picked not in {str(s['id']) for s in stations}:abort(400,'Choose an active station.')
        if request.method=='POST':
            category=request.form.get('category');note=request.form.get('note','').strip()
            if 'snippet_id' not in request.form and (category not in CATEGORIES or len(note)>1800 or (category=='Other' and not note)):abort(400,'Choose a request reason; Other requires a note.')
            with db():
                db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],ROLES);ticket(ticket_id)
                if usage=='reply' and not picked and not has_job_stations(db(),g.tenant['id'],ticket_id):abort(400,'Choose a receiving station; this job has no assigned stations.')
                if 'snippet_id' in request.form:category,body=selected(db(),g.tenant['id'],usage)
                else:body=category+(': '+note if note else '')
                row=db().execute('INSERT INTO job_threads(tenant_id,ticket_id,unit_id,station_id,category,created_by,created_at) VALUES(?,?,?,?,?,?,?)',(g.tenant['id'],ticket_id,unit or None,int(picked) if picked else None,category,g.user['id'],now()))
                thread_id=row.lastrowid
                message=db().execute('INSERT INTO job_messages(tenant_id,ticket_id,thread_id,actor_id,body,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],ticket_id,thread_id,g.user['id'],body,now()))
                seen(dict(id=thread_id,ticket_id=ticket_id),message.lastrowid)
            return redirect(url_for('job_conversation',thread_id=thread_id))
        from .message_snippets import suggested
        choices=available(db(),g.tenant['id'],usage)
        from .job_plan import current
        plan=current(db(),g.tenant['id'],ticket_id)
        packing=request.args.get('context')=='packing' or bool(plan and picked and any(str(plan['data'].get(stage,{}).get('station_id'))==picked for stage in ('packing','shipping')))
        related=[r for r in inbox() if r['ticket_id']==ticket_id and r['status']!='resolved']
        return render_template('new_job_message.html',ticket=job,snippets=choices,suggestions=suggested(choices,usage,packing),related=related,stations=stations,unit=unit,selected_station=picked)

    def accessible_thread(thread_id):
        thread=db().execute('SELECT * FROM job_threads WHERE tenant_id=? AND id=?',(g.tenant['id'],thread_id)).fetchone()
        if not thread:abort(404,'Conversation unavailable.')
        if not {'admin','planner'} & set(g.roles) and not any(r['id']==thread_id for r in inbox()):abort(403,'Conversation unavailable for this station.')
        return thread

    @app.get('/messages/<int:thread_id>/activity')
    @roles_required(*ROLES)
    def message_activity(thread_id):
        with db():
            db().execute('BEGIN IMMEDIATE')
            thread=accessible_thread(thread_id)
            messages=db().execute('SELECT m.*,u.username FROM job_messages m JOIN users u ON u.id=m.actor_id WHERE m.tenant_id=? AND m.thread_id=? ORDER BY m.id',(g.tenant['id'],thread_id)).fetchall()
            owner=db().execute('SELECT username FROM users WHERE id=?',(thread['owner_id'],)).fetchone() if thread['owner_id'] else None
            result=dict(version=thread['version'],latest=messages[-1]['id'] if messages else 0,status=thread['status'],owner=owner['username'] if owner else 'Unassigned',html=render_template('message_history.html',messages=messages))
        response=jsonify(result);response.headers['Cache-Control']='no-store';return response

    @app.post('/messages/<int:thread_id>/read')
    @roles_required(*ROLES)
    def message_read(thread_id):
        with db():
            db().execute('BEGIN IMMEDIATE')
            thread=accessible_thread(thread_id)
            last=request.form.get('last','')
            if not str(last).isdigit() or not db().execute('SELECT 1 FROM job_messages WHERE tenant_id=? AND thread_id=? AND id=?',(g.tenant['id'],thread_id,int(last))).fetchone():abort(400,'Unknown message.')
            seen(thread,int(last))
        return '',204

    @app.route('/messages/<int:thread_id>',methods=['GET','POST'])
    @roles_required(*ROLES)
    def job_conversation(thread_id):
        with db():
            db().execute('BEGIN IMMEDIATE');actor(db(),g.tenant['id'],g.user['id'],ROLES)
            thread=db().execute('SELECT t.*,s.name AS station_name,u.serial,owner.username AS owner_name FROM job_threads t LEFT JOIN users owner ON owner.id=t.owner_id LEFT JOIN stations s ON s.tenant_id=t.tenant_id AND s.id=t.station_id LEFT JOIN serial_units u ON u.tenant_id=t.tenant_id AND u.id=t.unit_id WHERE t.tenant_id=? AND t.id=?',(g.tenant['id'],thread_id)).fetchone()
            if not thread:abort(404,'Conversation unavailable.')
            if not {'admin','planner'} & set(g.roles) and not any(r['id']==thread_id for r in inbox()):abort(403,'This conversation is not addressed to your selected station or jobs.')
            job=ticket(thread['ticket_id']) if thread['ticket_id'] else None
            if request.method=='POST':
                if request.form.get('version')!=str(thread['version']):abort(409,'New activity arrived. Reopen this conversation before responding.')
                action=request.form.get('action');status=thread['status']
                if action in {'seen','working','clarify','resolved_here'}:
                    body={'seen':'Seen — I acknowledge this message.','working':'Working on it.','clarify':'I need clarification before I can proceed.','resolved_here':'Resolved at this station. Please review for closure.'}[action]
                    status='new' if action in {'clarify','resolved_here'} else ('acknowledged' if status!='resolved' else status)
                elif action in {'claim','unclaim'}:
                    if not {'admin','planner'} & set(g.roles):abort(403,'Only planners and admins can own requests.')
                    if action=='claim' and thread['owner_id'] not in (None,g.user['id']):abort(409,'Someone is already handling this request.')
                    if action=='unclaim' and thread['owner_id']!=g.user['id'] and 'admin' not in g.roles:abort(403,'Only the owner or an admin can release ownership.')
                    if status=='resolved':abort(409,'This request is resolved.')
                    owner=g.user['id'] if action=='claim' else None
                    db().execute('UPDATE job_threads SET owner_id=? WHERE tenant_id=? AND id=?',(owner,g.tenant['id'],thread_id))
                    body='I am handling this request.' if owner else 'Request returned to the unassigned queue.'
                    status='acknowledged' if owner else 'new'
                elif action in {'acknowledge','resolve'}:
                    if not {'admin','planner'} & set(g.roles):abort(403,'A planner or admin must acknowledge or resolve this request.')
                    status='acknowledged' if action=='acknowledge' else 'resolved'
                    body='Request acknowledged.' if action=='acknowledge' else 'Request marked resolved.'
                elif action=='reply':
                    if 'snippet_id' in request.form:
                        _,body=selected(db(),g.tenant['id'],'reply')
                    else:  # Existing open forms can still finish safely.
                        choice=request.form.get('quick_reply','');note=request.form.get('note','').strip()
                        if choice and choice not in REPLIES:abort(400,'Choose a listed reply.')
                        body=(choice+('\n' if choice and note else '')+note).strip()
                        if not 1<=len(body)<=2000:abort(400,'Choose a quick reply or enter up to 2,000 characters.')
                    if status=='resolved':status='new'
                    elif status=='new' and {'admin','planner'} & set(g.roles):status='acknowledged'
                else:abort(400,'Choose a conversation action.')
                db().execute('INSERT INTO job_messages(tenant_id,ticket_id,thread_id,actor_id,body,created_at) VALUES(?,?,?,?,?,?)',(g.tenant['id'],thread['ticket_id'],thread_id,g.user['id'],body,now()))
                db().execute('UPDATE job_threads SET status=?,version=version+1 WHERE tenant_id=? AND id=?',(status,g.tenant['id'],thread_id))
            messages=db().execute('SELECT m.*,u.username FROM job_messages m JOIN users u ON u.id=m.actor_id WHERE m.tenant_id=? AND m.thread_id=? ORDER BY m.id',(g.tenant['id'],thread_id)).fetchall()
            if messages:seen(thread,messages[-1]['id'])
        if request.method=='POST':return redirect(url_for('job_conversation',thread_id=thread_id))
        receipts=db().execute('SELECT u.username,m.created_at FROM job_message_reads r JOIN users u ON u.id=r.user_id JOIN job_messages m ON m.tenant_id=r.tenant_id AND m.thread_id=r.thread_id AND m.id=r.last_message_id WHERE r.tenant_id=? AND r.thread_id=? AND r.user_id!=? ORDER BY u.username',(g.tenant['id'],thread_id,g.user['id'])).fetchall()
        return render_template('job_conversation.html',thread=thread,ticket=job,messages=messages,receipts=receipts,snippets=available(db(),g.tenant['id'],'reply'))
