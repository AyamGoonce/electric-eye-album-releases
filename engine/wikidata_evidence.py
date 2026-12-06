"""Read-only, identity-bound genre evidence from the persistent Wikidata cache."""
import re

from engine.genre_cache import VARIOUS_ARTISTS


def artist_styles(artist_ids, cache):
    if not isinstance(artist_ids, list) or len(artist_ids) != 1 or artist_ids[0] == VARIOUS_ARTISTS:
        return []
    entry = (cache or {}).get("artists", {}).get(artist_ids[0], {})
    entity = entry.get("entity")
    labels = entry.get("labels")
    if (entry.get("status") != "matched" or not isinstance(entity, str) or
            not re.fullmatch(r"https://www\.wikidata\.org/entity/Q[1-9][0-9]*", entity) or
            not isinstance(labels, list)):
        return []
    return [{"label": label, "scope": "artist", "audited": True,
             "source_url": entity} for label in labels
            if isinstance(label, str) and label.strip()]
