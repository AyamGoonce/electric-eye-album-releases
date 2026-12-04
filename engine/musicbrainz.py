"""Parse MusicBrainz core release-group metadata; no network calls on import."""
from datetime import date
from uuid import UUID

def parse_page(payload):
    groups = payload.get("release-groups")
    if not isinstance(groups, list):
        raise ValueError("Missing release-groups array")
    rows = []
    for group in groups:
        if group.get("primary-type") != "Album":
            continue
        if group.get("secondary-types"):
            continue
        gid = str(UUID(group["id"]))
        title = group["title"].strip()
        credits = group.get("artist-credit", [])
        artist = "".join(c.get("name", c.get("artist", {}).get("name", "")) + c.get("joinphrase", "") for c in credits).strip()
        if not title or not artist:
            raise ValueError("Missing title or artist")
        raw = group.get("first-release-date", "")
        try:
            if len(raw) != 10:
                continue
            date.fromisoformat(raw)
        except ValueError:
            raise ValueError("Invalid full release date")
        rows.append({"source": "MusicBrainz", "source_id": gid,
                     "release_group_id": gid,
                     "artist": artist, "title": title, "date": raw,
                     "artist_ids": [str(UUID(c["artist"]["id"])) for c in credits if c.get("artist", {}).get("id")],
                     "release_type": "album", "verification": "candidate",
                     "source_url": "https://musicbrainz.org/release-group/" + gid})
    return rows
