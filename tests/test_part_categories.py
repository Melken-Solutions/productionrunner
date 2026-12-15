from test_workflow import app,post,rows,sign_in
from test_parts import add_part
from productionrunner.database import connect
from productionrunner.part_categories import state


def current(app,tenant=1):
    with connect(app.config['DATABASE']) as conn:return state(conn,tenant)


def category(app,c,name,parent='',**extra):
    response=post(c,'/admin/part-categories',name=name,parent=parent,version=str(current(app)['version']),**extra)
    assert response.status_code==302,response.data
    return next(v['id'] for v in current(app)['categories'].values() if v['name']==name and v['parent']==parent)


def test_category_filter_bulk_move_and_revision_inheritance(app):
    c=app.test_client();sign_in(c,'admin')
    root=category(app,c,'Strikes');bent=category(app,c,'Bent',root)
    p1=add_part(c,pn='STRIKE',revision='A').location.split('/')[-1]
    p2=add_part(c,pn='STRIKE',revision='B').location.split('/')[-1]
    other=add_part(c,pn='PLATE').location.split('/')[-1]
    version=current(app)['version']
    assert post(c,'/parts/categories/assign',part_id=[p1],category=bent,version=str(version)).status_code==302
    assert post(c,'/parts/categories/assign',part_id=[p2],category='',version=str(version)).status_code==409
    page=c.get('/parts?category='+root).data
    assert p1.encode() in page and p2.encode() in page and other.encode() not in page
    assert b'Strikes / Bent' in page
    assert c.get('/parts?category='+root+'&q=PLATE').status_code==200
    assert b'No matching part revisions' in c.get('/parts?category='+bent+'&part_type=custom').data
    new=add_part(c,pn='STRIKE',revision='C').location.split('/')[-1]
    assert new.encode() in c.get('/parts?category='+bent).data
    assert new.encode() not in c.get('/parts?category=uncategorized').data
    assert post(c,'/admin/part-categories',category_id=bent,action='remove',version=str(current(app)['version'])).status_code==409
    assert post(c,'/parts/categories/assign',part_id=[p1,p2],category='',version=str(current(app)['version'])).status_code==302
    assert post(c,'/admin/part-categories',category_id=bent,action='remove',version=str(current(app)['version'])).status_code==302
    assert c.get('/parts?category='+bent).status_code==400


def test_category_tree_permissions_and_tenant_boundaries(app):
    c=app.test_client();sign_in(c,'admin');root=category(app,c,'Strikes');leaf=category(app,c,'Bent',root)
    assert post(c,'/admin/part-categories',category_id=root,name='Strikes',parent=leaf,version=str(current(app)['version'])).status_code==400
    assert post(c,'/admin/part-categories',name='strikes',version=str(current(app)['version'])).status_code==409
    pid=add_part(c).location.split('/')[-1]
    sign_in(c,'operator');assert c.get('/admin/part-categories').status_code==403
    assert post(c,'/parts/categories/assign',part_id=[pid],category=root,version=str(current(app)['version'])).status_code==403
    assert c.get('/parts?category='+root).status_code==200
    assert b'category-move' not in c.get('/parts').data
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','admin','--tenant','beta','--roles','admin,planner'])
    sign_in(c,'admin','beta')
    assert c.get('/parts?category='+root).status_code==400
    assert c.get('/admin/part-categories?edit='+root).status_code==404
    assert post(c,'/parts/categories/assign',part_id=[pid],category='',version='0').status_code==400
    assert post(c,'/admin/part-categories',name='Other',parent=root,version='0').status_code==400


def test_new_part_category_and_rename_preserves_assignment(app):
    c=app.test_client();sign_in(c,'admin');cat=category(app,c,'Plates')
    result=post(c,'/parts/new',pn='NEW',revision='A',description='Plate',drawing_url='https://example.com/new.pdf',category=cat)
    assert result.status_code==302
    pid=result.location.split('/')[-1]
    assert current(app)['assignments']['NEW']==cat
    assert post(c,'/parts/new',pn='BAD',revision='A',drawing_url='https://example.com/bad.pdf',category='foreign').status_code==400
    assert not rows(app,"SELECT id FROM part_revisions WHERE pn='BAD'")
    response=post(c,f'/parts/{pid}/manage',action='edit',pn='RENAMED',revision='A',description='Plate',reason='Correct PN',version='0')
    assert response.status_code==302,response.data
    assert current(app)['assignments']['RENAMED']==cat
