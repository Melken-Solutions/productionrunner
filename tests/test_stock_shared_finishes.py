import json
from test_workflow import app, post, rows, sign_in
from test_parts import add_part
from test_finish_profiles import profile
from productionrunner.database import connect
from productionrunner.stock_finishes import library, choices


def setup_shared(app):
    c=app.test_client();sign_in(c,'admin')
    pid=add_part(c).location.split('/')[-1]
    finish,_=profile(app,c)
    return c,pid,finish


def create(c,pid,finish):
    c.get('/stock/new')
    with c.session_transaction() as session:token=session['stock_token']
    return post(c,'/stock/new',token=token,part_id=pid,quantity='3',source='erp',source_reference='SO-SHARED',destination='Customer',approved_stock='yes',variant_id=finish['id'],variant_version=str(finish['version']))


def test_shared_finish_reusable_without_part_variants_and_immutable_after_pick(app):
    c,pid,finish=setup_shared(app)
    other=add_part(c,pn='OTHER').location.split('/')[-1]
    sign_in(c,'planner')
    first=create(c,pid,finish);second=create(c,other,finish)
    assert first.status_code==second.status_code==302
    assert not rows(app,"SELECT * FROM auth_events WHERE action='part_variant_saved'")
    assert not rows(app,'SELECT * FROM operations')
    assert not rows(app,'SELECT * FROM outside_steps')
    snapshots=rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")
    assert len(snapshots)==2
    assert all(json.loads(r[0])['selection_kind']=='stock_finish_profile' for r in snapshots)
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles',profile_id=finish['id'],version=str(finish['version']),action='deactivate').status_code==302
    assert create(c,pid,finish).status_code==400
    sign_in(c,'operator')
    assert post(c,first.location,version='1',identity='yes',quantity='yes',condition='yes',variant_id=finish['id']).status_code==302
    assert b'Shared satin' in c.get(first.location).data


def test_restriction_staleness_and_tenant_guard(app):
    c,pid,finish=setup_shared(app)
    sign_in(c,'planner')
    assert post(c,f'/parts/{pid}/stock-finishes',version='0',restricted='yes').status_code==403
    assert create(c,pid,dict(finish,version=0)).status_code==409
    assert create(c,pid,dict(finish,id='FIN-OTHER-TENANT')).status_code==400
    sign_in(c,'admin')
    assert post(c,f'/parts/{pid}/stock-finishes',version='0',restricted='yes').status_code==302
    assert post(c,f'/parts/{pid}/stock-finishes',version='0').status_code==409
    assert create(c,pid,finish).status_code==400
    with connect(app.config['DATABASE']) as conn:
        assert choices(library(conn,1),pid)==dict(options=[],required=True,default_id='')
        assert not choices(library(conn,2),pid)['options']
    assert not rows(app,'SELECT * FROM tickets')


def test_specific_variant_takes_precedence_over_shared_label(app):
    from test_part_variants import setup
    c,pid,mid,data,v=setup(app)
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles',label='Black',version='0',active='1',reason='Shared finish').status_code==302
    with connect(app.config['DATABASE']) as conn:
        options=choices(library(conn,1),pid)['options']
        assert len(options)==1 and options[0]['id']==v['id'] and options[0]['erp_pn']=='FIN-BLK'


def test_shared_vendor_finish_does_not_add_production_or_vendor_work(app):
    c,pid,finish=setup_shared(app)
    assert post(c,'/admin/vendors',name='Coater',services='Powder coat',active='1',reason='Approved supplier').status_code==302
    assert post(c,'/admin/finish-profiles',profile_id=finish['id'],version=str(finish['version']),label='Coated',active='1',reason='Approved finish',outside_choice='1:0',instructions='Coat part',inspection_requirements='Verify coverage').status_code==302
    from test_finish_profiles import latest
    finish=latest(app,'finish_profile_saved')
    response=create(c,pid,finish);assert response.status_code==302
    snapshot=json.loads(rows(app,"SELECT detail FROM events WHERE action='part_variant_applied'")[0][0])
    assert snapshot['label']=='Coated' and snapshot['outside'] is None
    assert not rows(app,'SELECT * FROM operations')
    assert not rows(app,'SELECT * FROM outside_steps')


def test_planner_can_correct_shared_finish_and_repeat_requires_production_review(app):
    c,pid,finish=setup_shared(app)
    response=create(c,pid,finish);assert response.status_code==302
    tid=response.location.split('/')[2]
    assert post(c,'/admin/finish-profiles',label='Mirror',version='0',active='1',reason='Approved finish').status_code==302
    from test_finish_profiles import latest
    other=latest(app,'finish_profile_saved')
    sign_in(c,'planner')
    assert post(c,f'/stock/{tid}/finish',version='1',variant_id=other['id'],variant_version=str(other['version'])).status_code==302
    assert b'Finish / variant: Mirror' in c.get(response.location).data
    from productionrunner.repeat_jobs import snapshot
    with connect(app.config['DATABASE']) as conn:
        result=snapshot(conn,1,tid)
        assert result['variant'] is None
        assert any('source stock finish was Mirror' in warning for warning in result['warnings'])
