"""Read-only tenant TV boards. Counts follow each unit's next incomplete operation."""
from collections import defaultdict
from flask import abort,g,jsonify,render_template,request,redirect,url_for
from .dispatch import released
from .fulfillment import progress_many
from .outside_processing import step as outside_step, status as outside_status


def board_data(conn,tenant_id,station_id=None,*,stock_station=None):
    if station_id is not None:
        from .station_queue import travelers,board_rows
        rows=board_rows(travelers(conn,tenant_id,station_id))
        from .stock_orders import info as stock_info
        for row in board_data(conn,tenant_id,stock_station=station_id):
            stock=stock_info(conn,tenant_id,row['ticket_id'])
            if stock and stock.get('station_id')==station_id:rows.append(row)
        return rows
    tickets=conn.execute("SELECT t.*,p.priority AS hot_priority FROM tickets t LEFT JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id WHERE t.tenant_id=? AND NOT EXISTS(SELECT 1 FROM ticket_cancellations c WHERE c.tenant_id=t.tenant_id AND c.ticket_id=t.id) ORDER BY p.priority IS NULL,p.priority,p.hot_since,CASE WHEN p.priority IS NOT NULL THEN t.id END,t.created_at DESC,t.id",(tenant_id,)).fetchall()
    if stock_station is not None:
        import json
        stock_ids={r['ticket_id'] for r in conn.execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND action='stock_order_created'",(tenant_id,)) if json.loads(r['detail']).get('station_id')==stock_station}
        tickets=[t for t in tickets if t['id'] in stock_ids]
        if not tickets:return []
    deliveries=progress_many(conn,tenant_id,tickets)
    tickets=[t for t in tickets if not deliveries[t['id']]['closed']]
    if not tickets:return []
    from .production_calendar import ordered
    tickets=ordered(conn,tenant_id,tickets)
    from .production_calendar import assignments
    planned=assignments(conn,tenant_id)
    dates={r['ticket_id']:r['required_date'] for r in conn.execute('SELECT ticket_id,required_date FROM intake_requests WHERE tenant_id=? AND ticket_id IS NOT NULL',(tenant_id,))}
    operations=defaultdict(list)
    for op in conn.execute('SELECT o.*,a.station_id,s.name AS station_name,u.username AS assigned_operator FROM operations o LEFT JOIN operation_assignments a ON a.tenant_id=o.tenant_id AND a.operation_id=o.id LEFT JOIN stations s ON s.tenant_id=a.tenant_id AND s.id=a.station_id LEFT JOIN users u ON u.id=a.operator_id WHERE o.tenant_id=? ORDER BY o.sequence',(tenant_id,)):
        operations[op['ticket_id']].append(op)
    units=defaultdict(list)
    for unit in conn.execute('SELECT * FROM active_serial_units WHERE tenant_id=?',(tenant_id,)):
        units[unit['ticket_id']].append(unit)
    completions=defaultdict(set)
    for done in conn.execute('SELECT unit_id,operation_id FROM unit_completions WHERE tenant_id=?',(tenant_id,)):
        completions[done['unit_id']].add(done['operation_id'])
    dispatch={r['ticket_id']:r['released'] for r in conn.execute('SELECT * FROM ticket_dispatch WHERE tenant_id=?',(tenant_id,))}
    output=[]
    for ticket in tickets:
        from .job_plan import current as current_plan, first_piece_passed
        plan=current_plan(conn,tenant_id,ticket['id'])
        delivery=deliveries[ticket['id']]
        if delivery['closed']:continue
        from .stock_orders import info as stock_info
        stock=stock_info(conn,tenant_id,ticket['id'])
        ops=operations[ticket['id']]
        is_released=dispatch.get(ticket['id'],1)
        targets=units[ticket['id']] or [dict(id=None,state=ticket['state'])]
        per_op={op['id']:defaultdict(int) for op in ops}
        stages=defaultdict(int);floor_replacements={};held=0;ready=0;inspection=0;accepted=0;final_held=0
        for target in targets:
            from .lots import info,quantity as lot_quantity
            lot=info(conn,tenant_id,target['id']) if target['id'] else None
            if lot and lot['scrapped']:continue
            amount=lot_quantity(conn,tenant_id,target['id']) if target['id'] else ticket['quantity']
            if target['state']=='accepted':
                accepted+=amount;continue
            pending=[op for op in ops if (op['id'] not in completions[target['id']] if target['id'] else op['completed_by'] is None)]
            current=pending[0] if pending else None
            piece_pending=bool(current and not first_piece_passed(conn,tenant_id,ticket['id'],current['id']))
            if target['state']=='held':
                held+=amount
                # An inspection hold stays attributed to the final production station until disposition.
                focus=current or (ops[-1] if ops else None)
                if plan and not current:final_held+=amount
                elif focus: per_op[focus['id']]['held']+=amount
                stages['HOLD · '+((focus['station_name'] or 'Unassigned') if focus else 'No route')]+=amount
            elif not is_released:
                stages['Awaiting planner release']+=amount
            elif current and outside_step(conn,tenant_id,current['id']):
                from .outside_processing import ledger
                moves=ledger(conn,tenant_id,current['id'])
                label=outside_status(conn,tenant_id,current['id'],target['id'],moves=moves)
                stages[label]+=amount
                floor_replacements[label]=outside_status(conn,tenant_id,current['id'],target['id'],include_vendor=False,moves=moves)
            elif current and piece_pending:
                stages[(current['station_name'] or 'Unassigned')+' · First-piece approval required']+=amount
            elif current:
                ready+=amount
                stages[(current['station_name'] or 'Unassigned')+' · '+current['name']]+=amount
            elif stock:
                ready+=amount;stages['Stock pick verification']+=amount
            else:
                inspection+=amount;stages['Independent inspection']+=amount
                if ops and not plan: per_op[ops[-1]['id']]['inspection']+=amount
            for op in pending:
                if not is_released: per_op[op['id']]['planning']+=amount
                elif target['state']=='held':
                    if op!=current: per_op[op['id']]['upcoming']+=amount
                elif op==current: per_op[op['id']]['upcoming' if piece_pending else 'ready']+=amount
                else: per_op[op['id']]['upcoming']+=amount
        common=dict(planned_day=planned.get((ticket['id'],None),{}).get('day'),due=dates.get(ticket['id']),ticket_id=ticket['id'],pn=ticket['pn'],revision=ticket['revision'],quantity=ticket['quantity'],hot=ticket['hot_priority'],accepted=accepted)
        if station_id is None:
            if delivery['accepted']:
                stages['Accepted / awaiting packing']+=delivery['available']
                stages['Packed / awaiting departure']+=delivery['waiting']
                stages['Departed']+=delivery['departed']
                stages={name:count for name,count in stages.items() if count}
            output.append(dict(common,floor_operation=' / '.join(floor_replacements.get(name,f'{name}: {count}') for name,count in stages.items()),operation=' / '.join(f'{name}: {count}' for name,count in stages.items()),operator='',ready=ready,upcoming=0,held=held,inspection=inspection,planning=ticket['quantity']-accepted if not is_released else 0))
    return output


def register_tv(app,db,roles_required,now):
    from .tv_settings import register,board_settings
    register(app,db,roles_required,now)
    from .tv_devices import register as register_devices
    register_devices(app,db,roles_required,now)
    from .metric_board import register as register_metrics
    register_metrics(app,db,roles_required,now)
    @app.before_request
    def restrict_display_account():
        if g.tv_device and request.endpoint=='account_security': abort(403)
        if 'display' in getattr(g,'roles',[]) and request.endpoint not in {'hot_alert_feed','static','login','logout','tv_boards','tv_board','tv_data','metric_board','metric_board_data','brand_logo','account_security','tv_setup','tv_pair_start','tv_pair_status'}:
            abort(403,'This display account can only view TV boards.')

    def selected_station():
        value=g.tv_device['station_id'] if g.tv_device else request.args.get('station')
        if not value:return None
        station=db().execute('SELECT * FROM stations WHERE tenant_id=? AND id=?',(g.tenant['id'],value)).fetchone()
        if not station:abort(404,'Unknown station.')
        return station

    @app.get('/tv')
    @roles_required()
    def tv_boards():
        if g.tv_device:return redirect(url_for('tv_board'))
        stations=db().execute('SELECT * FROM stations WHERE tenant_id=? AND active=1 ORDER BY name',(g.tenant['id'],)).fetchall()
        return render_template('tv_select.html',stations=stations)

    @app.get('/tv/board')
    @roles_required()
    def tv_board():
        from .tv_devices import metric_device
        if g.tv_device and metric_device(db(),g.tenant['id'],g.tv_device['id']):return redirect(url_for('metric_board'))
        station=selected_station()
        config=board_settings(db())
        return render_template('tv_board.html',station=station,config=config,feed=url_for('tv_data',**{k:v for k,v in request.args.items() if k in {'station','screen','preview','orientation','layout','text_size','cards','seconds','show_operator','show_start','show_progress','pin_hot','hot_chime'}}))

    @app.get('/tv/data')
    @roles_required()
    def tv_data():
        from .tv_devices import heartbeat
        device=heartbeat(db(),now)
        station=selected_station()
        config=board_settings(db())
        # One read transaction prevents a board from mixing two production states.
        with db():
            db().execute('BEGIN')
            rows=board_data(db(),g.tenant['id'],station['id'] if station else None)
            from .part_classification import catalog
            part_kinds={(p['pn'],p['revision']):p['value'] for p in catalog(db(),g.tenant['id']).values()}
            from .part_variants import jobs as variant_jobs
            variants=variant_jobs(db(),g.tenant['id'])
            from .finish_profiles import display_default,needs_attention
            default_finish=display_default(db(),g.tenant['id'])
            for row in rows:
                row['part_type']=part_kinds.get((row['pn'],row['revision']))
                row['variant']=variants.get(row['ticket_id'])
                row['finish_attention']=needs_attention(row['variant'],default_finish)
            from .pack_groups import groups as pack_groups, status as pack_status
            together={}
            for group in pack_groups(db(),g.tenant['id']).values():
                if not group['released'] and not pack_status(db(),g.tenant['id'],group)['complete']:
                    for member in group['members']:together[member['ticket_id']]=group['name']
            for row in rows:row['pack_together']=together.get(row['ticket_id'])
            from datetime import datetime,timezone
            today=datetime.now(timezone.utc).date().isoformat()
            summary=dict(jobs=len({r['ticket_id'] for r in rows}),hot=len({r['ticket_id'] for r in rows if r['hot'] is not None}),held=len({r['ticket_id'] for r in rows if r.get('held')}),due=0,shipping=0)
            from .job_progress import quantities,load
            from .work_tracking import open_sessions
            sessions=open_sessions(db(),g.tenant['id']);job_quantities={};references={}
            progress_data=load(db(),g.tenant['id'],{r['ticket_id'] for r in rows})
            visible={r['ticket_id'] for r in rows}
            tickets={t['id']:t for t in db().execute('SELECT * FROM tickets WHERE tenant_id=?',(g.tenant['id'],)) if t['id'] in visible}
            requests={r['ticket_id']:r for r in db().execute('SELECT ticket_id,required_date,source_reference,destination FROM intake_requests WHERE tenant_id=?',(g.tenant['id'],))}
            from .local_stock import destinations
            job_destinations=destinations(db(),g.tenant['id'])
            deliveries=progress_many(db(),g.tenant['id'],tickets.values())
            for tid in visible:
                t=tickets[tid]
                req=requests.get(tid)
                references[tid]=dict(source_reference=req['source_reference'],destination=req['destination']) if req else dict(source_reference='',destination='')
                destination=job_destinations.get(tid)
                if destination and destination.get('name'):
                    references[tid]['destination']=destination['name']+(' · Local Stock' if destination.get('local') else '')
                if not references[tid]['source_reference']:
                    from .erp import job_details
                    erp_info=job_details(db(),g.tenant['id'],tid)
                    if erp_info:
                        values=erp_info.get('values',{})
                        references[tid]['source_reference']=' · '.join(label+': '+values[key] for key,label in [('sales_order','SO'),('production_order','Production order'),('customer_po','PO'),('support_reference','Source')] if values.get(key))
                if req and req['required_date'] and req['required_date']<=today:summary['due']+=1
                delivery=deliveries[tid]
                job_quantities[tid]=quantities(db(),g.tenant['id'],t,delivery,progress_data[tid])
                if delivery['available'] or delivery['waiting']:summary['shipping']+=1
            from .tv_outside import waiting
            vendor_rows=waiting(db(),g.tenant['id']) if station is None else []
            by_ticket={r['ticket_id']:r for r in rows}
            outside=[];outside_totals=defaultdict(int)
            for vendor in vendor_rows:
                row=by_ticket.get(vendor['ticket_id'])
                if not row:continue
                outside.append(dict(vendor,pn=row['pn'],revision=row['revision'],hot=row['hot'],source_reference=references[row['ticket_id']]['source_reference']))
                outside_totals[row['ticket_id']]+=vendor['quantity']
            for row in rows:
                row['outside_quantity']=outside_totals[row['ticket_id']]
                row['outside_only']=bool(row['outside_quantity'] and row['outside_quantity']>=row['quantity']-job_quantities[row['ticket_id']]['shipped'] and not row.get('held') and not row.get('planning'))
                row.update(references.get(row['ticket_id'],{}))
                row['whole_shop']=station is None
                row['progress']=job_quantities[row['ticket_id']]
                relevant=[s for s in sessions if s['ticket_id']==row['ticket_id'] and (station is None or (s['station_id']==station['id'] and s['operation_id']==row.get('operation_id')))]
                row['activity']='working' if any(s['action']!='pause' for s in relevant) else 'paused' if relevant else 'waiting'
                row['active_operators']=sorted({s['current_operator'] for s in relevant})
        brand=db().execute('SELECT display_name FROM organization_branding WHERE tenant_id=?',(g.tenant['id'],)).fetchone()
        return jsonify(device=device,organization=(brand['display_name'] if brand and brand['display_name'] else g.tenant['name']),station=station['name'] if station else 'Whole shop',active=bool(station['active']) if station else True,generated_at=now(),rows=rows,outside=outside,settings=config,summary=summary)
