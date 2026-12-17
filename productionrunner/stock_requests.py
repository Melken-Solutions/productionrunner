"""Stock-request creation. Call inside an authorized write transaction.

This module owns stock travelers and their initial shipping group; it does not
redirect, read the session, or commit independently of the caller.
"""
import json
import secrets
from dataclasses import dataclass
from datetime import date
from flask import abort
from .intake import SOURCES, log
from .jobrunner_ids import next_ticket_id


@dataclass(frozen=True)
class StockRequest:
    token: str
    station_id: int
    source: str
    reference: str
    destination: str
    due_date: str
    destination_id: str
    lines: tuple[tuple[str, str, str, str], ...]
    destination_name: str = ""
    destination_address: str = ""
    purpose: str = ""


def parse_request(form):
    """Validate form shape before taking the write lock."""
    if form.get('approved_stock') != 'yes':
        abort(400, 'Confirm stock availability and approved condition against your stock/ERP records.')
    try:
        sid = int(form.get('station_id') or 0)
    except ValueError:
        abort(400, 'Choose a valid quantity and station.')
    source = form.get('source')
    reference = form.get('source_reference', '').strip()
    destination = form.get('destination', '').strip()
    due = form.get('required_date', '').strip()
    part_ids = form.getlist('part_id')
    quantities = form.getlist('quantity')
    variant_ids = form.getlist('variant_id') or [''] * len(part_ids)
    variant_versions = form.getlist('variant_version') or [''] * len(part_ids)
    if not 1 <= len(part_ids) <= 30 or any((len(x) != len(part_ids) for x in (quantities, variant_ids, variant_versions))):
        abort(400, 'Choose 1 to 30 parts, each with a quantity and finish.')
    if source not in SOURCES or not 1 <= len(reference) <= 500:
        abort(400, 'Enter a source and order reference.')
    dest_id = form.get('destination_id', '')
    name=form.get('destination_name','').strip();address=form.get('destination_address','').strip()
    purpose=form.get('purpose','')
    if purpose not in ('','order','stock'):abort(400,'Choose customer/order shipment or stock-location transfer.')
    if dest_id=='new' and (not 1<=len(name)<=120 or not 1<=len(address)<=1000):abort(400,'Enter the recipient/location name and full ship-to address.')
    if len(part_ids) > 1 and (not dest_id):
        abort(400, 'Choose a saved ship-to or enter a new address for these parts.')
    if not dest_id and (not 1 <= len(destination) <= 500):
        abort(400, 'Enter the destination / recipient.')
    if due:
        try:
            date.fromisoformat(due)
        except ValueError:
            abort(400, 'Choose a valid required date.')
    return StockRequest(
        token=form.get('token'), station_id=sid, source=source, reference=reference,
        destination=destination, due_date=due, destination_id=dest_id,
        lines=tuple(zip(part_ids, quantities, variant_ids, variant_versions)),
        destination_name=name,destination_address=address,purpose=purpose,
    )


def create_request(conn, tenant, user, order, now):
    """Return (traveler_id, optional_pick_list_id), including on a retry."""
    token = order.token
    sid = order.station_id
    source = order.source
    reference = order.reference
    destination = order.destination
    due = order.due_date
    dest_id = order.destination_id
    for row in conn.execute("SELECT ticket_id,detail FROM events WHERE tenant_id=? AND actor_id=? AND action='stock_order_created' ORDER BY id", (tenant, user['id'])):
        detail = json.loads(row['detail'])
        if detail.get('token') == token:
            return (row['ticket_id'], detail.get('batch_id'))
    dest = None
    if dest_id=='new':
        # Reuse exact active addresses; never change an existing destination in place.
        dest=conn.execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND name=? AND address=? AND active=1',(tenant,order.destination_name,order.destination_address)).fetchone()
        if not dest:
            name=order.destination_name
            if conn.execute('SELECT 1 FROM shipping_destinations WHERE tenant_id=? AND name=?',(tenant,name)).fetchone():
                name=name[:80]+' · '+reference[:30]
                if conn.execute('SELECT 1 FROM shipping_destinations WHERE tenant_id=? AND name=?',(tenant,name)).fetchone():name=name[:105]+' · '+secrets.token_hex(4)
            dest_id=conn.execute('INSERT INTO shipping_destinations(tenant_id,name,address) VALUES(?,?,?)',(tenant,name,order.destination_address)).lastrowid
            conn.execute('INSERT INTO shipping_events(tenant_id,load_id,actor_id,action,detail,created_at) VALUES(?,NULL,?,?,?,?)',(tenant,user['id'],'destination_created',json.dumps(dict(name=name,address=order.destination_address,reason='Planner entered ship-to while creating stock shipment',source_reference=reference)),now()))
            dest=conn.execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=?',(tenant,dest_id)).fetchone()
        destination=dest['name']
    elif dest_id:
        if not dest_id.isascii() or not dest_id.isdigit():
            abort(400, 'Choose an approved destination.')
        dest = conn.execute('SELECT * FROM shipping_destinations WHERE tenant_id=? AND id=? AND active=1', (tenant, dest_id)).fetchone()
        if not dest:
            abort(400, 'Choose an active destination in your organization.')
        destination = dest['name']
    rule = conn.execute('SELECT * FROM shipping_rules WHERE tenant_id=? AND source=?', (tenant, source)).fetchone()
    purpose = order.purpose or (rule['purpose'] if rule else 'order')
    method = rule['method'] if rule else 'parcel'
    owner = rule['label_owner'] if rule else 'planner'
    if sid and (not conn.execute('SELECT 1 FROM stations WHERE tenant_id=? AND id=? AND active=1', (tenant, sid)).fetchone()):
        abort(400, 'Choose an active station.')
    created = []
    seen = set()
    batch_id = None
    for pid, amount, vid, vversion in order.lines:
        try:
            quantity = int(amount)
        except ValueError:
            abort(400, 'Enter whole quantities for every part.')
        if not 1 <= quantity <= 10000:
            abort(400, 'Each quantity must be between 1 and 10000.')
        if (pid, vid) in seen:
            abort(400, 'Combine repeated entries for the same part and finish into one quantity.')
        seen.add((pid, vid))
        part = conn.execute('SELECT * FROM part_revisions WHERE tenant_id=? AND id=?', (tenant, pid)).fetchone()
        if not part:
            abort(400, 'Choose a catalog part and revision.')
        from .catalog import active
        active(conn, tenant, part['id'])
        from . import part_variants
        from .stock_finishes import collect
        variant = collect(conn, tenant, part, dict(variant_id=vid, variant_version=vversion))
        stamp = now()
        tid = next_ticket_id(conn, stamp)
        if len(order.lines) > 1 and batch_id is None:
            batch_id = tid
        rid = 'REQ-' + secrets.token_hex(6).upper()
        conn.execute("INSERT INTO tickets(id,tenant_id,pn,revision,quantity,tracking,serials,instructions,created_by,created_at,state) VALUES(?,?,?,?,?,'batch','[]',?,?,?,'ready')", (tid, tenant, part['pn'], part['revision'], quantity, 'Fulfill from approved stock. Verify picked parts before packing.', user['id'], stamp))
        conn.execute("INSERT INTO intake_requests(id,tenant_id,item_type,source,source_reference,requester,destination,required_date,pn,revision,quantity,description,created_by,created_at) VALUES(?,?,'standard',?,?,?,?,?,?,?,?,?,?,?)", (rid, tenant, source, reference, user['username'], destination, due, part['pn'], part['revision'], quantity, 'Ship from approved stock — no manufacturing requested', user['id'], stamp))
        conn.execute("UPDATE intake_requests SET status='ticketed',ticket_id=? WHERE tenant_id=? AND id=?", (tid, tenant, rid))
        part_variants.save(conn, tenant, user['id'], rid, variant, stamp)
        if variant:
            conn.execute("INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,'part_variant_applied',?,?)", (tenant, tid, user['id'], json.dumps(variant), stamp))
        detail = dict(token=token, batch_id=batch_id, part_id=part['id'], station_id=sid or None, source=source, source_reference=reference, destination=destination, approved_stock_confirmed=True)
        conn.execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)', (tenant, tid, user['id'], 'stock_order_created', json.dumps(detail), stamp))
        log(conn, tenant, user['id'], rid, 'stock_order_created', dict(ticket_id=tid, quantity=quantity), stamp)
        if dest:
            conn.execute('INSERT INTO shipping_plans VALUES(?,?,?,?,?,?,?,?)', (tenant, tid, dest['id'], purpose, method, owner, source, reference))
            conn.execute('INSERT INTO events(tenant_id,ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?,?)', (tenant, tid, user['id'], 'shipping_plan_saved', json.dumps(dict(destination_id=dest['id'], purpose=purpose, method=method, label_owner=owner, reason='Stock shipment planning')), stamp))
        created.append(dict(ticket_id=tid, quantity=quantity, baseline=0))
    from .inventory import guard_reservation
    for entry in created:guard_reservation(conn,tenant,entry['ticket_id'])
    if batch_id:
        group = dict(name=reference[:120], destination_id=dest['id'], method=method, label_owner=owner, members=created)
        from .pack_groups import save_group
        save_group(conn, tenant, user['id'], group, now(), new_tickets=True)
    return (tid, batch_id)
