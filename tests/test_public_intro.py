from test_workflow import app,sign_in,post


def test_new_visitor_and_explicit_intro(app):
    c=app.test_client()
    page=c.get('/')
    assert page.status_code==200 and b'Request a demo' in page.data
    assert b'href="/login"' in page.data and b'public-intro.js' in page.data
    assert c.get_cookie('pr_returning') is None
    page=c.get('/about-productionrunner')
    assert page.status_code==200 and b'public-intro.js' not in page.data


def test_returning_login_logout_and_expired_session(app):
    c=app.test_client();page=c.get('/login')
    assert b'sign-in-form' in page.data and b'Request a demo' not in page.data
    cookie=c.get_cookie('pr_returning')
    assert cookie.value=='1' and cookie.http_only and cookie.same_site=='Lax'
    assert c.get('/').location=='/login'
    sign_in(c,'planner')
    page=c.get('/')
    assert page.status_code==200 and b'Work queue' in page.data and b'Request a demo' not in page.data
    assert post(c,'/logout').location=='/login'
    assert c.get('/').location=='/login'
    sign_in(c,'operator');c.delete_cookie('session')
    assert c.get('/').location=='/login'
    assert c.get('/about-productionrunner').status_code==200


def test_preference_is_not_authorization_and_old_links_still_require_login(app):
    c=app.test_client();c.set_cookie('pr_returning','1')
    for path in ('/','/admin','/tickets/JR-20261216001','/tv'):
        response=c.get(path)
        assert response.status_code==302 and response.location=='/login'
    c=app.test_client()
    assert c.get('/?sort=newest').location=='/login'
    app.config['SESSION_COOKIE_SECURE']=True
    assert 'Secure;' in c.get('/login').headers.get('Set-Cookie','')
