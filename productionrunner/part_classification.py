"""Audited catalog metadata; classification never authorizes document deletion."""


def classification(conn,tenant,part_id):
    row=conn.execute("SELECT id,action FROM part_events WHERE tenant_id=? AND part_revision_id=? AND action IN ('part_type_standard','part_type_custom') ORDER BY id DESC LIMIT 1",(tenant,part_id)).fetchone()
    return dict(value=row['action'].removeprefix('part_type_') if row else 'standard',version=row['id'] if row else 0)


def catalog(conn,tenant):
    rows=conn.execute("""WITH latest AS (
        SELECT part_revision_id,MAX(id) AS id FROM part_events
        WHERE tenant_id=? AND action IN ('part_type_standard','part_type_custom') GROUP BY part_revision_id
    ) SELECT p.id,p.pn,p.revision,COALESCE(e.action,'part_type_standard') AS classification
      FROM part_revisions p LEFT JOIN latest l ON l.part_revision_id=p.id
      LEFT JOIN part_events e ON e.id=l.id AND e.tenant_id=p.tenant_id
      WHERE p.tenant_id=?""",(tenant,tenant)).fetchall()
    return {r['id']:dict(pn=r['pn'],revision=r['revision'],value=r['classification'].removeprefix('part_type_')) for r in rows}


def record(conn,tenant,part_id,user,value,stamp):
    conn.execute('INSERT INTO part_events(tenant_id,part_revision_id,actor_id,action,created_at) VALUES(?,?,?,?,?)',(tenant,part_id,user,'part_type_'+value,stamp))
