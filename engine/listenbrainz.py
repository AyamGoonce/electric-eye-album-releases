"""Parse the public ListenBrainz fresh-releases response."""
from datetime import date
from uuid import UUID


def parse_fresh_releases(payload):
    releases = payload.get("payload", {}).get("releases")
    if not isinstance(releases, list):
        raise ValueError("Missing fresh releases array")
    rows = []
    seen = set()
    for release in releases:
        if release.get("release_group_primary_type") != "Album":
            continue
        if release.get("release_group_secondary_type"):
            continue
        group_id = str(UUID(release["release_group_mbid"]))
        if group_id in seen:
            continue
        artist = str(release.get("artist_credit_name") or "").strip()
        title = str(release.get("release_name") or "").strip()
        raw_date = str(release.get("release_date") or "")
        if not artist or not title:
            raise ValueError("Missing fresh release identity")
        if len(raw_date) != 10:
            continue
        try:
            date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError("Invalid fresh release date") from exc
        artist_ids = [str(UUID(value)) for value in release.get("artist_mbids", [])]
        tags = release.get("release_tags") or []
        if not isinstance(tags, list) or len(tags) > 200 or any(not isinstance(tag, str) or not tag.strip() or len(tag) > 200 for tag in tags):
            raise ValueError("Invalid release tags")
        seen.add(group_id)
        rows.append({
            "source_id": group_id,
            "release_group_id": group_id,
            "artist": artist,
            "title": title,
            "date": raw_date,
            "artist_ids": artist_ids,
            "release_type": "album",
            "verification": "candidate",
            "source_url": "https://musicbrainz.org/release-group/" + group_id,
            "genre_hints": list(dict.fromkeys(tags)),
            "genre_hint_scope": "album",
            "genre_hint_source_url": "https://api.listenbrainz.org/1/explore/fresh-releases",
        })
    return rows
