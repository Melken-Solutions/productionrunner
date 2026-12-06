import re
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_workflow import app,post,rows,sign_in
from test_request_job_plan import setup,payload
from test_intake import receive,decision
from productionrunner.database import connect


def review(c,rid):
    page=c.get(f'/requests/{rid}/release-review')
    assert page.status_code==200
    return re.search(rb'name="review_token" value="([^"]+)"',page.data).group(1).decode()


def release(c,rid,token,**extra):
    values=dict(review_token=token,release_confirm='yes',tracking='batch',lot_size='',serials='');values.update(extra)
    return post(c,f'/requests/{rid}/release',**values)


def test_atomic_release_and_replay_of_lost_response(app):
    c,plan=setup(app);rid=receive(c,**payload(plan)).location.split('/')[-1];token=review(c,rid)
    response=release(c,rid,token);assert response.status_code==302
    assert rows(app,'SELECT released FROM ticket_dispatch')[0][0]==1
    before=[dict(r) for r in rows(app,'SELECT * FROM events ORDER BY id')]
    assert release(c,rid,token).location==response.location
    assert len(rows(app,'SELECT * FROM tickets'))==1
    assert [dict(r) for r in rows(app,'SELECT * FROM events ORDER BY id')]==before
    assert len(rows(app,"SELECT * FROM intake_events WHERE action='guided_release_completed'"))==1
    assert release(c,rid,token,tracking='lot',lot_size='1').status_code==409


def test_concurrent_double_submit_creates_one_job(app):
    c,plan=setup(app);rid=receive(c,**payload(plan)).location.split('/')[-1];token=review(c,rid)
    other=app.test_client();sign_in(other,'planner')
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda client:release(client,rid,token),(c,other)))
    assert [r.status_code for r in responses]==[302,302]
    assert responses[0].location==responses[1].location
    assert len(rows(app,'SELECT * FROM tickets'))==1
    assert len(rows(app,"SELECT * FROM events WHERE action='ticket_released'"))==1


def test_failure_after_release_rolls_back_everything_and_can_retry(app,monkeypatch):
    c,plan=setup(app);rid=receive(c,**payload(plan)).location.split('/')[-1];token=review(c,rid)
    original=app.extensions['release_actions']['release']
    def fail(ticket,form,why):
        original(ticket,form,why)
        raise RuntimeError('Injected failure before final commit')
    with monkeypatch.context() as m:
        m.setitem(app.extensions['release_actions'],'release',fail)
        with pytest.raises(RuntimeError):release(c,rid,token)
    assert not rows(app,'SELECT * FROM tickets')
    assert not rows(app,'SELECT * FROM events')
    assert not rows(app,"SELECT * FROM intake_events WHERE action='documents_approved'")
    assert rows(app,'SELECT status FROM intake_requests')[0][0]=='preparing'
    assert release(c,rid,token).status_code==302


def test_review_changes_confirmation_permissions_and_csrf(app):
    c,plan=setup(app);rid=receive(c,**payload(plan)).location.split('/')[-1];token=review(c,rid)
    assert release(c,rid,token,release_confirm='').status_code==400
    assert release(c,rid,token+'bad').status_code==409
    assert c.post(f'/requests/{rid}/release',data=dict(review_token=token)).status_code==400
    with connect(app.config['DATABASE']) as db:
        db.execute("UPDATE stations SET name='Renamed station',version=version+1 WHERE id=?",(plan['steps'][0]['station_id'],))
    assert release(c,rid,token).status_code==409
    assert not rows(app,'SELECT * FROM tickets')
    sign_in(c,'operator');assert release(c,rid,token).status_code==403
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner'])
    sign_in(c,'planner',tenant='beta');assert release(c,rid,token).status_code==403


def test_ready_checks_shared_and_invalid_tracking_never_approves(app):
    c,plan=setup(app);rid=receive(c,**payload(plan)).location.split('/')[-1];token=review(c,rid)
    assert release(c,rid,token,tracking='lot',lot_size='').status_code==400
    assert rows(app,'SELECT status FROM intake_requests')[0][0]=='preparing'
    assert not rows(app,'SELECT * FROM tickets')
    plan['steps'][0]['criteria']=''
    rid2=receive(c,**payload(plan)).location.split('/')[-1];token2=review(c,rid2)
    page=c.get(f'/requests/{rid2}/release-review').data
    assert b'Complete these before release' in page
    assert release(c,rid2,token2).status_code==409
    assert decision(app,c,rid2).status_code==409


def test_erp_checks_and_snapshots_recorded_once(app):
    from test_erp import configure
    c,plan=setup(app);path=configure(app,c)
    rid=receive(c,source='erp',erp_present='yes',erp_path=path['id'],erp_production_order='PROD-123',**payload(plan)).location.split('/')[-1]
    token=review(c,rid);assert release(c,rid,token).status_code==302
    for action in ('erp_verified','erp_release_snapshot','ticket_released'):
        assert len(rows(app,'SELECT * FROM events WHERE action=?',(action,)))==1
    before=len(rows(app,'SELECT * FROM fulfillment_checks'))
    assert release(c,rid,token).status_code==302
    assert len(rows(app,'SELECT * FROM fulfillment_checks'))==before
    event=json.loads(rows(app,"SELECT detail FROM events WHERE action='erp_verified'")[0][0])
    assert event['values']['production_order']=='PROD-123'


@pytest.mark.parametrize('tracking,extra,units',[('batch',{},0),('serial',dict(serials='A\nB\nC'),3),('lot',dict(lot_size='2'),2)])
def test_tracking_choices_preserved(app,tracking,extra,units):
    c,plan=setup(app);rid=receive(c,quantity='3',**payload(plan)).location.split('/')[-1];token=review(c,rid)
    assert release(c,rid,token,tracking=tracking,**extra).status_code==302
    assert len(rows(app,'SELECT * FROM serial_units'))==units
    assert rows(app,'SELECT quantity FROM tickets')[0][0]==3


def test_expired_review_and_already_approved_request(app):
    from unittest.mock import patch
    import time
    c,plan=setup(app);rid=receive(c,**payload(plan)).location.split('/')[-1]
    from itsdangerous import URLSafeTimedSerializer
    signer=URLSafeTimedSerializer(app.config['SECRET_KEY'],salt='guided-release-v1')
    payload_data=signer.loads(review(c,rid))
    with patch('itsdangerous.timed.time.time',return_value=time.time()-7200):token=signer.dumps(payload_data)
    assert release(c,rid,token).status_code==409
    assert not rows(app,'SELECT * FROM tickets')
    assert decision(app,c,rid).status_code==302
    token=review(c,rid)
    assert release(c,rid,token).status_code==302
    assert len(rows(app,"SELECT * FROM intake_events WHERE action='documents_approved'"))==1


def test_erp_requirement_change_invalidates_review(app):
    from test_erp import configure
    c,plan=setup(app);path=configure(app,c)
    rid=receive(c,source='erp',erp_present='yes',erp_path=path['id'],erp_production_order='PROD-123',**payload(plan)).location.split('/')[-1]
    token=review(c,rid)
    configure(app,c,name='Additional ERP path')
    assert release(c,rid,token).status_code==409
    assert not rows(app,'SELECT * FROM tickets')
