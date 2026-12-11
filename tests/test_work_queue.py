import json
from test_workflow import app, sign_in, create_ticket
from productionrunner.database import connect
from productionrunner.work_queue import select


def test_queue_default_search_filters_and_tenant_boundary(app):
    c=app.test_client();sign_in(c,'planner')
    first=create_ticket(c,pn='FIRST').location.split('/')[-1]
    second=create_ticket(c,pn='SECOND').location.split('/')[-1]
    with connect(app.config['DATABASE']) as db:
        db.execute("UPDATE tickets SET created_at='2026-01-01T00:00:00Z' WHERE id=?",(first,))
        db.execute("UPDATE tickets SET created_at='2026-01-02T00:00:00Z' WHERE id=?",(second,))
        db.execute("INSERT INTO ticket_priorities(tenant_id,ticket_id,priority,hot_since) VALUES(1,?,1,'2026-01-01')",(first,))
    with connect(app.config['DATABASE']) as db:
        ids=lambda args:[t['id'] for t in select(db,1,args)['tickets']]
        assert ids({})==[second,first]
        assert ids({'sort':'oldest'})==[first,second]
        assert ids({'sort':'priority'})==[first,second]
        assert ids({'q':'first','priority':'hot','status':'ready'})==[first]
        assert ids({'q':'Test destination'})==[second,first]
        assert ids({'priority':'normal'})==[second]
        assert ids({'q':'no match'})==[]
        assert select(db,999,{})['tickets']==[]
        assert ids({'sort':'invalid','station':'999'})==[second,first]
    sign_in(c,'operator')
    page=c.get('/').data.decode()
    assert page.index('href="/tickets/'+second+'"')<page.index('href="/tickets/'+first+'"')
    assert 'Newest jobs first' in page and 'Station in job route' in page
    assert 'No jobs match these filters' in c.get('/?q=missing').data.decode()


def test_queue_station_and_date_sort(app):
    c=app.test_client();sign_in(c,'planner')
    a=create_ticket(c,pn='A').location.split('/')[-1]
    b=create_ticket(c,pn='B').location.split('/')[-1]
    with connect(app.config['DATABASE']) as db:
        station=db.execute("INSERT INTO stations(tenant_id,name) VALUES(1,'Laser')").lastrowid
        op=db.execute('SELECT id FROM operations WHERE ticket_id=? ORDER BY sequence',(a,)).fetchone()['id']
        db.execute('INSERT INTO operation_assignments(tenant_id,ticket_id,operation_id,station_id) VALUES(1,?,?,?)',(a,op,station))
    with connect(app.config['DATABASE']) as db:
        assert [t['id'] for t in select(db,1,{'station':str(station)})['tickets']]==[a]
        assert [t['id'] for t in select(db,1,{'sort':'part'})['tickets']]==[a,b]
