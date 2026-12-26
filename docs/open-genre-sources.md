# Additional genre sources

The daily isolated preview enriches only releases already in the inventory.
Each source has its own compact cache, retry state and failure circuit. Only
identity-bound, mapped facts enter public output; existing genre-loss checks and
manual protections remain in force.

- **Electronic Music Knowledge**: the dataset publisher identifies the
  `artists` subset as derived from the Discogs data dump under CC0 1.0:
  https://huggingface.co/datasets/NaturNestAI/electronic-music-knowledge
  The adapter requests only that subset, by an independently verified Discogs
  artist ID, and retains only mapped genres and identity proof. It ignores
  labels, other subsets and non-Discogs rows. It queries at most three artists
  per run and caches positives and negatives.
- **DBpedia**: its documented 3.4+ extracted dataset is CC BY-SA 3.0 / GFDL:
  https://github.com/dbpedia/extraction-framework/wiki/The-DBpedia-Data-Set#license
  Only genre statements linked to uniquely verified Wikidata artist or album
  entities are used. Derived public classifications carry source URLs, article
  contributor-history links, an adaptation notice and the CC BY-SA 3.0 link.
  The DBpedia-derived genre data is available under that same licence; this
  notice does not change the licence of unrelated calendar data. Queries are
  batched; unsupported genres and ambiguous identities are omitted.
- **AcousticBrainz**: the project states that its hosted data is CC0:
  https://acousticbrainz.org/ . Its documented high-level endpoint returns
  classifier outputs keyed by MusicBrainz recording ID:
  https://acousticbrainz.readthedocs.io/en/latest/api.html . This is separate
  from the excluded non-commercial AcousticBrainz Genre Dataset. The adapter
  verifies the album release-group, release and credited recordings through
  MusicBrainz core data. It requires at least three high-confidence recording
  predictions with two-thirds agreement, marks the result strongly supported
  rather than confirmed, and retains only the mapped aggregate and recording
  IDs. It requests at most one album per run and backs off on errors. The
  service stopped collecting new data in 2022 and can have little coverage of
  forthcoming material. Bounded live probes on 2026-12-26 timed out; the
  MusicBrainz core endpoint also returned HTTP 503. These are provider
  availability failures, not permission to bypass access controls.

Source-specific cache entries must be included in the existing reviewed
private retention policy as `cache/wikidata-genre-cache.json#dbpedia`,
`#emk` and `#acousticbrainz` (full prefix for each). The base cache and all
other prior approvals remain unchanged. No raw provider responses or audio
are retained. Every Noise configuration is independent and unchanged.
