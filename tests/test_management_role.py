from test_workflow import app, sign_in, post, prepared, rows
from productionrunner.tenancy import validate_roles


def manager(app, roles='management', tenant='alpha'):
    result=app.test_cli_runner().invoke(args=['set-membership','viewer','--tenant',tenant,'--roles',roles])
    assert result.exit_code==0, result.output
    c=app.test_client(); c.get('/login')
    response=post(c,'/login',username='viewer',tenant=tenant,password='test-password-123')
    assert response.location.endswith('/management/results')
    return c


def test_management_navigation_reports_and_restricted_actions(app):
    c,path=prepared(app)
    c=manager(app)
    for url in ['/management/results','/management/results/data','/management/reports','/admin/reports/work','/admin/reports/quantity','/','/parts','/messages','/messages/new',path]:
        response=c.get(url)
        assert response.status_code==200,(url,response.status_code)
    for url in ['/management/results?format=csv','/admin/reports/work?format=csv','/admin/reports/quantity?format=csv']:
        assert c.get(url).mimetype=='text/csv'
    page=c.get('/management/results').data
    assert b'>Overview</a>' in page and b'>Jobs</a>' in page and b'>Reports</a>' in page
    assert b'>Organization Admin</a>' not in page and b'>Packing &amp; dispatch</a>' not in page
    for url in ['/admin','/admin/users','/admin/work']:
        assert c.get(url).status_code==403
    before=dict(rows(app,'SELECT * FROM tickets')[0])
    assert post(c,path+'/priority',action='hot',priority='1').status_code==403
    assert dict(rows(app,'SELECT * FROM tickets')[0])==before
    assert validate_roles('management,planner')=='management,planner'


def test_management_messages_preserve_job_and_tenant_boundaries(app):
    operator,path=prepared(app); sign_in(operator,'operator')
    response=post(operator,path+'/messages/new',category='Drawing question',note='')
    thread=response.location
    c=manager(app)
    assert c.get('/messages/unread').json['count']==1
    assert c.get(thread).status_code==200
    before=dict(rows(app,'SELECT * FROM tickets')[0])
    assert post(c,thread,version='1',action='reply',quick_reply='Checking now',note='').status_code==302
    assert dict(rows(app,'SELECT * FROM tickets')[0])==before
    assert post(c,thread,version='2',action='resolve').status_code==403
    runner=app.test_cli_runner()
    assert runner.invoke(args=['add-tenant','beta','--name','Beta']).exit_code==0
    other=manager(app,tenant='beta')
    assert other.get(thread).status_code==404
    assert other.get(path).status_code==404
    assert other.get('/management/results/data').json['totals']['produced']==0


def test_combined_management_planner_retains_planning(app):
    c,path=prepared(app)
    c=manager(app,roles='management,planner')
    assert c.get('/requests/new').status_code==200
    assert post(c,path+'/priority',action='hot',priority='1',version=str(rows(app,'SELECT version FROM tickets')[0][0])).status_code==302
