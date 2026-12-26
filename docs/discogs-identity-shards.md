# Discogs identity shards

The preview's normal daily run checks up to ten necessary private artist-ID shards after
master-shard hydration. It uses only one-to-one MusicBrainz-to-Discogs URL
crosswalks, checks the MusicBrainz canonical name and rejects conflicting IDs.
Matches and negative attempts persist until the snapshot or artist name changes;
provider failures retain existing
evidence and back off for an hour. MusicBrainz's existing live relationship
lookup remains a fallback. The 2026-12-01 generation contains 1,257,509 links,
46,835,108 compressed bytes in 16 shards, with a 2,939,695-byte largest shard.

Rebuild only when the snapshot becomes materially stale. Obtain the publisher's
pinned, CC0 `musicbrainz` artist Parquet and `musicbrainz-discogs-links`
`artist_keys.parquet`, verify their published SHA-256 digests, then invoke
`engine.discogs_crosswalk_shards.build(mb_path, links_path, date, directory,
mb_sha256=..., links_sha256=...)`. Publish the resulting validated manifest with
`engine.discogs_shards.publish(adapter, directory, manifest, kind='artist-links')`
and atomically replace `preview/discogs-crosswalk-shards.json` only after all
shards are verified. Preserve the previous release for rollback. No full
Discogs release dataset is fetched in routine preview runs.
