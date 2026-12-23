import json
from test_workflow import app,post,rows,sign_in,create_ticket
from test_part_variants import setup,selected
from test_finish_profiles import latest
from test_intake import receive,decision,rv


def shared(app,outside=False):
    c,pid,mid,_,_=setup(app,outside)
    sign_in(c,'admin')
    fields=dict(label='Shared blue',version='0',active='1',reason='Approved shared finish',outside_choice='1:0' if outside else '',instructions='Coat blue',inspection_requirements='Verify blue finish')
    assert post(c,'/admin/finish-profiles',**fields).status_code==302
    return c,pid,mid,latest(app,'finish_profile_saved'),fields


def test_shared_finish_material_and_snapshot(app):
    c,pid,mid,v,_=shared(app);sign_in(c,'planner')
    assert receive(c,**selected(v)).status_code==400
    assert receive(c,material_id='bad',**selected(v)).status_code==400
    response=receive(c,material_id=str(mid),**selected(v));assert response.status_code==302
    rid=response.location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    response=create_ticket(c,request_id=rid,request_version=rv(app,rid));assert response.status_code==302
    value=json.loads(rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")[0][0])
    assert value['selection_kind']=='production_finish_profile' and value['material_id']==mid
    assert value['part_id']==pid and value['label']=='Shared blue'


def test_shared_outside_finish_requires_vendor_route_and_blocks_changes(app):
    c,pid,mid,v,fields=shared(app,True);sign_in(c,'planner')
    rid=receive(c,material_id=str(mid),**selected(v)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==409
    outside=dict(outside_required='yes',outside_vendor='Coater',outside_service='Powder coat',outside_instructions='Coat blue',outside_inspection_requirements='Verify blue finish',outside_due_date='2030-01-01')
    rid=receive(c,material_id=str(mid),**(selected(v)|outside)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles',**(fields|dict(profile_id=v['id'],version=str(v['version']),label='Changed blue'))).status_code==302
    sign_in(c,'planner')
    assert create_ticket(c,request_id=rid,request_version=rv(app,rid)).status_code==409
    assert receive(c,material_id=str(mid),**selected(v)).status_code==409
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner'])
    sign_in(c,'planner','beta');assert receive(c,material_id=str(mid),**selected(v)).status_code==400


def test_shared_finish_cannot_bypass_part_specific_finish(app):
    c,pid,mid,v,fields=shared(app)
    assert post(c,'/admin/finish-profiles',**(fields|dict(profile_id=v['id'],version=str(v['version']),label='Black'))).status_code==302
    v=latest(app,'finish_profile_saved');sign_in(c,'planner')
    assert receive(c,material_id=str(mid),**selected(v)).status_code==400


def test_finish_attention_uses_org_default_without_relabeling_job(app):
    c,pid,mid,v,_=shared(app);sign_in(c,'planner')
    rid=receive(c,material_id=str(mid),**selected(v)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    response=create_ticket(c,request_id=rid,request_version=rv(app,rid));assert response.status_code==302
    tid=response.location.split('/')[-1]
    assert b'finish-attention' in c.get(response.location).data
    assert c.get('/tv/data').json['rows'][0]['finish_attention']
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=v['id']).status_code==302
    assert not c.get('/tv/data').json['rows'][0]['finish_attention']
    assert b'finish-attention' not in c.get(response.location).data
    assert b'Finish / variant: Shared blue' in c.get(response.location).data
    assert post(c,'/admin/finish-profiles',label='Satin chrome',version='0',active='1',reason='Default finish').status_code==302
    satin=latest(app,'finish_profile_saved');default=latest(app,'stock_default_finish_saved')
    assert post(c,'/admin/finish-profiles/default',version=str(default['version']),profile_id=satin['id']).status_code==302
    row=c.get('/tv/data').json['rows'][0]
    assert row['finish_attention'] and row['variant']['label']=='Shared blue'
