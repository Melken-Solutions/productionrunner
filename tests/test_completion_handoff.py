import pytest
from test_workflow import app,sign_in,rows,post
from test_work_tracking import setup,act,finish


@pytest.mark.parametrize('serial',[False,True])
def test_saved_receipt_uses_recorded_completion_and_does_not_repeat_it(app,serial):
    c,tid,code,ops=setup(app,serial=serial)
    receipt=f'/work/{code}/completed/{ops[0]["id"]}'
    assert c.get(receipt).status_code==404
    assert act(app,c,code,'start').status_code==302
    r=finish(app,c,code,ops[0],shop_floor='1')
    assert r.location==receipt
    before=len(rows(app,'SELECT * FROM events'))
    for _ in range(2):
        page=c.get(receipt)
        assert page.status_code==200 and b'Completion recorded' in page.data
        assert b'data-next-station-task' in page.data
    assert len(rows(app,'SELECT * FROM events'))==before
    assert c.get(f'/work/{code}/completed/{ops[1]["id"]}').status_code==404
    sign_in(c,'admin');assert b'data-next-station-task' not in c.get(receipt).data
    runner=app.test_cli_runner()
    runner.invoke(args=['add-tenant','beta','--name','Beta'])
    runner.invoke(args=['set-membership','operator','--tenant','beta','--roles','operator'])
    sign_in(c,'operator',tenant='beta');assert c.get(receipt).status_code==404


def test_next_task_stays_at_finished_station(app):
    from test_lots import setup as lots_setup,complete
    c,tid,units,ops=lots_setup(app,total=100)
    sign_in(c,'operator')
    r=complete(app,c,units[0]['id'],ops[0],shop_floor='1')
    page=c.get(r.location)
    assert page.status_code==200
    assert ('href="/shop-floor/work/'+units[1]['id']+'"').encode() in page.data
    assert b'Next job at this station' in page.data
    assert b'Open next task' not in page.data
    assert not rows(app,'SELECT * FROM work_sessions') # opening never starts another job
