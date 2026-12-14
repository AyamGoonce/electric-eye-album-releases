"""Disabled-by-default adapter for a future licensed supplementary genre feed.

This module performs no download and does not read or write files. A caller
must establish and record a commercial data license before supplying data.
"""
from datetime import date
import re
from urllib.parse import urlsplit
from uuid import UUID

from engine.genres import STYLE_MAP, normalize


def authorize(policy, *, explicit_enable=False, today=None):
    if explicit_enable is not True:
        raise PermissionError('Licensed provider is disabled')
    required={'schema_version','provider','grant_reference','proof_url','commercial_use','retention','publication','valid_from','valid_until'}
    if not isinstance(policy,dict) or set(policy)!=required or policy.get('schema_version')!=1 or policy.get('provider')!='MusicBrainz supplementary':
        raise PermissionError('A specific supplementary-data grant is required')
    if any(policy.get(k) is not True for k in ('commercial_use','retention','publication')):
        raise PermissionError('Grant must cover commercial use, retention and publication')
    proof=urlsplit(policy.get('proof_url') or '')
    if proof.scheme!='https' or not proof.hostname or proof.username or proof.password:
        raise PermissionError('Grant proof must be an HTTPS reference')
    if not isinstance(policy.get('grant_reference'),str) or not policy['grant_reference'].strip():
        raise PermissionError('Grant reference is required')
    try:
        start=date.fromisoformat(policy['valid_from']);end=date.fromisoformat(policy['valid_until']);now=today or date.today()
        if not start<=now<=end:raise ValueError
    except (ValueError,TypeError,KeyError) as exc:
        raise PermissionError('Grant is not currently valid') from exc
    return True


def map_artist(identifier, labels, policy, *, explicit_enable=False, today=None):
    """Return reviewed broad genres only; unknown tags and raw data are discarded."""
    authorize(policy,explicit_enable=explicit_enable,today=today)
    try:
        if str(UUID(identifier))!=identifier:raise ValueError
    except (ValueError,TypeError,AttributeError) as exc:
        raise ValueError('Invalid artist identifier') from exc
    if not isinstance(labels,list) or any(not isinstance(x,str) or not x.strip() for x in labels):
        raise ValueError('Invalid labels')
    genres=sorted({g for label in labels for g in STYLE_MAP.get(normalize(label),set())})
    return {'artist_id':identifier,'genres':genres,'scope':'artist','provider':'MusicBrainz supplementary','license_reference':policy['grant_reference']}
