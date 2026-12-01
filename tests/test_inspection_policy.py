import json
from test_workflow import app,post,rows,sign_in
from test_lots import setup,complete,tv
from test_lot_consolidation import merge
from productionrunner.inspection_policy import assessment,checks
from productionrunner.database import connect


def waiting(app):
    c,tid,units,ops=setup(app,total=105)
    sign_in(c,'operator')
    for u in units:assert complete(app,c,u['id'],ops[0]).status_code==302
    sign_in(c,'planner');assert merge(app,c,tid).status_code==302
    sign_in(c,'operator')
    for op in ops[1:]:assert post(c,f'/tickets/{tid}/complete',version=tv(app,tid),operation_id=op['id'],confirm='yes').status_code==302
    return c,tid


def enable(app,c):
    sign_in(c,'admin')
    assert post(c,'/admin/inspection-policy',version='0',mode='small_shop').status_code==302
    sign_in(c,'operator')


def fields(app,c,tid):
    with c.session_transaction() as s:uid=s['user_id']
    with connect(app.config['DATABASE']) as conn:
        a=assessment(conn,1,tid,uid);items=checks(conn,1,tid)
    return dict(version=tv(app,tid),touch_inspection='yes',inspection_policy_version=f"{a['version']}:{a['requirement_version']}:{a['plan_id']}",check_result=['pass']*len(items),check_na_reason=['']*len(items),inspected_quantity='105',self_inspection_confirm='yes',result='pass',notes='')


def test_small_shop_records_self_inspection_without_losing_original_history(app):
    c,tid=waiting(app)
    assert post(c,f'/tickets/{tid}/inspect',**fields(app,c,tid)).status_code==403
    enable(app,c)
    assert b'Self-inspection' in c.get('/inspection/'+tid).data
    data=fields(app,c,tid)
    assert post(c,f'/tickets/{tid}/inspect',**(data|dict(self_inspection_confirm=''))).status_code==400
    assert not rows(app,"SELECT * FROM events WHERE action='inspection_accountability_recorded'")
    assert post(c,f'/tickets/{tid}/inspect',**data).status_code==302
    assert rows(app,'SELECT state FROM tickets')[0][0]=='accepted'
    event=json.loads(rows(app,"SELECT detail FROM events WHERE action='inspection_accountability_recorded'")[0][0])
    assert event['inspection_type']=='self-inspected' and event['mode']=='small_shop'
    assert len(rows(app,'SELECT * FROM unit_completions'))==3
    assert len(rows(app,'SELECT * FROM inspections'))==1


def test_stricter_job_measurements_check_failures_and_stale_policy(app):
    c,tid=waiting(app);enable(app,c);data=fields(app,c,tid)
    assert post(c,f'/tickets/{tid}/inspect',**(data|dict(check_result=['fail']+data['check_result'][1:]))).status_code==400
    assert post(c,f'/tickets/{tid}/inspect',**(data|dict(check_result=['na']+data['check_result'][1:]))).status_code==400
    assert post(c,f'/tickets/{tid}/inspect',**(data|dict(inspected_quantity='50'))).status_code==400
    sign_in(c,'planner')
    assert post(c,f'/tickets/{tid}/inspection-requirements',version=tv(app,tid),measurements_required='yes').status_code==302
    sign_in(c,'operator')
    assert post(c,f'/tickets/{tid}/inspect',**(data|dict(version=tv(app,tid)))).status_code==409
    assert post(c,f'/tickets/{tid}/inspect',**fields(app,c,tid)).status_code==400
    sign_in(c,'planner')
    assert post(c,f'/tickets/{tid}/inspection-requirements',version=tv(app,tid),independent_required='yes',measurements_required='yes').status_code==302
    sign_in(c,'operator')
    assert post(c,f'/tickets/{tid}/inspect',**(fields(app,c,tid)|dict(notes='Measured 10 mm'))).status_code==403
    sign_in(c,'inspector')
    assert post(c,f'/tickets/{tid}/inspect',**(fields(app,c,tid)|dict(notes='Measured 10 mm'))).status_code==302
    assert json.loads(rows(app,"SELECT detail FROM events WHERE action='inspection_accountability_recorded'")[0][0])['inspection_type']=='independent'


def test_lot_self_inspection_and_hold(app):
    c,tid,units,ops=setup(app,total=2,size=2)
    sign_in(c,'operator')
    for op in ops:assert complete(app,c,units[0]['id'],op).status_code==302
    enable(app,c)
    u=rows(app,'SELECT * FROM active_serial_units')[0]
    assert post(c,f"/units/{u['id']}/inspect",version=u['version'],inspected_quantity='2',result='fail',notes='Defect found',self_inspection_confirm='yes').status_code==302
    assert rows(app,'SELECT state FROM serial_units')[0][0]=='held'
    assert json.loads(rows(app,"SELECT detail FROM events WHERE action='inspection_accountability_recorded'")[0][0])['self_inspection']


def test_policy_permissions_and_version_guard(app):
    c=app.test_client();sign_in(c,'planner')
    assert c.get('/admin/inspection-policy').status_code==403
    sign_in(c,'admin')
    assert post(c,'/admin/inspection-policy',mode='small_shop',version='0').status_code==302
    assert post(c,'/admin/inspection-policy',mode='independent',version='0').status_code==409
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin'])
    sign_in(c,'admin',tenant='beta')
    assert b'value="independent" selected' in c.get('/admin/inspection-policy').data


def test_legacy_default_is_distinct_from_custom_independent_requirement():
    from productionrunner.inspection_policy import legacy_default,policy_criteria
    from productionrunner.operation_templates import LEGACY_INSPECTION_CRITERIA,current
    cfg=dict(operation_template='inspection',operation_template_version=0,criteria=LEGACY_INSPECTION_CRITERIA)
    assert legacy_default(cfg)
    assert 'independent inspector' not in policy_criteria(cfg)
    assert 'independent inspector' in policy_criteria(cfg|dict(operation_template_version=1))
    assert 'independent inspector' in policy_criteria(cfg|dict(criteria=LEGACY_INSPECTION_CRITERIA+' Customer requires independence.'))


def test_small_shop_rework_requires_acknowledgement(app):
    from test_production_controls import held_batch,authorize,repair
    c,path=held_batch(app)
    case=authorize(c,path).location
    sign_in(c,'operator');assert repair(c,case).status_code==302
    enable(app,c)
    data=dict(version='2',result='pass',notes='Measured results on completed check sheet R-12')
    assert post(c,case+'/inspect',**data).status_code==400
    assert post(c,case+'/inspect',**data,self_inspection_confirm='yes').status_code==302
    event=json.loads(rows(app,"SELECT detail FROM events WHERE action='inspection_accountability_recorded' ORDER BY id DESC")[0][0])
    assert event['self_inspection'] and event['production_contributors']


def test_legacy_waiting_job_policy_and_explicit_override(app,monkeypatch):
    from productionrunner.operation_templates import LEGACY_INSPECTION_CRITERIA
    c,tid=waiting(app);enable(app,c)
    cfg=dict(operation_template='inspection',operation_template_version=0,criteria=LEGACY_INSPECTION_CRITERIA)
    monkeypatch.setattr('productionrunner.job_plan.current',lambda *args:dict(id=123,data=dict(inspection=cfg)))
    with c.session_transaction() as session:uid=session['user_id']
    with connect(app.config['DATABASE']) as conn:
        a=assessment(conn,1,tid,uid)
        assert a['allowed'] and a['legacy_default_policy'] and not a['measurements_required']
        cfg['independent_required']=True
        assert not assessment(conn,1,tid,uid)['allowed']
        cfg.pop('independent_required');cfg['operation_template_version']=1
        assert not assessment(conn,1,tid,uid)['allowed']


def test_tap_checks_and_predefined_hold_reason(app):
    c,tid=waiting(app);enable(app,c);data=fields(app,c,tid)
    values=data.pop('check_result');data.pop('check_na_reason')
    data.update({f'check_result_{i}':'pass' for i in range(len(values))})
    data['check_result_2']='fail';data['result']='fail'
    assert post(c,f'/tickets/{tid}/inspect',**data).status_code==400
    assert post(c,f'/tickets/{tid}/inspect',**data,failure_reason='Surface damage or finish').status_code==302
    evidence=json.loads(rows(app,'SELECT notes FROM inspections')[0][0])
    assert evidence['failure_reason']=='Surface damage or finish' and evidence['details']==''
    assert evidence['checks'][2]['result']=='fail'


def test_explicit_measurements_use_valid_numeric_values(app):
    c,tid=waiting(app);enable(app,c);sign_in(c,'planner')
    assert post(c,f'/tickets/{tid}/inspection-requirements',version=tv(app,tid),measurements_required='yes').status_code==302
    sign_in(c,'operator');data=fields(app,c,tid)
    assert post(c,f'/tickets/{tid}/inspect',**data).status_code==400
    for value in ['NaN','Infinity','garbage']:
        assert post(c,f'/tickets/{tid}/inspect',**data,measurement_value=value,measurement_unit='mm',measurement_check='3').status_code==400
    assert post(c,f'/tickets/{tid}/inspect',**data,measurement_value='12.45',measurement_unit='mm',measurement_check='3').status_code==302
    evidence=json.loads(rows(app,'SELECT notes FROM inspections')[0][0])
    assert evidence['measurements']==[dict(check='Verify inspection',value='12.45',unit='mm')]
    assert evidence['details']==''
