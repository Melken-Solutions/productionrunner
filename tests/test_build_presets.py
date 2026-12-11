import json
from test_workflow import app,post,rows,sign_in
from test_request_job_plan import setup,payload
from productionrunner.build_presets import catalog,resolved
from productionrunner.database import connect

def test_starters_resolve_sequences_and_ambiguous_stations(app):
    c,_=setup(app);sign_in(c,'admin')
    for name in ('Laser 2','Timesaver','Inspection','Bending'):
        assert post(c,'/admin/stations',name=name,reason='Test preset stations').status_code==302
    with connect(app.config['DATABASE']) as conn:
        presets={p['id']:p for p in resolved(conn,1)}
    p=presets['flat-machined']['plan']
    assert [s['operation_template'] for s in p['steps']]==['laser','countersink','tap','deburr']
    assert p['steps'][0]['station_id']==0
    assert all(s['station_id'] for s in p['steps'][1:])
    assert p['dxf_required'] and p['inspection']['criteria'] and p['packing']['station_id']
    assert c.get('/admin/build-presets').status_code==200
    assert c.get('/admin/build-presets?edit=flat').status_code==200
    sign_in(c,'planner');pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    assert b'Start from a preset' in c.get(f'/parts/{pid}/build-template').data
    assert c.get('/admin/build-presets').status_code==403


def fields(sid):
    return dict(name='Assembly route',version='0',operation_key=['assembly','general-production'],station_id=[str(sid),str(sid)],
                inspection_key='inspection',inspection_station=str(sid),packing_key='packing',packing_station=str(sid),shipping_key='shipping',shipping_station=str(sid))


def test_custom_preset_reviewed_part_snapshot_and_isolation(app):
    c,plan=setup(app);sid=plan['packing']['station_id'];sign_in(c,'admin')
    # General operations without station restrictions can use this organization station.
    data=fields(sid)
    assert post(c,'/admin/build-presets',**data).status_code==302
    with connect(app.config['DATABASE']) as conn:
        custom=next(p for p in resolved(conn,1) if p['name']=='Assembly route')
    pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    sign_in(c,'planner')
    assert post(c,f'/parts/{pid}/build-template',**payload(custom['plan']),template_version='0',confirm='yes').status_code==302
    snapshot=rows(app,'SELECT data FROM part_plan_templates')[0][0]
    assert [s['name'] for s in json.loads(snapshot)['plan']['steps']]==['Assembly','Production operation']
    sign_in(c,'admin')
    edit=data|dict(preset_id=custom['id'],version=str(custom['version']),name='Changed assembly')
    assert post(c,'/admin/build-presets',**edit).status_code==302
    assert post(c,'/admin/build-presets',**edit).status_code==409
    assert rows(app,'SELECT data FROM part_plan_templates')[0][0]==snapshot
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin,planner'])
    sign_in(c,'admin','beta')
    assert c.get('/admin/build-presets?edit='+custom['id']).status_code==404
    assert post(c,'/admin/build-presets',**data).status_code==400


def test_retired_and_unavailable_operations_are_not_applied(app):
    c,plan=setup(app);sign_in(c,'admin')
    assert post(c,'/admin/build-presets',preset_id='flat',version='0',action='retire').status_code==302
    assert post(c,'/admin/operation-templates',key='countersink',version='0',action='retire',reason='Not offered').status_code==302
    with connect(app.config['DATABASE']) as conn:
        presets={p['id']:p for p in resolved(conn,1)}
    assert 'flat' not in presets
    assert presets['strike']['unavailable']
    data=fields(plan['packing']['station_id'])|dict(operation_key=['countersink'],station_id=[''])
    assert post(c,'/admin/build-presets',**data).status_code==400
