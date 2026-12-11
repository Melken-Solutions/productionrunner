import json
from test_workflow import app,post,rows,sign_in


def test_neutral_setup_does_not_install_customer_rules(app):
    c=app.test_client();sign_in(c,'admin')
    page=c.get('/admin/shop-setup').data
    assert b'General manufacturing' in page and b'will be added' in page
    assert b'Laser 1' not in page
    assert post(c,'/admin/shop-setup',profile='general',starter_version='general-v1',groups=['stations'],reason='Configure mixed shop',confirm='yes').status_code==302
    assert {r['name'] for r in rows(app,'SELECT name FROM stations')}=={'Production','Assembly','Inspection','Packing'}
    for table in ('materials','shipping_rules','tickets','intake_requests'):
        assert not rows(app,'SELECT * FROM '+table)
    assert post(c,'/admin/shop-setup',profile='sheet-metal',starter_version='sheet-metal-v2',groups=['materials'],reason='Optional catalog',confirm='yes').status_code==302
    assert all(not r['required_service'] for r in rows(app,'SELECT * FROM materials'))
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Other shop']);runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin'])
    sign_in(c,'admin',tenant='beta')
    assert b'No materials are preselected' in c.get('/admin/shop-setup').data
    assert post(c,'/admin/shop-setup',profile='general',starter_version='general-v1',groups=['stations'],reason='Configure other shop',confirm='yes').status_code==302
    assert len(rows(app,'SELECT * FROM stations WHERE tenant_id=1'))==4
    assert not rows(app,'SELECT * FROM materials WHERE tenant_id=2')


def test_nonmetal_material_without_gauge_or_finish(app):
    c=app.test_client();sign_in(c,'admin')
    assert post(c,'/admin/materials/choices',field='metal',value='Polymer',reason='Approved material family').status_code==302
    assert post(c,'/admin/materials',name='',metal='Polymer',gauge='',finish='',reason='Purchased component stock',_provision_choices=False).status_code==302
    material=rows(app,'SELECT * FROM materials')[0]
    assert material['metal']=='Polymer' and material['gauge']=='' and material['finish']==''


def test_carrier_neutral_parcel_handoff(app):
    from test_shipping import setup,box,action,upload,depart
    c,tid=setup(app);sign_in(c,'planner')
    assert post(c,f'/tickets/{tid}/shipping',destination_id='1',purpose='order',method='parcel',label_owner='planner',reason='Any parcel carrier').status_code==302
    sign_in(c,'operator');bid=box(app,c,tid)
    assert post(c,'/shipping',box_id=str(bid)).status_code==302
    assert rows(app,'SELECT method FROM shipping_loads')[0][0]=='parcel'
    assert action(app,c,1,'request').status_code==302
    sign_in(c,'planner');assert upload(app,c,1).status_code==302
    assert rows(app,'SELECT carrier FROM shipping_loads')[0][0]=='Carrier test'
    sign_in(c,'operator');assert depart(app,c,1).status_code==302



def test_sheet_metal_profile_preserves_existing_customer_coating(app):
    from productionrunner.database import connect
    c=app.test_client();sign_in(c,'admin')
    data=dict(profile='sheet-metal',starter_version='sheet-metal-v2',groups=['materials'],reason='Explicit preset',confirm='yes')
    assert post(c,'/admin/shop-setup',**data).status_code==302
    with connect(app.config['DATABASE']) as db:
        db.execute("UPDATE materials SET required_service='Clear coating' WHERE metal='Brass'");db.commit()
    assert post(c,'/admin/shop-setup',**data).status_code==302
    assert all(r[0]=='Clear coating' for r in rows(app,"SELECT required_service FROM materials WHERE metal='Brass'"))
    assert post(c,'/admin/shop-setup',**(data|dict(starter_version='sheet-metal-v1'))).status_code==409


def test_sqlite_shipping_upgrade_preserves_existing_manifest(app):
    import sqlite3,pytest
    from productionrunner.database import is_postgres
    from productionrunner.tenancy import migrate_shipping_methods
    from test_shipping import setup,box
    if is_postgres(app.config['DATABASE']):pytest.skip('SQLite migration only')
    c,tid=setup(app);bid=box(app,c,tid)
    assert post(c,'/shipping',box_id=str(bid)).status_code==302
    tables=('shipping_rules','shipping_plans','shipping_loads')
    with sqlite3.connect(app.config['DATABASE']) as db:
        expected={t:db.execute('SELECT * FROM '+t).fetchall() for t in tables}
        db.execute('PRAGMA legacy_alter_table=ON')
        for t in tables:
            definition=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()[0]
            objects=[r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('trigger','index') AND sql IS NOT NULL",(t,))]
            db.execute(definition.replace(t,t+'_old',1).replace("method IN ('parcel','fedex','ltl')","method IN ('fedex','ltl')"))
            db.execute(f'INSERT INTO {t}_old SELECT * FROM {t}')
            db.execute('DROP TABLE '+t);db.execute(f'ALTER TABLE {t}_old RENAME TO {t}')
            for sql in objects:db.execute(sql)
        db.execute("UPDATE sqlite_sequence SET seq=99 WHERE name='shipping_loads'");db.commit()
        migrate_shipping_methods(db)
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute("SELECT seq FROM sqlite_sequence WHERE name='shipping_loads'").fetchone()[0]==99
        for t in tables:assert db.execute('SELECT * FROM '+t).fetchall()==expected[t]
    sign_in(c,'admin')
    assert post(c,'/admin/shipping',action='rule',source='email',purpose='order',method='parcel',label_owner='planner',reason='Generic carrier').status_code==302
    assert c.get('/shipping/1').status_code==200
