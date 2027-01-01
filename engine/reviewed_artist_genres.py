"""Identity-bound, owner-authored reviewed artist genres."""
from datetime import date
import re
from urllib.parse import urlsplit
from uuid import UUID

from engine.genres import STYLE_MAP, normalize as normalize_style
from engine.identity import normalize as normalize_identity


def validate(value):
    if not isinstance(value, dict) or set(value) not in ({'schema_version','artists'}, {'schema_version','artists','releases'}) or value['schema_version'] != 1 or not isinstance(value['artists'], dict):
        raise ValueError('Invalid reviewed artist genres')
    for identifier, item in value['artists'].items():
        try:
            if str(UUID(identifier)) != identifier or not isinstance(item, dict) or set(item) != {'name','labels','source_url','reviewed_at','identity_evidence','scope','confidence'}: raise ValueError
            if item['scope'] != 'artist' or item['confidence'] != 'strongly_supported': raise ValueError
            if not isinstance(item['name'], str) or not item['name'].strip(): raise ValueError
            if not isinstance(item['labels'], list) or not item['labels'] or any(not isinstance(x,str) or normalize_style(x) not in STYLE_MAP for x in item['labels']): raise ValueError
            url=urlsplit(item['source_url'])
            if url.scheme!='https' or url.hostname!='www.electriceyerock.com' or url.username or url.password or url.port not in (None,443) or not re.fullmatch(r'/\d{4}/\d{2}/[^/]+\.html',url.path) or url.query or url.fragment: raise ValueError
            date.fromisoformat(item['reviewed_at'])
            if not isinstance(item['identity_evidence'],str) or not item['identity_evidence'].strip(): raise ValueError
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            raise ValueError('Invalid reviewed artist genre entry') from exc
    from engine.reviewed_release_genres import validate as validate_releases
    validate_releases(value.get('releases',{}))
    return value


def styles(release, value):
    ids=release.get('artist_ids') or []
    if not value or len(ids)!=1:return []
    item=value['artists'].get(ids[0])
    if not item or normalize_identity(item['name'])!=normalize_identity(release.get('artist') or ''):return []
    return [{'label':label,'scope':item['scope'],'confidence':item['confidence'],'audited':True,'source_url':item['source_url']} for label in item['labels']]
