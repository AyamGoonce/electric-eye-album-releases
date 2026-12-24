"""Read-only, identity-bound genre evidence from the persistent Wikidata cache."""
import re
from collections import Counter

from engine.genre_cache import VARIOUS_ARTISTS
from engine.identity import normalize as normalize_artist
from engine.genres import STYLE_MAP, normalize as normalize_genre

# Wikidata sometimes returns a bare Q identifier when label resolution fails.
# This reviewed mapping applies only to Wikidata genre evidence, never names or
# arbitrary source text. https://www.wikidata.org/wiki/Q3071
CONCEPT_LABELS = {"Q3071": "punk rock"}


def style_label(value):
    return CONCEPT_LABELS.get(value, value)


def artist_styles(artist_ids, cache, artist_name=None):
    if not isinstance(artist_ids, list) or len(artist_ids) != 1 or artist_ids[0] == VARIOUS_ARTISTS:
        return []
    entry = (cache or {}).get("artists", {}).get(artist_ids[0], {})
    entity = entry.get("entity")
    labels = entry.get("labels")
    if (entry.get("status") != "matched" or not isinstance(entity, str) or
            not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", entity) or
            not isinstance(labels, list)):
        return []
    # A Wikidata entity claimed by multiple MusicBrainz IDs is ambiguous even
    # when each individual lookup returned exactly one entity.
    if sum(other.get("status") == "matched" and other.get("entity") == entity
           for other in (cache or {}).get("artists", {}).values()) != 1:
        return []
    historical = (cache or {}).get("historical", {}).get(artist_ids[0], {})
    if (historical.get("entity") == entity and isinstance(artist_name, str) and
            isinstance(historical.get("identity_name"), str) and isinstance(historical.get("wikidata_name"), str) and
            normalize_artist(artist_name) == normalize_artist(historical["identity_name"]) and
            normalize_artist(artist_name) != normalize_artist(historical["wikidata_name"])):
        return []
    evidence = [{"label": style_label(label), "scope": "artist", "audited": True,
                 "source_url": entity} for label in labels
                if isinstance(label, str) and label.strip()]
    if (historical.get("entity") == entity and isinstance(artist_name, str) and
            isinstance(historical.get("identity_name"), str) and isinstance(historical.get("wikidata_name"), str) and
            normalize_artist(artist_name) == normalize_artist(historical["identity_name"]) == normalize_artist(historical["wikidata_name"])):
        albums = historical.get("albums", [])
        # Two distinct solo albums must independently support the same exact
        # genre. Historical evidence remains artist-level, never album-level.
        counts = Counter(label for album in albums for label in set(album.get("labels", [])))
        evidence.extend({"label": style_label(label), "scope": "artist", "audited": True,
                         "source_url": entity} for label, count in counts.items() if count >= 2)
        # Distinct styles may support the same umbrella. Count an umbrella at
        # most once per solo album, so repeated statements do not amplify it.
        families = Counter()
        for album in albums:
            mapped = set()
            for label in album.get("labels", []):
                if isinstance(label, str):
                    mapped.update(STYLE_MAP.get(normalize_genre(style_label(label)), set()))
            families.update(mapped)
        evidence.extend({"label": family, "scope": "artist", "audited": True,
                         "source_url": entity} for family, count in families.items()
                        if count >= 2 or (len(albums) == 1 and count == 1))
    return evidence
