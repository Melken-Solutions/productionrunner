from test_workflow import app,post,sign_in,rows
from test_stock_shared_finishes import setup_shared,create
from productionrunner.database import connect
from productionrunner.stock_finishes import library,choices
from productionrunner.finish_profiles import default_finish


def test_default_preselects_without_changing_existing_jobs_and_can_clear(app):
    c,pid,finish=setup_shared(app)
    before=create(c,pid,finish)
    assert before.status_code==302
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=finish['id']).status_code==302
    with connect(app.config['DATABASE']) as conn:
        assert choices(library(conn,1),pid)['default_id']==finish['id']
        assert choices(library(conn,2),pid)['default_id']==''
        current=default_finish(conn,1)
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id='').status_code==409
    assert post(c,'/admin/finish-profiles/default',version=str(current['version']),profile_id='').status_code==302
    with connect(app.config['DATABASE']) as conn:
        assert choices(library(conn,1),pid)['default_id']==''
    assert len(rows(app,"SELECT * FROM events WHERE action='part_variant_applied'"))==1


def test_default_requires_admin_active_own_profile_and_respects_restrictions(app):
    c,pid,finish=setup_shared(app)
    sign_in(c,'planner')
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=finish['id']).status_code==403
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id='other-tenant').status_code==400
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=finish['id']).status_code==302
    assert post(c,f'/parts/{pid}/stock-finishes',version='0',restricted='yes').status_code==302
    with connect(app.config['DATABASE']) as conn:
        assert choices(library(conn,1),pid)['default_id']==''
    assert post(c,'/admin/finish-profiles',profile_id=finish['id'],version=str(finish['version']),action='deactivate').status_code==302
    with connect(app.config['DATABASE']) as conn:
        assert choices(library(conn,1),'unrestricted')['default_id']==''
        current=default_finish(conn,1)
    assert post(c,'/admin/finish-profiles/default',version=str(current['version']),profile_id=finish['id']).status_code==400


def test_default_prefers_eligible_matching_part_specific_variant(app):
    from test_part_variants import setup
    from test_finish_profiles import latest
    c,pid,mid,data,v=setup(app)
    sign_in(c,'admin')
    assert post(c,'/admin/finish-profiles',label='Black',version='0',active='1',reason='Shared finish').status_code==302
    finish=latest(app,'finish_profile_saved')
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=finish['id']).status_code==302
    with connect(app.config['DATABASE']) as conn:
        result=choices(library(conn,1),pid)
        assert result['default_id']==v['id']
        assert result['options'][0]['erp_pn']=='FIN-BLK'
