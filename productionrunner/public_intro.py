"""A public introduction with a non-authenticating returning-browser preference."""
from flask import g,request,render_template


def register(app):
    @app.get('/about-productionrunner')
    def product_intro():
        return render_template('public_intro.html',recognize_returning=False)

    @app.after_request
    def remember_sign_in_browser(response):
        # One boolean only. Never stores an account, credential or session token,
        # and is never consulted by authentication or authorization.
        if (request.endpoint!='static' and response.status_code<400
            and (request.endpoint in {'login','developer_login'} or getattr(g,'user',None) or getattr(g,'developer',None))
            and request.cookies.get('pr_returning')!='1'):
            response.set_cookie('pr_returning','1',max_age=365*24*60*60,
                                secure=app.config['SESSION_COOKIE_SECURE'],httponly=True,samesite='Lax')
        return response
