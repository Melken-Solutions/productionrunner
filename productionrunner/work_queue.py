"""Read-only work queue search, filters, and presentation ordering."""
from .production_calendar import ordered, assignments
from .fulfillment import progress_many

SORTS={'newest':'Newest jobs first','oldest':'Oldest jobs first','priority':'HOT priority / schedule','start':'Scheduled start','due':'Required date','part':'Part number'}
STATES={'':'All production statuses','planning':'Awaiting release','ready':'Ready','in_progress':'In progress','awaiting_inspection':'Awaiting inspection','held':'Held','accepted':'Accepted','short':'Closed short','cancelled':'Cancelled'}

def select(conn,tenant,args):
    filters={k:args.get(k,'').strip() for k in ('q','status','priority','station')}
    filters['sort']=args.get('sort','newest')
    if filters['sort'] not in SORTS:filters['sort']='newest'
    if filters['status'] not in STATES:filters['status']=''
    if filters['priority'] not in {'','hot','normal'}:filters['priority']=''
    stations=conn.execute('SELECT id,name FROM stations WHERE tenant_id=? ORDER BY name',(tenant,)).fetchall()
    if filters['station'] not in {str(s['id']) for s in stations}:filters['station']=''
    tickets=conn.execute('SELECT t.*,p.priority AS hot_priority,p.hot_since FROM tickets t LEFT JOIN ticket_priorities p ON p.tenant_id=t.tenant_id AND p.ticket_id=t.id WHERE t.tenant_id=? ORDER BY t.created_at DESC,t.id DESC',(tenant,)).fetchall()
    total=len(tickets)
    filters['show_completed']=args.get('show_completed')=='yes' or filters['status']=='short'
    delivery=progress_many(conn,tenant,tickets)
    if not filters['show_completed']:
        tickets=[t for t in tickets if not delivery[t['id']]['closed']]
    requests={r['ticket_id']:dict(r) for r in conn.execute('SELECT ticket_id,required_date,source_reference,destination FROM intake_requests WHERE tenant_id=? AND ticket_id IS NOT NULL',(tenant,))}
    cancelled={r['ticket_id'] for r in conn.execute('SELECT ticket_id FROM ticket_cancellations WHERE tenant_id=?',(tenant,))}
    unreleased={r['ticket_id'] for r in conn.execute('SELECT ticket_id FROM ticket_dispatch WHERE tenant_id=? AND released=0',(tenant,))}
    assigned={r['ticket_id'] for r in conn.execute('SELECT o.ticket_id FROM operations o JOIN operation_assignments a ON a.tenant_id=o.tenant_id AND a.operation_id=o.id WHERE o.tenant_id=? AND a.station_id=?',(tenant,int(filters['station']) if filters['station'] else -1))}
    def matches(t):
        status='short' if delivery[t['id']]['short'] else 'cancelled' if t['id'] in cancelled else 'planning' if t['id'] in unreleased else t['state']
        req=requests.get(t['id'],{})
        haystack=' '.join(str(v or '') for v in (t['id'],t['pn'],t['revision'],req.get('source_reference'),req.get('destination'))).casefold()
        return (not filters['q'] or filters['q'].casefold() in haystack) and (not filters['status'] or status==filters['status']) and (not filters['station'] or t['id'] in assigned) and (not filters['priority'] or (t['hot_priority'] is not None)==(filters['priority']=='hot'))
    tickets=[t for t in tickets if matches(t)]
    sort=filters['sort']
    if sort=='oldest':tickets.reverse()
    elif sort=='priority':
        tickets.sort(key=lambda t:(t['hot_priority'] is None,t['hot_priority'] or 0,t['hot_since'] or '',t['id'] if t['hot_priority'] is not None else ''))
        tickets=ordered(conn,tenant,tickets)
    elif sort=='part':tickets.sort(key=lambda t:(t['pn'].casefold(),t['revision'].casefold()))
    elif sort=='due':tickets.sort(key=lambda t:requests.get(t['id'],{}).get('required_date') or '9999-99-99')
    elif sort=='start':
        planned=assignments(conn,tenant)
        tickets.sort(key=lambda t:planned.get((t['id'],None),{}).get('day') or '9999-99-99')
    return dict(tickets=tickets,queue_total=total,queue_filters=filters,queue_sorts=SORTS,queue_states=STATES,queue_stations=stations)
