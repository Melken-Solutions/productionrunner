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


def test_final_inspection_can_share_packing_with_automatic_production(app):
    c,plan=setup(app);sign_in(c,'admin')
    for name in ('Laser 2','Timesaver','Inspection','Bending'):
        assert post(c,'/admin/stations',name=name,reason='Preset stations').status_code==302
    packing=plan['packing']['station_id']
    data=fields(packing)|dict(name='Wrap Plates',operation_key=['laser','deburr','bend','countersink','assembly'],station_id=['']*5)
    assert post(c,'/admin/build-presets',**data).status_code==302
    with connect(app.config['DATABASE']) as conn:
        preset=next(p for p in resolved(conn,1) if p['name']=='Wrap Plates')
    assert preset['plan']['inspection']['station_id']==packing
    assert preset['plan']['steps'][0]['station_id']==0  # Two lasers: planner chooses.
    assert [s['operation_template'] for s in preset['plan']['steps']]==data['operation_key']
    pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    sign_in(c,'planner');preset['plan']['dxf_required']=False
    assert post(c,f'/parts/{pid}/build-template',**payload(preset['plan']),template_version='0',confirm='yes').status_code==302
    saved=json.loads(rows(app,'SELECT data FROM part_plan_templates')[0][0])
    assert saved['plan']['inspection']['station_id']==packing
    sign_in(c,'admin')
    invalid=data|dict(name='Invalid production station',station_id=[str(packing)]+['']*4)
    response=post(c,'/admin/build-presets',**invalid)
    assert response.status_code==400 and b'Laser cut: choose a supported station' in response.data
    assert post(c,'/admin/build-presets',**(data|dict(name='Invalid inspection',inspection_station='999999'))).status_code==400
