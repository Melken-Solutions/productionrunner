"""Shared manufacturing finishes, with material chosen on each request."""
from flask import abort
from . import finish_profiles, part_variants


def catalog(conn, tenant):
    variants=list(part_variants.catalog(conn,tenant).values())
    shared=[dict(p,part_id=None,erp_pn='',selection_kind='production_finish_profile',profile_id=p['id'],profile_version=p['version']) for p in finish_profiles.catalog(conn,tenant).values()]
    return variants+shared


def allowed(options, part_id):
    specific=[v for v in options if v['part_id']==part_id]
    labels={v['label'].casefold() for v in specific}
    linked={v.get('profile_id') for v in specific}
    return specific+[v for v in options if v['part_id'] is None and v['id'] not in linked and v['label'].casefold() not in labels]


def collect(conn,tenant,part,form,previous=None):
    ident=form.get('variant_id',previous['id'] if previous else '')
    options=allowed(catalog(conn,tenant),part['id'])
    option=next((v for v in options if v['id']==ident and v['active']),None)
    if not option:abort(400,'Choose an active finish available for this part.')
    profile=finish_profiles.selected(conn,tenant,ident,form.get('variant_version',str(previous['version']) if previous else ''))
    mid=form.get('material_id',previous.get('material_id') if previous else None)
    try:mid=int(mid or 0)
    except (TypeError,ValueError):abort(400,'Choose an active material for this finish.')
    material=conn.execute('SELECT * FROM materials WHERE tenant_id=? AND id=? AND active=1',(tenant,mid)).fetchone()
    if not material:abort(400,'Choose the material to use with this finish.')
    return dict(option,part_id=part['id'],material_id=material['id'],material_version=material['version'],material_name=material['name'],outside=profile['outside'])


def validate(conn,tenant,part,value):
    option=next((v for v in allowed(catalog(conn,tenant),part['id']) if v['id']==value['id']),None)
    if not option or not option['active'] or option['version']!=value['version']:
        abort(409,'This finish changed or is no longer available. Edit the request and select it again.')
    finish_profiles.selected(conn,tenant,value['id'],str(value['version']))
