from test_workflow import app,rows,sign_in,post
from test_outside_returns import returned,review
from productionrunner.database import connect
from productionrunner.station_queue import travelers,board_rows


def test_returns_appear_only_at_configured_packing_station_and_clear_on_acceptance(app):
    c,path,op,rid=returned(app)
    tid=path.split('/')[-1]
    with connect(app.config['DATABASE']) as conn:
        conn.execute("UPDATE stations SET name='Dispatch bench' WHERE tenant_id=1 AND id=1")
        other=conn.execute("INSERT INTO stations(tenant_id,name) VALUES(1,'Laser')").lastrowid
        station=travelers(conn,1,1)
        returns=[r for r in station if r['stage']=='outside_return']
        assert len(returns)==1 and returns[0]['quantity']==2 and returns[0]['status']=='inspection'
        assert returns[0]['receipt_id']==int(rid)
        assert not [r for r in travelers(conn,1,other) if r['stage']=='outside_return']
        assert not travelers(conn,2,1)
        tv=board_rows(returns)
        assert tv[0]['inspection']==2 and tv[0]['accepted']==0 and tv[0]['ready']==0
    sign_in(c,'operator')
    page=c.get('/shop-floor?station=1').data
    assert b'Outside returns' in page and b'Review &amp; approve return' in page
    assert ('#return-'+rid).encode() in page
    assert b'Outside returns' in c.get('/today').data
    feed=c.get('/tv/data?station=1').get_json()
    assert any('Outside return' in r['operation'] and r['inspection']==2 for r in feed['rows'])
    sign_in(c,'inspector');assert review(app,c,path,op,rid).status_code==302
    with connect(app.config['DATABASE']) as conn:
        assert not [r for r in travelers(conn,1,1) if r['stage']=='outside_return']
    assert not rows(app,'SELECT * FROM fulfillment_records')


def test_held_returns_stay_at_packing_and_receiver_cannot_self_approve(app):
    c,path,op,rid=returned(app)
    sign_in(c,'inspector');assert review(app,c,path,op,rid,result='fail',return_check='finish').status_code==302
    with connect(app.config['DATABASE']) as conn:
        entries=[r for r in travelers(conn,1,1) if r['stage']=='outside_return']
        assert len(entries)==1 and entries[0]['status']=='held'
        assert board_rows(entries)[0]['held']==2
    sign_in(c,'admin')
    page=c.get('/shop-floor?station=1').data
    assert b'Open returned parts' in page and b'authorized independent inspector' in page
    assert review(app,c,path,op,rid).status_code==403


def test_partial_serial_receipts_count_pieces_once_on_packing_board(app):
    from test_outside_processing import ready,act,last
    c,path,ops=ready(app,True)
    assert act(app,c,path,ops[0],'send',serials='S1\nS2').status_code==302
    assert act(app,c,path,ops[0],'receive',shipment_id=last(app,'send'),serials='S1').status_code==302
    with connect(app.config['DATABASE']) as conn:
        returns=[r for r in travelers(conn,1,1) if r['stage']=='outside_return']
        assert len(returns)==1 and returns[0]['quantity']==1
        assert board_rows(returns)[0]['inspection']==1
