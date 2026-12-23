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


def test_atomic_release_recovers_lost_response_and_works_without_javascript(app):
    from test_request_job_plan import setup,payload
    from test_intake import receive
    from test_workflow import rows
    c,plan=setup(app)
    ids=[receive(c,**payload(plan)).location.split('/')[-1] for _ in range(2)]
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/release.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,reviews=[f'/requests/{rid}/release-review' for rid in ids])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert len(rows(app,'SELECT * FROM tickets'))==2
        assert len(rows(app,"SELECT * FROM events WHERE action='ticket_released'"))==2
        assert all(r[0]==1 for r in rows(app,'SELECT released FROM ticket_dispatch'))
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_job_workspace_tablet_action_under_csp(app):
    from test_lots import setup
    from test_workflow import rows
    c,tid,units,ops=setup(app,total=100)
    station=rows(app,'SELECT station_id FROM operation_assignments ORDER BY operation_id')[0][0]
    sign_in(c,'operator');c.get('/shop-floor?station='+str(station))
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/workspace.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,job=f'/tickets/{tid}',work='/work/'+units[0]['id'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_touch_completion_receipt_and_next_station_job(app):
    from test_lots import setup
    from test_work_tracking import act
    from test_workflow import rows
    c,tid,units,ops=setup(app,total=100)
    sign_in(c,'operator');code=units[0]['id']
    assert act(app,c,code,'start').status_code==302
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/completion.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,work='/work/'+code,receipt=f'/work/{code}/completed/{ops[0]["id"]}',next='/work/'+units[1]['id'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert len(rows(app,'SELECT * FROM unit_completions'))==1
        assert len(rows(app,'SELECT * FROM work_sessions'))==1
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_inspection_checks_preserve_failures_and_show_saved_outcome(app):
    from test_inspection_policy import waiting,enable
    from test_workflow import rows
    c,tid=waiting(app);enable(app,c)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/inspection.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,path='/inspection/'+tid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert len(rows(app,'SELECT * FROM inspections'))==1
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_tablet_partial_pack_and_departure_receipts(app):
    from test_fulfillment import accepted
    from test_workflow import rows
    c,tid=accepted(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/packing.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,tid=tid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert [(r['kind'],r['quantity']) for r in rows(app,'SELECT * FROM fulfillment_records ORDER BY id')]==[('pack',1),('depart',1)]
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_custom_part_badge_on_operator_and_tv(app):
    from test_parts import add_part
    from test_workflow import create_ticket
    c=app.test_client();sign_in(c,'planner')
    pid=add_part(c).location.split('/')[-1]
    tid=create_ticket(c,part_revision_id=pid).location.split('/')[-1]
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/classification.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,pid=pid,tid=tid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_operator_can_start_pause_resume_and_stop_from_shop_queue(app):
    from test_work_tracking import setup
    from test_workflow import rows
    c,tid,code,ops=setup(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/work_controls.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,code=code)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert [r[0] for r in rows(app,'SELECT action FROM work_events ORDER BY id')]==['start','pause','resume','stop']
        assert not rows(app,'SELECT * FROM operations WHERE completed_by IS NOT NULL')
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


@pytest.mark.parametrize('existing_plan',[False,True])
def test_pack_together_creation_and_floor_notice_on_tablet(app,existing_plan):
    from test_pack_groups import setup_missing_plans,setup_group
    c,a,b,data=(setup_group if existing_plan else setup_missing_plans)(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/pack_groups.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,a=a,b=b,existing_plan=existing_plan)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_bulk_hot_filtered_selection_and_request_queue(app):
    from test_priority import setup_queue
    c,ids=setup_queue(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/bulk_hot.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_group_pack_and_depart_in_two_actions_on_tablet(app):
    from test_group_fulfillment import ready_group
    from test_workflow import rows
    c,a,b,gid=ready_group(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/group_fulfillment.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,gid=gid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert len(rows(app,"SELECT * FROM fulfillment_records WHERE kind='pack'"))==2
        assert len(rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'"))==2
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_group_ready_manifest_departure_uses_one_tablet_action(app):
    from test_group_fulfillment import ready_group
    from test_shipping import box,action,upload
    from test_workflow import rows
    c,a,b,gid=ready_group(app)
    ba=box(app,c,a);bb=box(app,c,b)
    assert post(c,'/shipping',box_id=str(ba)).status_code==302
    assert action(app,c,1,'add',box_id=str(bb)).status_code==302
    assert action(app,c,1,'request').status_code==302
    sign_in(c,'planner');assert upload(app,c,1).status_code==302
    sign_in(c,'operator')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/group_fulfillment.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,gid=gid,manifest=True)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert len(rows(app,"SELECT * FROM fulfillment_records WHERE kind='depart'"))==2
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_tablet_drawing_viewer_zoom_pages_rotation_and_return(app):
    from test_parts import add_part
    from test_workflow import create_ticket
    # A real two-page vector PDF, unlike the header-only upload validation fixture.
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>']
    for content in (5,6):
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents {content} 0 R >>'.encode())
    for label in ('DOOR STRIKE - REV A','DETAIL - PAGE TWO'):
        stream=f'BT /F1 24 Tf 50 730 Td ({label}) Tj ET 50 300 400 300 re S 250 450 30 30 re S'.encode()
        objects.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream')
    objects.append(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
    pdf=b'%PDF-1.4\n';offsets=[]
    for i,obj in enumerate(objects,1):
        offsets.append(len(pdf));pdf+=str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
    offset=len(pdf)
    pdf+=b'xref\n0 8\n0000000000 65535 f \n'+b''.join(f'{p:010d} 00000 n \n'.encode() for p in offsets)
    pdf+=f'trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n{offset}\n%%EOF'.encode()
    c=app.test_client();sign_in(c,'planner')
    pid=add_part(c,data=pdf).location.split('/')[-1]
    tid=create_ticket(c,part_revision_id=pid).location.split('/')[-1]
    external=add_part(c,pn='EXTERNAL',link='https://example.com/drawing.pdf').location.split('/')[-1]
    sign_in(c,'operator')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/drawing_viewer.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,tid=tid,pid=pid,external=external)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_planner_selects_variant_and_applies_finishing_defaults(app):
    from test_part_variants import setup
    from test_workflow import rows
    c,pid,mid,data,v=setup(app,True)
    sign_in(c,'admin')
    assert post(c,f'/parts/{pid}/variants',**(data|dict(label='Mirror',outside_choice='',erp_pn='FIN-MIR'))).status_code==302
    plain=json.loads(rows(app,"SELECT detail FROM auth_events WHERE action='part_variant_saved' ORDER BY id DESC")[0][0])['id']
    sign_in(c,'planner')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/part_variants.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,pid=pid,material=mid,variant=v['id'],plain=plain)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        saved=json.loads(rows(app,"SELECT detail FROM intake_events WHERE action='part_variant_selected' ORDER BY id DESC")[0][0]);assert saved['label']=='Black'
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_reusable_finish_checkbox_assignment(app):
    from test_part_variants import setup
    from test_finish_profiles import profile
    from test_parts import add_part
    c,pid,mid,_,_=setup(app)
    p,_=profile(app,c)
    other=add_part(c,pn='OTHER').location.split('/')[-1]
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/finish_profiles.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,parts=[pid,other],material=mid,profile=p['id'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_preset_to_part_template_and_admin_ordering(app):
    from test_request_job_plan import setup
    from test_workflow import rows
    c,_=setup(app);sign_in(c,'admin')
    for name in ('Timesaver','Inspection','Bending'):
        assert post(c,'/admin/stations',name=name,reason='Preset browser fixture').status_code==302
    pid=rows(app,'SELECT id FROM part_revisions')[0][0]
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/build_presets.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,part=pid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        assert len(rows(app,'SELECT id FROM part_plan_templates'))==1
        assert not rows(app,'SELECT id FROM tickets')
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_metric_board_responsive_and_stale_state(app):
    c=app.test_client();sign_in(c,'admin')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/metric_board.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_stock_picker_selects_finish_on_tablet(app):
    from test_stock_finishes import order
    c,path,pid,data,v=order(app);sign_in(c,'operator')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/stock_finish.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,path=path,variant=v['id'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


@pytest.mark.parametrize('new_destination',[False,True])
def test_multi_part_stock_pick_list_on_tablet(app,new_destination):
    from test_stock_multi import setup
    c,parts,data=setup(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/stock_multi.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,parts=parts,newDestination=new_destination)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_outside_return_acceptance_without_typing_on_tablet(app):
    from test_outside_returns import returned
    c,path,op,rid=returned(app);sign_in(c,'inspector')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/outside_returns.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_packing_station_return_acceptance_on_tablet(app):
    from test_outside_returns import returned
    c,path,op,rid=returned(app);sign_in(c,'operator')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/outside_returns.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,station=True)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_stock_request_finish_selection_on_tablet(app):
    from test_part_variants import setup
    c,pid,mid,data,v=setup(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/stock_new_finish.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,part=pid,variant=v['id'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_shared_stock_request_finish_selection_on_tablet(app):
    from test_stock_shared_finishes import setup_shared
    c,pid,v=setup_shared(app);sign_in(c,'planner')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/stock_new_finish.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,part=pid,variant=v['id'],label=v['label'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_default_stock_finish_preselected_and_changeable_on_tablet(app):
    from test_stock_shared_finishes import setup_shared
    c,pid,v=setup_shared(app)
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=v['id']).status_code==302
    sign_in(c,'planner')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/stock_new_finish.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,part=pid,variant=v['id'],label=v['label'],default=True)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_outside_service_becomes_explicit_operation_on_tablet(app):
    from test_request_job_plan import setup
    c,plan=setup(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/outside_operation.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


@pytest.mark.parametrize('kind',['work','work-running','inspection','packing','outside','stock','stock-multi','group'])
def test_tablet_screen_audit(app,kind):
    if kind in {'work','work-running'}:
        from test_work_tracking import setup,act
        c,tid,code,ops=setup(app)
        if kind=='work-running':assert act(app,c,code,'start').status_code==302
        pages=[('today','/today'),('stations','/shop-floor?change_station=1'),('station-jobs','/shop-floor?station=1'),('work','/work/'+code),('messages','/messages'),('job-help',f'/tickets/{tid}/messages/new')]
        if kind=='work-running':pages=[('work-running','/work/'+code)]
        message=post(c,f'/tickets/{tid}/messages/new',category='Drawing question',note='')
        assert message.status_code==302
        pages.append(('conversation',message.location))
    elif kind=='group':
        from test_group_fulfillment import ready_group
        from test_shipping import box
        c,a,b,gid=ready_group(app)
        bid=box(app,c,a)
        assert post(c,'/shipping',box_id=str(bid)).status_code==302
        pages=[('pack-together',f'/pack-together/{gid}'),('manifest','/shipping/1'),('shipping-queue','/shipping')]
    elif kind=='stock-multi':
        from test_stock_multi import setup
        c,ids,data=setup(app)
        result=post(c,'/stock/new',**data);assert result.status_code==302
        sign_in(c,'operator')
        pages=[('stock-multi',result.location)]
    elif kind=='inspection':
        from test_inspection_policy import waiting,enable
        c,tid=waiting(app);enable(app,c)
        pages=[('inspection','/inspection/'+tid)]
    elif kind=='packing':
        from test_fulfillment import accepted,move
        c,tid=accepted(app)
        assert move(app,c,tid,'pack',quantity='1').status_code==302
        pages=[('packing','/packing/'+tid),('departure','/departure/'+tid),('labels',f'/tickets/{tid}/shipping')]
    elif kind=='outside':
        from test_outside_returns import returned
        c,path,op,rid=returned(app);sign_in(c,'operator')
        pages=[('outside-returns','/outside/returns'),('outside-review',path+'/outside')]
    else:
        from test_stock_finishes import order
        c,path,pid,data,v=order(app);sign_in(c,'operator')
        pages=[('stock-queue','/stock'),('stock-pick',path)]
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/tablet_audit.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,pages=pages,kind=kind)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_hot_notice_dismissal_persists_and_auto_hides_without_acknowledging(app):
    c=app.test_client();sign_in(c,'admin')
    for name in ('Laser 1','Packing'):
        assert post(c,'/admin/stations',name=name,reason='Browser fixture').status_code==302
    sign_in(c,'operator')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/hot_dismiss.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_shared_production_finish_default_and_vendor_step(app):
    from test_production_finishes import shared
    from test_part_variants import setup
    from test_workflow import rows
    c,pid,mid,v,_=shared(app,True)
    assert post(c,'/admin/finish-profiles/default',version='0',profile_id=v['id']).status_code==302
    assert post(c,f'/parts/{pid}/variants',label='Mirror',material_id=str(mid),version='0',active='1',reason='Approved mirror').status_code==302
    plain=json.loads(rows(app,"SELECT detail FROM auth_events WHERE action='part_variant_saved' ORDER BY id DESC")[0][0])['id']
    sign_in(c,'planner')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/part_variants.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,pid=pid,material=mid,variant=v['id'],plain=plain,shared=True,label=v['label'])),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
        saved=json.loads(rows(app,"SELECT detail FROM intake_events WHERE action='part_variant_selected' ORDER BY id DESC")[0][0])
        assert saved['label']==v['label'] and saved['selection_kind']=='production_finish_profile'
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_nondefault_finish_is_prominent_on_tv_and_traveler(app):
    from test_production_finishes import shared
    from test_part_variants import selected
    from test_intake import receive,decision,rv
    from test_workflow import create_ticket
    c,pid,mid,v,_=shared(app);sign_in(c,'planner')
    rid=receive(c,material_id=str(mid),**selected(v)).location.split('/')[-1]
    assert decision(app,c,rid).status_code==302
    tid=create_ticket(c,request_id=rid,request_version=rv(app,rid)).location.split('/')[-1]
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/finish_attention.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,tid=tid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_parts_category_browser_bulk_move_and_filters(app):
    from test_part_categories import category
    from test_parts import add_part
    c=app.test_client();sign_in(c,'admin')
    root=category(app,c,'Strikes');leaf=category(app,c,'Bent',root)
    add_part(c,pn='STRIKE',revision='A');add_part(c,pn='STRIKE',revision='B')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/part_categories.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value,category=leaf)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_management_results_filters_refresh_and_tablet(app):
    from test_lots import setup,accept
    c,tid,units,ops=setup(app,total=100,size=50)
    accept(app,c,units[0]['id'],ops)
    sign_in(c,'admin')
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/management_results.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_management_role_browser_navigation(app):
    from test_management_role import manager
    c=manager(app)
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/management_role.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',cookie=c.get_cookie('session').value)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()


def test_partial_fulfillment_tablet(app):
    from test_lots import setup,accept
    c,tid,units,ops=setup(app,total=100,size=100)
    accept(app,c,units[0]['id'],ops)
    sign_in(c,'planner');planner=c.get_cookie('session').value
    sign_in(c,'operator');operator=c.get_cookie('session').value
    server=make_server('127.0.0.1',0,app,threaded=True)
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        result=subprocess.run(['node','tests/browser/partial_fulfillment.cjs'],input=json.dumps(dict(base=f'http://127.0.0.1:{server.server_port}',planner=planner,operator=operator,tid=tid)),capture_output=True,text=True,timeout=90)
        assert result.returncode==0,result.stdout+result.stderr
    finally:
        server.shutdown();worker.join(timeout=5);server.server_close()
