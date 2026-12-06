"""One reviewed, atomic, retry-safe request-to-floor command."""
import hashlib
import json
from itsdangerous import URLSafeTimedSerializer, BadSignature
from werkzeug.datastructures import MultiDict
from flask import g,render_template,request,url_for,jsonify,abort,redirect
from .release_readiness import assess, require_ready, fingerprint
from .intake import get_request,document_state
from . import erp
from .workflow_defaults import settings as workflow_settings


def register(app,db,roles_required,now):
    @app.context_processor
    def readiness_context():
        return dict(request_release_readiness=lambda row:assess(db(),g.tenant['id'],row))

    signer=URLSafeTimedSerializer(app.config['SECRET_KEY'],salt='guided-release-v1')

    @app.post('/requests/<rid>/release')
    @roles_required('planner')
    def release_request(rid):
        from .intake import actor, log
        token=request.form.get('review_token','')
        try:review=signer.loads(token,max_age=3600)
        except BadSignature:abort(409,'Release review expired or changed. Reopen the review before releasing.')
        if (review.get('tenant'),review.get('user'),review.get('rid')) != (g.tenant['id'],g.user['id'],rid):abort(403,'This review belongs to a different user or organization.')
        if request.form.get('release_confirm')!='yes':abort(400,'Confirm the complete release review.')
        choices={key:request.form.get(key,'') for key in ('tracking','lot_size','serials')}
        submission=hashlib.sha256(json.dumps(choices,sort_keys=True).encode()).hexdigest()
        token_hash=hashlib.sha256(token.encode()).hexdigest()
        with db():
            db().execute('BEGIN IMMEDIATE')
            actor(db(),g.tenant['id'],g.user['id'],('planner',))
            row=get_request(db(),g.tenant['id'],rid)
            previous=db().execute("SELECT detail FROM intake_events WHERE tenant_id=? AND request_id=? AND action='guided_release_completed' ORDER BY id DESC LIMIT 1",(g.tenant['id'],rid)).fetchone()
            if previous:
                prior=json.loads(previous['detail'])
                if prior['token_hash']!=token_hash or prior['submission']!=submission:abort(409,'This request was already released with another review or tracking choice. Open its existing job.')
                if row['ticket_id']!=prior['ticket_id']:abort(409,'The released job changed or was deleted. Open the request history.')
                return redirect(url_for('ticket_detail',ticket_id=prior['ticket_id']))
            if row['status'] not in {'preparing','approved'}:abort(409,'This request already has a ticket or is cancelled. Open its current job.')
            result=assess(db(),g.tenant['id'],row)
            require_ready(result)
            if fingerprint(db(),g.tenant['id'],row,result)!=review['fingerprint']:abort(409,'The request, documents, or referenced settings changed. Reopen the release review.')
            actions=app.extensions['release_actions']
            why='Consolidated document, plan and release review'
            form=MultiDict(dict(choices,confirm='yes',external_ack='yes',plan_review='yes',reason=why))
            if row['status']=='preparing':
                actions['approve'](row,form,why)
                row=get_request(db(),g.tenant['id'],rid)
            form.update(dict(request_version=str(row['version']),workflow_version=str(workflow_settings(db(),g.tenant['id'])['version'])))
            tid=actions['create'](rid,form)
            ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],tid)).fetchone()
            details=erp.job_details(db(),g.tenant['id'],tid)
            if details:
                form.update(dict(erp_present='yes',erp_confirm='yes'))
                for key,value in details['values'].items():form['erp_'+key]=value
                form.setlist('erp_checks',[str(i) for i in range(len(details['path']['checks']))])
                actions['erp'](ticket,form)
                ticket=db().execute('SELECT * FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],tid)).fetchone()
            actions['release'](ticket,form,why)
            log(db(),g.tenant['id'],g.user['id'],rid,'guided_release_completed',dict(ticket_id=tid,token_hash=token_hash,submission=submission),now())
        return redirect(url_for('ticket_detail',ticket_id=tid))

    @app.get('/requests/<rid>/release-state')
    @roles_required('planner')
    def release_state(rid):
        row=get_request(db(),g.tenant['id'],rid)
        ticket=db().execute('SELECT id,version FROM tickets WHERE tenant_id=? AND id=?',(g.tenant['id'],row['ticket_id'])).fetchone() if row['ticket_id'] else None
        details=erp.job_details(db(),g.tenant['id'],ticket['id']) if ticket else None
        return jsonify(status=row['status'],version=row['version'],erp_config_version=erp.settings(db(),g.tenant['id'])['version'],ticket=(dict(ticket,erp_config_version=details['config_version'] if details else None) if ticket else None))

    @app.get('/requests/<rid>/release-review')
    @roles_required('planner')
    def release_review(rid):
        row=get_request(db(),g.tenant['id'],rid)
        if row['status'] not in {'preparing','approved'}:
            abort(409,'This request already has a ticket or is cancelled. Open its job to review the current release status.')
        tenant=g.tenant['id']
        readiness=assess(db(),tenant,row)
        issues=readiness['issues'];plan=readiness['plan'];docs=readiness['docs'];part=docs['part']
        review_token=signer.dumps(dict(tenant=tenant,user=g.user['id'],rid=rid,fingerprint=fingerprint(db(),tenant,row,readiness)))
        details=erp.saved(db(),tenant,rid);cfg=erp.settings(db(),tenant)
        path=next((p for p in cfg['paths'] if p['id']==details['path_id']),None)
        workflow=workflow_settings(db(),tenant)
        return render_template('release_review.html',review_token=review_token,entry=row,docs=docs,issues=issues,plan=plan,workflow=workflow,path=path)
