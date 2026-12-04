"""Search and presentation filters for tenant-scoped production requests."""
from .intake import SOURCES

STATES={'':'All stages','preparing':'Drawing preparation / review','approved':'Approved for ticket creation','ticketed':'Production ticket created','cancelled':'Cancelled'}
SORTS={'newest':'Newest requests first','oldest':'Oldest requests first','required':'Required date','part':'Part number','stage':'Preparation stage'}
TYPES={'':'All item types','standard':'Standard','custom':'Custom'}

def select(conn,tenant,view,args):
    filters={key:args.get(key,'').strip() for key in ('q','status','source','item_type')}
    filters['sort']=args.get('sort','newest')
    if filters['status'] not in STATES:filters['status']=''
    if filters['source'] not in SOURCES:filters['source']=''
    if filters['item_type'] not in TYPES:filters['item_type']=''
    if filters['sort'] not in SORTS:filters['sort']='newest'
    entries=conn.execute('SELECT * FROM intake_requests WHERE tenant_id=? ORDER BY created_at DESC,id DESC',(tenant,)).fetchall()
    entries=[r for r in entries if view=='all' or r['status'] in ('preparing','approved')]
    total=len(entries)
    def matches(r):
        text=' '.join(str(r[k] or '') for k in ('id','ticket_id','pn','revision','source_reference','requester','destination','description')).casefold()
        return (not filters['q'] or filters['q'].casefold() in text) and all(not filters[k] or filters[k]==r[k] for k in ('status','source','item_type'))
    entries=[r for r in entries if matches(r)]
    sort=filters['sort']
    if sort=='oldest':entries.reverse()
    elif sort=='required':entries.sort(key=lambda r:r['required_date'] or '9999-99-99')
    elif sort=='part':entries.sort(key=lambda r:(r['pn'].casefold(),r['revision'].casefold()))
    elif sort=='stage':entries.sort(key=lambda r:({'preparing':0,'approved':1,'ticketed':2,'cancelled':3}[r['status']],r['required_date'] or '9999-99-99'))
    closed={r['id'] for r in conn.execute("SELECT t.id FROM tickets t JOIN fulfillment_active_records f ON f.tenant_id=t.tenant_id AND f.ticket_id=t.id AND f.kind='depart' WHERE t.tenant_id=? GROUP BY t.id,t.quantity HAVING SUM(f.quantity)=t.quantity",(tenant,))}
    return dict(closed_jobs=closed,entries=entries,queue_filters=filters,queue_total=total,queue_states=STATES,queue_sorts=SORTS,queue_types=TYPES,queue_sources=SOURCES)
