import json
from test_workflow import app,post,rows,sign_in
from test_request_job_plan import setup,payload


def test_catalog_plan_without_any_production_request(app):
    c,plan=setup(app)
    part=rows(app,'SELECT id FROM part_revisions')[0][0]
    path=f'/parts/{part}/build-template'
    page=c.get(path);assert page.status_code==200
    assert b'No production order' in page.data
    assert b'name="quantity"' not in page.data and b'name="outside_due_date"' not in page.data
    assert post(c,path,**payload(plan),template_version='0',confirm='yes').status_code==302
    saved=rows(app,'SELECT * FROM part_plan_templates')[0]
    assert saved['source_request_id'] is None
    assert not rows(app,'SELECT * FROM intake_requests') and not rows(app,'SELECT * FROM tickets')
    assert c.get(f'/parts/{part}/plan-template').json['template']['plan']==plan
    assert b'Created in Parts &amp; drawings' in c.get(f'/parts/{part}/plan-templates').data
    assert post(c,path,**payload(plan),template_version='0',confirm='yes').status_code==409
    assert b'name="save_template"' not in c.get('/requests/new').data
    sign_in(c,'operator');assert c.get(path).status_code==403


def test_add_part_continues_to_catalog_editor(app):
    c=app.test_client();sign_in(c,'planner')
    response=post(c,'/parts/new',pn='NEW-1',revision='A',drawing_url='https://example.com/a.pdf',next_action='build_template')
    assert response.status_code==302 and response.location.endswith('/build-template')
    assert c.get(response.location).status_code==200
    assert not rows(app,'SELECT * FROM intake_requests')


def test_sqlite_migration_preserves_history_and_immutability(app):
    import sqlite3,pytest
    from productionrunner.database import is_postgres
    from productionrunner.tenancy import migrate_template_source
    from test_plan_templates import approved,publish
    if is_postgres(app.config['DATABASE']):pytest.skip('SQLite rebuild only')
    c,plan,rid,part=approved(app);assert publish(app,c,rid).status_code==302
    with sqlite3.connect(app.config['DATABASE']) as db:
        definition=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='part_plan_templates'").fetchone()[0]
        objects=[r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE tbl_name='part_plan_templates' AND type IN ('trigger','index') AND sql IS NOT NULL")]
        db.execute(definition.replace('part_plan_templates','old_templates',1).replace('source_request_id TEXT,','source_request_id TEXT NOT NULL,'))
        db.execute('INSERT INTO old_templates SELECT id,tenant_id,part_id,revision,status,data,?,actor_id,reason,created_at FROM part_plan_templates',(rid,))
        db.execute('PRAGMA legacy_alter_table=ON')
        db.execute('DROP TABLE part_plan_templates');db.execute('ALTER TABLE old_templates RENAME TO part_plan_templates')
        for sql in objects:db.execute(sql)
        db.commit()
        migrate_template_source(db)
        assert db.execute('SELECT source_request_id FROM part_plan_templates').fetchone()[0]==rid
        assert next(r for r in db.execute('PRAGMA table_info(part_plan_templates)') if r[1]=='source_request_id')[3]==0
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        with pytest.raises(sqlite3.IntegrityError):db.execute("UPDATE part_plan_templates SET reason='rewrite'")
    assert publish(app,c,rid,1).status_code==302
    assert rows(app,'SELECT source_request_id FROM part_plan_templates ORDER BY id DESC')[0][0] is None
