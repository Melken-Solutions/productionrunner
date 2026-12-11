import json
from test_workflow import app,post,rows,sign_in,create_ticket
from test_parts import add_part
from test_part_variants import setup,selected
from test_intake import receive,decision,rv


def latest(app,action):
    row=rows(app,'SELECT id,detail FROM auth_events WHERE action=? ORDER BY id DESC',(action,))[0]
    return dict(json.loads(row['detail']),version=row['id'])


def profile(app,c):
    sign_in(c,'admin')
    data=dict(label='Shared satin',version='0',active='1',reason='Approved finish')
    assert post(c,'/admin/finish-profiles',**data).status_code==302
    return latest(app,'finish_profile_saved'),data


def assign(c,p,mid,*ids):
    data=dict(part_id=list(ids),profile_version=str(p['version']))
    for i,pid in enumerate(ids):data.update({f'version_{pid}':'0',f'material_{pid}':str(mid),f'erp_{pid}':f'ERP-{i}'})
    return post(c,f"/admin/finish-profiles/{p['id']}/apply",**data)


def test_reuse_with_distinct_part_materials_and_reviewed_job_snapshot(app):
    c,pid,mid,_,_=setup(app)
    p,data=profile(app,c);other=add_part(c,pn='OTHER').location.split('/')[-1]
    assert assign(c,p,mid,pid,other).status_code==302
    from productionrunner.part_variants import catalog
    from productionrunner.database import connect
    with connect(app.config['DATABASE']) as conn:vs=[v for v in catalog(conn,1).values() if v.get('profile_id')==p['id']]
    assert len(vs)==2 and {v['erp_pn'] for v in vs}=={'ERP-0','ERP-1'}
    v=next(v for v in vs if v['part_id']==pid)
    assert c.get('/admin/finish-profiles').status_code==200
    assert c.get(f"/admin/finish-profiles/{p['id']}/apply").status_code==200
    sign_in(c,'planner');rid=receive(c,**selected(v)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    result=create_ticket(c,request_id=rid,request_version=rv(app,rid));assert result.status_code==302
    snapshot=rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")[0][0]
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles',**(data|dict(profile_id=p['id'],version=str(p['version']),label='Updated satin'))).status_code==302
    assert b'Needs review' in c.get(f'/parts/{pid}/variants').data
    assert rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")[0][0]==snapshot
    sign_in(c,'planner');assert receive(c,**selected(v)).status_code==409


def test_bulk_apply_is_atomic_and_checks_stale_and_cross_org(app):
    c,pid,mid,_,_=setup(app);p,data=profile(app,c)
    before=len(rows(app,"SELECT id FROM auth_events WHERE action='part_variant_saved'"))
    assert assign(c,p,mid,pid,'missing').status_code==404
    assert len(rows(app,"SELECT id FROM auth_events WHERE action='part_variant_saved'"))==before
    assert assign(c,dict(p,version=0),mid,pid).status_code==409
    assert assign(c,p,mid,pid,pid).status_code==400
    sign_in(c,'planner');assert assign(c,p,mid,pid).status_code==403
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin,planner'])
    sign_in(c,'admin','beta');assert c.get(f"/admin/finish-profiles/{p['id']}/apply").status_code==404
    assert assign(c,p,mid,pid).status_code==400


def test_existing_variant_can_link_without_duplicate_or_requirement_override(app):
    c,pid,mid,data,v=setup(app,True);p,pdata=profile(app,c)
    r=post(c,f'/parts/{pid}/variants',**(data|dict(variant_id=v['id'],version=str(v['version']),profile_id=p['id'],profile_version=str(p['version']))))
    assert r.status_code==302
    linked=latest(app,'part_variant_saved');assert linked['id']==v['id'] and linked['outside'] is None and linked['label']==p['label']
    assert assign(c,p,mid,pid).status_code==409
    assert post(c,'/admin/finish-profiles',profile_id=p['id'],version=str(p['version']),action='deactivate').status_code==302
    sign_in(c,'planner');assert receive(c,**selected(linked)).status_code==409
