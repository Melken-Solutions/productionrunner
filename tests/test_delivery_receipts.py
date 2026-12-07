from test_workflow import app,post,rows,sign_in
from test_fulfillment import accepted,version
from test_packing_touch import fields


def test_partial_receipt_refresh_and_reversal(app):
    c,tid=accepted(app)
    r=post(c,f'/tickets/{tid}/delivery/pack',**fields(app,tid))
    assert r.status_code==302
    for _ in range(2):
        page=c.get(r.location)
        assert page.status_code==200 and b'1 pieces packed in this record' in page.data
        assert b'Pack remaining accepted pieces' in page.data
        assert b'aria-label="Job documents"' in page.data
    assert len(rows(app,'SELECT * FROM fulfillment_records'))==1
    sign_in(c,'planner')
    assert post(c,r.location+'/reverse',version=version(app,tid),confirm='yes',reason='Incorrect recording').status_code==302
    page=c.get(r.location)
    assert b'Record reversed' in page.data and b'Review physical departure' not in page.data
    assert c.get(r.location+'999').status_code==404
    runner=app.test_cli_runner();runner.invoke(args=['add-tenant','beta','--name','Beta']);runner.invoke(args=['set-membership','planner','--tenant','beta','--roles','planner'])
    sign_in(c,'planner',tenant='beta');assert c.get(r.location).status_code==404


def test_lot_receipt_records_selected_quantity_only(app):
    from test_lots import setup,accept
    c,tid,units,ops=setup(app,total=100)
    accept(app,c,units[0]['id'],ops);sign_in(c,'operator')
    data=fields(app,tid)|dict(unit_id=[units[0]['id']])
    r=post(c,f'/tickets/{tid}/delivery/pack',**data)
    assert r.status_code==302
    assert b'50 pieces packed in this record' in c.get(r.location).data
    assert rows(app,'SELECT quantity FROM fulfillment_records')[0][0]==50
