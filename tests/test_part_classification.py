from test_workflow import app,post,sign_in,rows,create_ticket
from test_parts import planner,add_part
from productionrunner.database import connect
from productionrunner.part_classification import classification


def state(app,pid):
    with connect(app.config['DATABASE']) as db:return classification(db,1,pid)


def test_new_custom_edit_audit_filter_and_shop_display(app):
    c=planner(app)
    assert b'name="part_type"' in c.get('/parts/new').data
    r=post(c,'/parts/new',pn='CUSTOM-1',revision='0',description='One-off',drawing_url='https://example.com/drawing.pdf',part_type='custom')
    assert r.status_code==302;pid=r.location.split('/')[-1]
    assert state(app,pid)['value']=='custom'
    assert b'CUSTOM-1' in c.get('/parts?part_type=custom').data
    assert b'CUSTOM-1' not in c.get('/parts?part_type=standard').data
    t=create_ticket(c,part_revision_id=pid).location.split('/')[-1]
    assert b'Custom' in c.get('/packing/'+t).data
    assert c.get('/tv/data').json['rows'][0]['part_type']=='custom'
    old=state(app,pid)['version']
    assert post(c,f'/parts/{pid}/classification',part_type='standard',version=old).status_code==302
    assert post(c,f'/parts/{pid}/classification',part_type='custom',version=old).status_code==409
    assert b'Standard' in c.get('/packing/'+t).data
    assert [r[0] for r in rows(app,"SELECT action FROM part_events WHERE action LIKE 'part_type_%' ORDER BY id")]==['part_type_custom','part_type_standard']
    assert rows(app,'SELECT drawing_url FROM part_revisions')[0][0]=='https://example.com/drawing.pdf'


def test_classification_permissions_tenant_scope_and_validation(app):
    c=planner(app);pid=add_part(c).location.split('/')[-1]
    assert state(app,pid)['value']=='standard'
    version=state(app,pid)['version']
    assert post(c,f'/parts/{pid}/classification',part_type='other',version=version).status_code==400
    assert c.post(f'/parts/{pid}/classification',data=dict(part_type='custom',version=version)).status_code==400
    sign_in(c,'operator');assert post(c,f'/parts/{pid}/classification',part_type='custom',version=version).status_code==403
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner'])
    sign_in(c,'planner',tenant='beta');assert post(c,f'/parts/{pid}/classification',part_type='custom',version=version).status_code==404
    assert pid.encode() not in c.get('/parts?part_type=standard').data
