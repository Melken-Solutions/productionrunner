"""Piece counts from recorded completions, never inferred from timing sessions."""
import csv,io,json
from datetime import date,datetime,timedelta,timezone
from flask import g,request,abort,render_template,Response


def records(conn,tenant,metric,start,end):
    if metric=='shipped':
        rows=conn.execute("SELECT f.id AS departure_id,t.id AS ticket_id,t.pn,t.revision,f.quantity,f.serials,f.destination,f.reference,f.created_at AS recorded_at,u.username,CASE WHEN EXISTS(SELECT 1 FROM events e WHERE e.tenant_id=t.tenant_id AND e.ticket_id=t.id AND e.action='stock_order_created') THEN 'inventory' ELSE 'production' END AS shipment_source FROM fulfillment_active_records f JOIN tickets t ON t.tenant_id=f.tenant_id AND t.id=f.ticket_id JOIN users u ON u.id=f.actor_id WHERE f.tenant_id=? AND f.kind='depart' AND f.created_at>=? AND f.created_at<? ORDER BY f.created_at,f.id",(tenant,start,end)).fetchall()
        return [dict(r,traveler=', '.join(json.loads(r['serials'])),operation='Shipped from '+r['shipment_source']) for r in rows]
    if metric=='accepted':
        queries=[("SELECT t.id AS ticket_id,t.pn,t.revision,t.quantity,'' AS traveler,'Final inspection accepted' AS operation,i.created_at AS recorded_at,u.username FROM inspections i JOIN tickets t ON t.tenant_id=i.tenant_id AND t.id=i.ticket_id JOIN users u ON u.id=i.inspector_id WHERE i.tenant_id=? AND i.result='pass' AND i.created_at>=? AND i.created_at<? AND NOT EXISTS(SELECT 1 FROM active_serial_units s WHERE s.tenant_id=t.tenant_id AND s.ticket_id=t.id)"),
        ("SELECT t.id AS ticket_id,t.pn,t.revision,COALESCE(l.quantity,1) AS quantity,s.serial AS traveler,'Final inspection accepted' AS operation,i.created_at AS recorded_at,u.username FROM unit_inspections i JOIN tickets t ON t.tenant_id=i.tenant_id AND t.id=i.ticket_id JOIN serial_units s ON s.tenant_id=i.tenant_id AND s.id=i.unit_id LEFT JOIN production_lots l ON l.tenant_id=i.tenant_id AND l.unit_id=i.unit_id JOIN users u ON u.id=i.inspector_id WHERE i.tenant_id=? AND i.result='pass' AND i.created_at>=? AND i.created_at<?")]
    else:
        queries=[("SELECT t.id AS ticket_id,t.pn,t.revision,t.quantity,'' AS traveler,o.name AS operation,o.completed_at AS recorded_at,u.username FROM operations o JOIN tickets t ON t.tenant_id=o.tenant_id AND t.id=o.ticket_id JOIN users u ON u.id=o.completed_by WHERE NOT EXISTS(SELECT 1 FROM lot_batch_carried_operations b WHERE b.tenant_id=o.tenant_id AND b.operation_id=o.id) AND o.tenant_id=? AND o.completed_at>=? AND o.completed_at<? AND NOT EXISTS(SELECT 1 FROM active_serial_units s WHERE s.tenant_id=t.tenant_id AND s.ticket_id=t.id)"),
        ("SELECT t.id AS ticket_id,t.pn,t.revision,COALESCE(l.quantity,1) AS quantity,s.serial AS traveler,o.name AS operation,c.completed_at AS recorded_at,u.username FROM unit_completions c JOIN tickets t ON t.tenant_id=c.tenant_id AND t.id=c.ticket_id JOIN operations o ON o.tenant_id=c.tenant_id AND o.id=c.operation_id JOIN serial_units s ON s.tenant_id=c.tenant_id AND s.id=c.unit_id LEFT JOIN production_lots l ON l.tenant_id=c.tenant_id AND l.unit_id=c.unit_id JOIN users u ON u.id=c.actor_id WHERE c.tenant_id=? AND c.completed_at>=? AND c.completed_at<?")]
    if metric=='accepted':
        queries.append("SELECT t.id AS ticket_id,t.pn,t.revision,CASE WHEN r.unit_id IS NULL THEN t.quantity ELSE COALESCE(l.quantity,1) END AS quantity,COALESCE(s.serial,'') AS traveler,'Accepted after rework' AS operation,r.inspected_at AS recorded_at,u.username FROM rework_cases r JOIN tickets t ON t.tenant_id=r.tenant_id AND t.id=r.ticket_id LEFT JOIN serial_units s ON s.tenant_id=r.tenant_id AND s.id=r.unit_id LEFT JOIN production_lots l ON l.tenant_id=r.tenant_id AND l.unit_id=r.unit_id JOIN users u ON u.id=r.inspector_id WHERE r.tenant_id=? AND r.result='pass' AND r.inspected_at>=? AND r.inspected_at<? AND NOT EXISTS(SELECT 1 FROM rework_cases x WHERE x.tenant_id=r.tenant_id AND x.ticket_id=r.ticket_id AND (x.unit_id=r.unit_id OR (x.unit_id IS NULL AND r.unit_id IS NULL)) AND x.result='pass' AND x.id<r.id) AND NOT EXISTS(SELECT 1 FROM inspections i WHERE r.unit_id IS NULL AND i.tenant_id=r.tenant_id AND i.ticket_id=r.ticket_id AND i.result='pass') AND NOT EXISTS(SELECT 1 FROM unit_inspections i WHERE i.tenant_id=r.tenant_id AND i.unit_id=r.unit_id AND i.result='pass')")
    output=[dict(r) for sql in queries for r in conn.execute(sql,(tenant,start,end))]
    if metric=='accepted':
        releases=conn.execute("SELECT e.ticket_id,e.detail,e.created_at AS recorded_at,t.pn,t.revision,u.username FROM events e JOIN tickets t ON t.tenant_id=e.tenant_id AND t.id=e.ticket_id JOIN users u ON u.id=e.actor_id WHERE e.tenant_id=? AND e.action='production_completed_without_qc' ORDER BY e.id",(tenant,)).fetchall()
        for row in releases:
            detail=json.loads(row['detail']);uid=detail['unit_id']
            unit=conn.execute('SELECT serial FROM serial_units WHERE tenant_id=? AND id=?',(tenant,uid)).fetchone() if uid else None
            traveler=unit['serial'] if unit else ''
            # A later split or rework must not count already-produced pieces twice.
            from .lots import ancestors
            covered={traveler}
            for descendant in conn.execute('SELECT id,serial FROM serial_units WHERE tenant_id=? AND ticket_id=?',(tenant,row['ticket_id'])):
                if uid is None or uid in ancestors(conn,tenant,descendant['id']):covered.add(descendant['serial'])
            output=[r for r in output if not (r['ticket_id']==row['ticket_id'] and r['traveler'] in covered and r['operation']=='Accepted after rework')]
            if start<=row['recorded_at']<end:
                output.append(dict(ticket_id=row['ticket_id'],pn=row['pn'],revision=row['revision'],quantity=detail['quantity'],traveler=traveler,operation='Production completed — QC not required',recorded_at=row['recorded_at'],username=row['username']))
    return sorted(output,key=lambda r:(r['recorded_at'],r['ticket_id'],r['traveler']))


def register(app,db,roles_required):
    @app.get('/admin/reports/quantity')
    @roles_required('admin','management')
    def quantity_report():
        today=datetime.now(timezone.utc).date()
        try:
            start=date.fromisoformat(request.args.get('from',str(today-timedelta(days=30))))
            through=date.fromisoformat(request.args.get('to',str(today)))
            end=through+timedelta(days=1)
        except (ValueError,OverflowError):abort(400,'Use valid report dates.')
        if end<=start or (end-start).days>366:abort(400,'Choose up to 366 days in chronological order.')
        metric=request.args.get('metric','accepted')
        if metric not in {'accepted','operations','shipped'}:abort(400,'Choose a valid quantity measure.')
        pn=request.args.get('pn','').strip();operation=request.args.get('operation','').strip()
        def data(measure):
            result=records(db(),g.tenant['id'],measure,start.isoformat(),end.isoformat())
            return [r for r in result if not pn or r['pn']==pn]
        produced=data('accepted');shipped=data('shipped')
        selected=produced if metric=='accepted' else shipped if metric=='shipped' else data(metric)
        totals=dict(produced=sum(r['quantity'] for r in produced),shipped=sum(r['quantity'] for r in shipped),inventory=sum(r['quantity'] for r in shipped if r['shipment_source']=='inventory'),production=sum(r['quantity'] for r in shipped if r['shipment_source']=='production'))
        comparison={}
        for measure,items in [('produced',produced),('shipped',shipped)]:
            for r in items:
                key=(r['pn'],r['revision'])
                counts=comparison.setdefault(key,dict(produced=0,shipped=0,inventory=0,production=0))
                counts[measure]+=r['quantity']
                if measure=='shipped':counts[r['shipment_source']]+=r['quantity']
        choices=sorted({r['operation'] for r in selected})
        if metric=='operations' and operation:selected=[r for r in selected if r['operation']==operation]
        summary={}
        for r in selected:
            key=(r['pn'],r['revision'],r['operation'])
            summary[key]=summary.get(key,0)+r['quantity']
        if request.args.get('format')=='csv':
            output=io.StringIO();writer=csv.writer(output)
            writer.writerow(['Measure','JobRunner','PN','Revision','Traveler','Operation','Pieces','Recorded UTC','Recorded by','Shipment source','Destination','Shipment reference','Departure ID'])
            def safe(v):
                v=str(v);return "'"+v if v.lstrip().startswith(('=','+','-','@')) else v
            for r in selected:writer.writerow([safe(v) for v in (metric,r['ticket_id'],r['pn'],r['revision'],r['traveler'],r['operation'],r['quantity'],r['recorded_at'],r['username'],r.get('shipment_source',''),r.get('destination',''),r.get('reference',''),r.get('departure_id',''))])
            return Response(output.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=production-shipping-pieces.csv'})
        parts=[r[0] for r in db().execute('SELECT DISTINCT pn FROM tickets WHERE tenant_id=? ORDER BY pn',(g.tenant['id'],))]
        return render_template('quantity_report.html',rows=selected,summary=summary,totals=totals,comparison=comparison,total=sum(r['quantity'] for r in selected),start=start,end=through,metric=metric,parts=parts,operations=choices)
