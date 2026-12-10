"""Shared finish choices for finished stock; never manufacturing instructions."""
import json
from flask import abort
from . import part_variants, finish_profiles


def policy(conn, tenant, part_id):
    result = dict(restricted=False, version=0)
    for row in conn.execute("SELECT id,detail FROM auth_events WHERE tenant_id=? AND action='stock_finish_policy_saved' ORDER BY id", (tenant,)):
        data = json.loads(row['detail'])
        if data['part_id'] == part_id:
            result = dict(restricted=data['restricted'], version=row['id'])
    return result


def library(conn, tenant):
    policies = {}
    for row in conn.execute("SELECT detail FROM auth_events WHERE tenant_id=? AND action='stock_finish_policy_saved' ORDER BY id", (tenant,)):
        data = json.loads(row['detail'])
        policies[data['part_id']] = data['restricted']
    materials = {r['id']: r['version'] for r in conn.execute('SELECT id,version FROM materials WHERE tenant_id=? AND active=1', (tenant,))}
    return dict(default=finish_profiles.default_finish(conn, tenant)['profile_id'], profiles=finish_profiles.catalog(conn, tenant), variants=list(part_variants.catalog(conn, tenant).values()), policies=policies, materials=materials)


def choices(data, part_id):
    variants = [v for v in data['variants'] if v['part_id'] == part_id]
    result = [dict(v, choice_label=v['label'] + (' · ERP ' + v['erp_pn'] if v['erp_pn'] else '') + ' · Part-specific') for v in variants if v['active'] and not finish_profiles.review_needed(v, data['profiles']) and data['materials'].get(v['material_id']) == v['material_version']]
    if not data['policies'].get(part_id, False):
        # A generic finish must not bypass a part-specific ERP or reviewed variant.
        labels = {v['label'].casefold() for v in variants}
        linked = {v.get('profile_id') for v in variants}
        for p in data['profiles'].values():
            if p['active'] and p['id'] not in linked and p['label'].casefold() not in labels:
                result.append(dict(id=p['id'], version=p['version'], label=p['label'], choice_label=p['label'] + ' · Shared finish', active=True, part_id=part_id, erp_pn='', outside=None, selection_kind='stock_finish_profile'))
    required = bool(variants or data['policies'].get(part_id, False))
    default = data['profiles'].get(data.get('default', ''))
    selected = ''
    if default and default['active']:
        matches = [v for v in result if v['id'] == default['id'] or v.get('profile_id') == default['id'] or v['label'].casefold() == default['label'].casefold()]
        if len(matches) == 1:
            selected = matches[0]['id']
    return dict(options=sorted(result, key=lambda v: v['label'].casefold()), required=required, default_id=selected)


def collect(conn, tenant, part, form):
    from .parts import matching_part
    current = matching_part(conn, tenant, part['pn'], part['revision'])
    if not current:abort(400, 'Choose a catalog part and revision.')
    data = library(conn, tenant)
    available = choices(data, current['id'])
    ident = form.get('variant_id', '')
    if not ident:
        if available['required']:abort(400, 'Choose the finish / variant of the approved stock.')
        return None
    option = next((v for v in available['options'] if v['id'] == ident), None)
    if not option:abort(400, 'This finish is unavailable for this part. Reload and choose an approved finish.')
    if str(option['version']) != str(form.get('variant_version', '')):
        abort(409, 'Finish changed. Reload and choose it again.')
    if option.get('selection_kind') == 'stock_finish_profile':
        return {k: v for k, v in option.items() if k != 'choice_label'}
    return part_variants.collect(conn, tenant, part, form)
