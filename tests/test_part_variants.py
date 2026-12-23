import json
import pytest
from test_workflow import app,post,rows,sign_in,create_ticket
from test_parts import add_part
from test_intake import receive,decision,rv,FIELDS


def setup(app,outside=False):
    c=app.test_client();sign_in(c,'admin')
    assert post(c,'/admin/materials',name='Stainless satin stock',metal='Stainless',gauge='14 ga',finish='Satin',reason='Approved stock').status_code==302
    mid=rows(app,'SELECT id FROM materials')[0][0]
    pid=add_part(c).location.split('/')[-1]
    if outside:assert post(c,'/admin/vendors',name='Coater',services='Powder coat',active='1',reason='Approved supplier').status_code==302
    data=dict(label='Black',erp_pn='FIN-BLK',material_id=str(mid),version='0',active='1',reason='Approved finish',outside_choice='1:0' if outside else '',instructions='Coat black per drawing',inspection_requirements='Verify black coverage')
    r=post(c,f'/parts/{pid}/variants',**data);assert r.status_code==302,r.data
    variant=json.loads(rows(app,"SELECT detail FROM auth_events WHERE action='part_variant_saved' ORDER BY id DESC")[0][0]);variant['version']=rows(app,"SELECT id FROM auth_events WHERE action='part_variant_saved' ORDER BY id DESC")[0][0]
    sign_in(c,'planner')
    return c,pid,mid,data,variant


def selected(v):return dict(variant_id=v['id'],variant_version=str(v['version']))


def test_variant_required_snapshot_and_admin_edits_do_not_change_job(app):
    c,pid,mid,data,v=setup(app)
    rid=receive(c,material_id=str(mid)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==409
    assert post(c,f'/requests/{rid}/edit',**(FIELDS|selected(v)|dict(version=rv(app,rid),reason='Choose finish'))).status_code==302
    assert decision(app,c,rid).status_code==302
    result=create_ticket(c,request_id=rid,request_version=rv(app,rid));assert result.status_code==302,result.data
    tid=result.location.split('/')[-1]
    assert b'Black' in c.get(result.location).data
    assert b'FIN-BLK' in c.get(result.location+'/traveler').data
    snapshot=json.loads(rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")[0][0]);assert snapshot['label']=='Black'
    sign_in(c,'admin')
    assert post(c,f'/parts/{pid}/variants',**(data|dict(variant_id=v['id'],version=str(v['version']),label='New black',active='0'))).status_code==302
    assert json.loads(rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")[0][0])==snapshot
    assert b'Finish / variant: Black' in c.get('/packing/'+tid).data


def test_outside_variant_cannot_release_without_exact_process(app):
    c,pid,mid,data,v=setup(app,True)
    rid=receive(c,**selected(v)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==409
    outside=dict(outside_required='yes',outside_vendor='Coater',outside_service='Powder coat',outside_instructions='Coat black per drawing',outside_inspection_requirements='Verify black coverage',outside_due_date='2030-01-01',outside_reference='PO-2')
    assert post(c,f'/requests/{rid}/edit',**(FIELDS|selected(v)|outside|dict(version=rv(app,rid),reason='Apply outside plan'))).status_code==302
    assert decision(app,c,rid).status_code==302
    result=create_ticket(c,request_id=rid,request_version=rv(app,rid),outside_sequence='2',route='Cut | Cut\nPowder coat | Coat\nAssembly | Assemble')
    assert result.status_code==302,result.data
    assert rows(app,'SELECT service FROM outside_steps')[0][0]=='Powder coat'


def test_variants_reject_stale_cross_part_and_unauthorized_changes(app):
    c,pid,mid,data,v=setup(app)
    assert post(c,f'/parts/{pid}/variants',**data).status_code==403
    other=add_part(c,pn='OTHER').location.split('/')[-1]
    assert receive(c,pn='OTHER',**selected(v)).status_code==400
    assert not rows(app,'SELECT * FROM intake_requests')
    sign_in(c,'admin')
    assert post(c,f'/parts/{pid}/variants',**(data|dict(variant_id=v['id'],version=str(v['version']),label='Mirror'))).status_code==302
    assert post(c,f'/parts/{pid}/variants',**(data|dict(variant_id=v['id'],version=str(v['version'])))).status_code==409
    sign_in(c,'planner');assert receive(c,**selected(v)).status_code==409
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin,planner'])
    sign_in(c,'admin','beta');assert c.get(f'/parts/{pid}/variants').status_code==404
    assert receive(c,**selected(v)).status_code==400


def test_variant_change_after_approval_blocks_ticket_creation(app):
    c,pid,mid,data,v=setup(app)
    rid=receive(c,**selected(v)).location.split('/')[-1];assert decision(app,c,rid).status_code==302
    sign_in(c,'admin');assert post(c,f'/parts/{pid}/variants',**(data|dict(variant_id=v['id'],version=str(v['version']),label='Changed'))).status_code==302
    sign_in(c,'planner');assert create_ticket(c,request_id=rid,request_version=rv(app,rid)).status_code==409
    assert not rows(app,'SELECT * FROM tickets')


def test_variant_admin_ui_and_missing_material_validation(app):
    c,pid,mid,data,v=setup(app)
    sign_in(c,'admin');page=c.get(f'/parts/{pid}/variants?edit='+v['id']);assert page.status_code==200
    assert b'Stainless satin stock' in page.data
    assert post(c,f'/parts/{pid}/variants',**(data|dict(material_id='999'))).status_code in (400,409)


def test_stock_variant_is_required_and_visible_without_manufacturing(app):
    c,pid,mid,data,v=setup(app,True)
    c.get('/stock/new')
    with c.session_transaction() as session:token=session['stock_token']
    fields=dict(token=token,part_id=pid,quantity='3',source='erp',source_reference='SO-1',destination='Customer',approved_stock='yes')
    assert post(c,'/stock/new',**fields).status_code==400
    response=post(c,'/stock/new',**(fields|selected(v)));assert response.status_code==302,response.data
    assert not rows(app,'SELECT * FROM operations')
    tid=rows(app,'SELECT id FROM tickets')[0][0]
    assert b'Finish / variant: Black' in c.get(response.location).data
    row=next(r for r in c.get('/tv/data').get_json()['rows'] if r['ticket_id']==tid)
    assert row['variant']['label']=='Black'


def test_variant_finishing_cannot_be_removed_from_job(app):
    c,pid,mid,data,v=setup(app,True)
    outside=dict(outside_required='yes',outside_vendor='Coater',outside_service='Powder coat',outside_instructions='Coat black per drawing',outside_inspection_requirements='Verify black coverage',outside_due_date='2030-01-01')
    rid=receive(c,**(selected(v)|outside)).location.split('/')[-1];assert decision(app,c,rid).status_code==302
    result=create_ticket(c,request_id=rid,request_version=rv(app,rid),outside_sequence='2',route='Cut | Cut\nPowder coat | Coat\nAssembly | Assemble');assert result.status_code==302
    from productionrunner.database import connect
    from productionrunner.part_variants import require_service
    from werkzeug.exceptions import Conflict
    tid=result.location.split('/')[-1]
    with app.test_request_context(),connect(app.config['DATABASE']) as conn:
        require_service(conn,1,tid)
        conn.execute('DELETE FROM outside_steps WHERE ticket_id=?',(tid,))
        with pytest.raises(Conflict):require_service(conn,1,tid)
        conn.rollback()
