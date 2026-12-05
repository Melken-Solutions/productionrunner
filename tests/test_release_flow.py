from test_workflow import app, post, rows, sign_in
from test_request_job_plan import setup, payload
from test_intake import receive, decision, convert, rv
from test_plan_templates import publish


def test_guided_review_and_existing_guards(app):
    c,plan=setup(app)
    r=receive(c,**payload(plan),next_action='release',save_template='yes')
    assert r.location.endswith('/release-review')
    assert b'name="save_template"' not in c.get(r.location).data
    rid=r.location.split('/')[2]
    page=c.get(r.location)
    assert page.status_code==200
    assert b'Approve &amp; release to floor' in page.data
    assert b'Complete these before release' not in page.data
    assert c.get(f'/requests/{rid}/release-state').json['status']=='preparing'
    assert decision(app,c,rid).status_code==302
    assert publish(app,c,rid).status_code==302
    assert convert(app,c,rid,tracking='lot',lot_size='1').status_code==302
    state=c.get(f'/requests/{rid}/release-state').json
    tid=state['ticket']['id']
    assert post(c,f'/tickets/{tid}/release',version=1,reason='Reviewed',plan_review='yes').status_code==302
    assert rows(app,'SELECT released FROM ticket_dispatch')[0][0]==1
    assert len(rows(app,'SELECT * FROM part_plan_templates'))==1
    assert c.get(f'/requests/{rid}/release-review').status_code==409


def test_incomplete_plan_and_role_scope(app):
    c,plan=setup(app);plan['steps'][0]['criteria']=''
    rid=receive(c,**payload(plan)).location.split('/')[-1]
    page=c.get(f'/requests/{rid}/release-review')
    assert page.status_code==200 and b'Complete these before release' in page.data
    assert b'<button disabled>' in page.data
    assert decision(app,c,rid).status_code==409
    sign_in(c,'operator')
    assert c.get(f'/requests/{rid}/release-review').status_code==403
    assert c.get(f'/requests/{rid}/release-state').status_code==403
    sign_in(c,'planner')
    assert c.get('/requests/not-this-org/release-state').status_code==404


def test_ship_together_defaults_to_one_batch_on_both_release_screens(app):
    c,plan=setup(app)
    rid=receive(c,quantity='580',delivery_mode='together',**payload(plan)).location.split('/')[-1]
    review=c.get(f'/requests/{rid}/release-review').data
    assert b'<option value="batch" selected>' in review
    assert b'One traveler will carry all 580 pieces. No automatic split.' in review
    assert b'value="50"' not in review
    assert decision(app,c,rid).status_code==302
    traditional=c.get('/tickets/new?request_id='+rid).data
    assert b'<option value="batch" selected>' in traditional
    response=convert(app,c,rid,tracking='batch',lot_size='50')
    assert response.status_code==302
    tid=response.location.split('/')[-1]
    assert rows(app,'SELECT quantity,tracking FROM tickets WHERE id=?',(tid,))[0]['quantity']==580
    assert not rows(app,'SELECT * FROM production_lots')
    assert not rows(app,'SELECT * FROM serial_units')
    assert post(c,f'/tickets/{tid}/release',version=1,plan_review='yes',reason='Reviewed').status_code==302


def test_explicit_lots_require_size_and_preserve_selected_quantities(app):
    c,plan=setup(app)
    rid=receive(c,quantity='580',delivery_mode='together',**payload(plan)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    for size in ('','bad','0','581'):
        assert convert(app,c,rid,tracking='lot',lot_size=size).status_code==400
        assert not rows(app,'SELECT * FROM tickets')
    assert convert(app,c,rid,tracking='lot',lot_size='200').status_code==302
    assert sorted(r['quantity'] for r in rows(app,'SELECT quantity FROM production_lots'))==[180,200,200]


def test_staged_release_requires_explicit_lot_quantity(app):
    from test_delivery_schedule import create_request
    c,plan,response=create_request(app)
    rid=response.location.split('/')[-1]
    page=c.get(f'/requests/{rid}/release-review').data
    assert b'<option value="batch" disabled>' in page
    assert b'<option value="lot" selected>' in page
    assert b'placeholder="Choose a run quantity"' in page
    assert decision(app,c,rid).status_code==302
    assert convert(app,c,rid,tracking='lot',lot_size='').status_code==400
    assert not rows(app,'SELECT * FROM tickets')
