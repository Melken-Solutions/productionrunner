"""Real HTTP/browser checks: response security headers must not be stripped."""
import json
import os
import subprocess
from threading import Thread
import pytest
from werkzeug.serving import make_server
from test_workflow import app,post,sign_in

pytestmark=pytest.mark.skipif(os.environ.get('PR_BROWSER_TESTS')!='1',reason='Opt-in browser suite; run in browser CI job')


def test_live_conversation_and_admin_navigation_under_csp(app):
    c=app.test_client();sign_in(c,'admin')
    assert post(c,'/admin/stations',name='Assembly',reason='Browser fixture').status_code==302
    r=post(c,'/messages/new',station='1',snippet_id='builtin:status-update');assert r.status_code==302
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/foundation.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,conversation=r.location)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()
