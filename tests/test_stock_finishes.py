import json
from test_workflow import app,post,rows,sign_in
from test_part_variants import setup,selected


def order(app):
    c,pid,mid,data,v=setup(app)
    c.get('/stock/new')
    with c.session_transaction() as session:token=session['stock_token']
    r=post(c,'/stock/new',token=token,part_id=pid,quantity='3',source='erp',source_reference='SO-FIN',destination='Customer',approved_stock='yes',**selected(v))
    assert r.status_code==302
    return c,r.location,pid,data,v


def pick(c,path,version='1',**fields):
    return post(c,path,version=version,identity='yes',quantity='yes',condition='yes',**fields)


def test_picker_must_match_saved_finish_and_records_it(app):
    c,path,pid,data,v=order(app);sign_in(c,'operator')
    assert b'Finish being picked' in c.get(path).data
    assert pick(c,path).status_code==400
    assert pick(c,path,variant_id='wrong').status_code==400
    assert pick(c,path,**selected(v)).status_code==302
    event=json.loads(rows(app,"SELECT detail FROM events WHERE action='stock_pick_verified'")[0][0])
    assert event['variant']['label']=='Black'
    assert not rows(app,'SELECT * FROM operations')


def test_planner_corrects_before_pick_and_stale_picker_cannot_confirm(app):
    c,path,pid,data,v=order(app);tid=path.split('/')[2]
    sign_in(c,'admin')
    assert post(c,f'/parts/{pid}/variants',**(data|dict(label='Mirror'))).status_code==302
    row=rows(app,"SELECT id,detail FROM auth_events WHERE action='part_variant_saved' ORDER BY id DESC")[0]
    other=dict(json.loads(row['detail']),version=row['id'])
    sign_in(c,'operator')
    assert post(c,f'/stock/{tid}/finish',version='1',**selected(other)).status_code==403
    sign_in(c,'planner')
    assert post(c,f'/stock/{tid}/finish',version='1',**selected(other)).status_code==302
    assert b'Finish / variant: Mirror' in c.get(path).data
    assert json.loads(rows(app,"SELECT detail FROM intake_events WHERE action='part_variant_selected' ORDER BY id DESC")[0][0])['label']=='Mirror'
    sign_in(c,'operator');assert pick(c,path,**selected(v)).status_code==409
    assert pick(c,path,version='2',**selected(other)).status_code==302
    sign_in(c,'planner');assert post(c,f'/stock/{tid}/finish',version='3',**selected(v)).status_code==409


def test_older_stock_job_can_choose_finish_once_and_rollback_bad_confirmation(app):
    from test_stock_orders import create
    c=app.test_client();r,_=create(app,c);path=r.location
    pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    sign_in(c,'admin')
    assert post(c,'/admin/materials',name='Stock',metal='Stainless',gauge='14 ga',finish='Satin',reason='Approved stock').status_code==302
    mid=rows(app,'SELECT id FROM materials')[0][0]
    assert post(c,f'/parts/{pid}/variants',label='Mirror',material_id=str(mid),version='0',active='1',reason='Approved finish').status_code==302
    row=rows(app,"SELECT id,detail FROM auth_events WHERE action='part_variant_saved' ORDER BY id DESC")[0]
    v=dict(json.loads(row['detail']),version=row['id'])
    sign_in(c,'operator')
    assert post(c,path,version='1',identity='yes',**selected(v)).status_code==400
    assert not rows(app,"SELECT * FROM events WHERE action='part_variant_applied'")
    assert pick(c,path,**selected(v)).status_code==302
    assert len(rows(app,"SELECT * FROM events WHERE action='part_variant_applied'"))==1
