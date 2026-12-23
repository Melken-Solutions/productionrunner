import json
from test_workflow import app,rows,sign_in,create_ticket
from test_materials import setup
from test_intake import receive,decision,rv
from productionrunner.database import connect
from productionrunner.materials import ticket_material


def test_audited_material_revision_preserves_original_and_scopes_tenant(app):
    c,mid=setup(app,required_service='')
    rid=receive(c,material_id=mid).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    response=create_ticket(c,request_id=rid,request_version=rv(app,rid))
    assert response.status_code==302
    tid=response.location.split('/')[-1]
    with connect(app.config['DATABASE']) as db:
        before=ticket_material(db,1,tid)
        actor=db.execute("SELECT id FROM users WHERE username='planner'").fetchone()[0]
        after=dict(before,spec=dict(before['spec'],name='Corrected aluminum',metal='Aluminum',gauge='.032'))
        detail=dict(before=before,after=after,reason='Planner confirmed correction before work',executor='test')
        db.execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(1,?,?,'job_material_amended',?,'2026-12-15T00:00:00+00:00')",(tid,actor,json.dumps(detail)))
        assert ticket_material(db,1,tid)==after
        assert ticket_material(db,2,tid) is None
        assert json.loads(db.execute('SELECT spec FROM ticket_materials WHERE tenant_id=1 AND ticket_id=?',(tid,)).fetchone()[0])==before['spec']
    sign_in(c,'planner')
    assert b'Corrected aluminum' in c.get(response.location+'/traveler').data
