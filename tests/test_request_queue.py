from test_workflow import app,sign_in
from test_intake import receive,decision,rv,post
from productionrunner.database import connect
from productionrunner.request_queue import select


def test_request_filters_sort_and_view_persistence(app):
    c=app.test_client();sign_in(c,'planner')
    first=receive(c,pn='BRACKET-A',source='erp',source_reference='SO-100',required_date='2026-12-05').location.split('/')[-1]
    second=receive(c,pn='BRACKET-B',source='email',item_type='custom',required_date='2026-12-02').location.split('/')[-1]
    with connect(app.config['DATABASE']) as db:
        db.execute("UPDATE intake_requests SET created_at='2026-01-01' WHERE id=?",(first,))
        db.execute("UPDATE intake_requests SET created_at='2026-01-02' WHERE id=?",(second,))
    with connect(app.config['DATABASE']) as db:
        ids=lambda args:[r['id'] for r in select(db,1,'all',args)['entries']]
        assert ids({})==[second,first]
        assert ids({'sort':'oldest'})==[first,second]
        assert ids({'q':'so-100','source':'erp','item_type':'standard','status':'preparing'})==[first]
        assert ids({'sort':'required'})==[second,first]
        assert ids({'sort':'part'})==[first,second]
        assert ids({'q':'warehouse b'})==[second,first]
        assert not select(db,999,'all',{})['entries']
    sign_in(c,'operator')
    page=c.get('/requests?view=all&source=email&item_type=custom').data
    assert b'name="view" value="all"' in page
    assert b'BRACKET-B' in page and b'BRACKET-A' not in page
    assert b'Showing 1 of 2 requests' in page and b'view=all' in page
    assert b'No requests match' in c.get('/requests?view=all&q=missing').data
    assert c.get('/requests?view=invalid').status_code==400


def test_request_all_includes_cancelled_and_open_excludes(app):
    c=app.test_client();sign_in(c,'planner')
    rid=receive(c).location.split('/')[-1]
    assert decision(app,c,rid,action='cancel').status_code==302
    assert b'Showing 0 of 0 requests' in c.get('/requests').data
    page=c.get('/requests?view=all&status=cancelled').data
    assert b'Showing 1 of 1 requests' in page and rid.encode() in page
