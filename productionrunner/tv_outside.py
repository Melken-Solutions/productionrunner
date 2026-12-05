"""Read-only vendor custody totals for the whole-shop TV strip."""
from datetime import datetime,timezone


def waiting(conn,tenant):
    today=datetime.now(timezone.utc).date().isoformat()
    rows=conn.execute("SELECT o.ticket_id,o.operation_id,o.vendor,o.service,o.due_date,SUM(m.quantity-COALESCE(r.received,0)) AS quantity FROM outside_steps o JOIN outside_moves m ON m.tenant_id=o.tenant_id AND m.operation_id=o.operation_id AND m.kind='send' LEFT JOIN (SELECT tenant_id,parent_id,SUM(quantity) AS received FROM outside_moves WHERE kind='receive' GROUP BY tenant_id,parent_id) r ON r.tenant_id=m.tenant_id AND r.parent_id=m.id WHERE o.tenant_id=? GROUP BY o.ticket_id,o.operation_id,o.vendor,o.service,o.due_date HAVING SUM(m.quantity-COALESCE(r.received,0))>0 ORDER BY o.due_date,o.ticket_id,o.operation_id",(tenant,)).fetchall()
    return [dict(r,overdue=bool(r['due_date'] and r['due_date']<today)) for r in rows]
