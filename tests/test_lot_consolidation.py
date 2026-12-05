import pytest
from test_workflow import app,post,rows,sign_in
from test_lots import setup,tv,complete
from productionrunner.database import connect
from productionrunner.quantity_reports import records


def merge(app,c,tid,**kw):
    return post(c,f'/tickets/{tid}/consolidate-lots',**(dict(version=tv(app,tid),confirm='yes')|kw))


def test_unstarted_merge_preserves_identity_release_and_originals(app):
    c,tid,units,ops=setup(app,total=105)
    assert merge(app,c,tid).status_code==302
    assert len(rows(app,'SELECT * FROM serial_units'))==3
    assert not rows(app,'SELECT * FROM active_serial_units')
    assert len(rows(app,'SELECT * FROM production_lots'))==3
    assert rows(app,'SELECT released FROM ticket_dispatch')[0][0]==1
    assert rows(app,'SELECT quantity FROM tickets')[0][0]==105
    assert b'105 units' in c.get('/tickets/'+tid).data
    assert b'historical' in c.get('/tickets/'+tid).data
    for u in units:
        assert b'Historical lot traveler' in c.get('/units/'+u['id']).data
        sign_in(c,'operator')
        assert complete(app,c,u['id'],ops[0]).status_code==409
    sign_in(c,'planner');assert merge(app,c,tid).status_code==409
    assert not rows(app,'PRAGMA foreign_key_check')


def test_in_progress_merge_retains_counts_and_inspection_independence(app):
    c,tid,units,ops=setup(app,total=105)
    sign_in(c,'operator')
    for u in units:assert complete(app,c,u['id'],ops[0]).status_code==302
    before=[dict(x) for x in rows(app,'SELECT * FROM unit_completions')]
    sign_in(c,'planner');assert merge(app,c,tid).status_code==302
    assert [dict(x) for x in rows(app,'SELECT * FROM unit_completions')]==before
    with connect(app.config['DATABASE']) as conn:
        report=records(conn,1,'operations','2000-01-01','2100-01-01')
        assert sum(x['quantity'] for x in report)==105
        from productionrunner.fulfillment import progress
        ticket=conn.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone()
        assert progress(conn,1,ticket)['accepted']==0
        from productionrunner.tv_boards import board_data
        data=board_data(conn,1);assert len(data)==1 and data[0]['quantity']==105
        from productionrunner.work_tracking import contributed
        operator=conn.execute("SELECT id FROM users WHERE username='operator'").fetchone()[0]
        assert contributed(conn,1,tid,None,operator)
    sign_in(c,'operator')
    for op in ops[1:]:
        assert post(c,f'/tickets/{tid}/complete',version=tv(app,tid),operation_id=op['id'],confirm='yes').status_code==302
    assert post(c,f'/tickets/{tid}/inspect',version=tv(app,tid),result='pass',notes='Checked').status_code==403
    sign_in(c,'inspector')
    assert post(c,f'/tickets/{tid}/inspect',version=tv(app,tid),result='pass',notes='Checked').status_code==302
    with connect(app.config['DATABASE']) as conn:
        assert sum(x['quantity'] for x in records(conn,1,'accepted','2000-01-01','2100-01-01'))==105
        assert sum(x['quantity'] for x in records(conn,1,'operations','2000-01-01','2100-01-01'))==105*len(ops)


def test_merge_blocks_different_stages_stale_and_wrong_roles(app):
    c,tid,units,ops=setup(app,total=105)
    sign_in(c,'operator')
    assert merge(app,c,tid).status_code==403
    assert complete(app,c,units[0]['id'],ops[0]).status_code==302
    sign_in(c,'planner')
    assert merge(app,c,tid).status_code==409
    assert not rows(app,'SELECT * FROM lot_batch_sources')
    assert merge(app,c,tid,version='0').status_code==409
    assert merge(app,c,tid,confirm='').status_code==400
