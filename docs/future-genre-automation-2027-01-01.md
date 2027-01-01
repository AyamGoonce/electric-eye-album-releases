# Automatic genre discovery for future releases

This staged change builds on the reviewed +82 candidate, not on production. It
does not claim the earlier manually researched entries generalize by artist
name. The existing daily isolated preview already invokes the persistent
Wikidata, historical, Wikipedia factual, Discogs master/identity shard,
DBpedia, Electronic Music Knowledge and AcousticBrainz maintenance flow for
new forthcoming candidates and unresolved retained candidates. Source budgets,
permissions and metadata loss guards remain intact. New entries enter the
same discovery pipeline before publication, not as a separate manual project.

## Additions

* One bounded exact Wikidata (CC0) album genre batch per scheduled preview,
  default 30 release groups (maximum 50). A result must be unique for P436
  MusicBrainz release-group ID, have one performer whose P434 MusicBrainz
  artist ID matches the sole core artist, and have the exact normalized album
  title. Only the explicit supported P136 genre labels are used, not artist
  name searches. Exact album results precede artist fallbacks; existing manual
  and previously established exact album evidence take precedence.
* Positive and negative album facts persist by stable identity. Unknown or
  ambiguous results remain blank, reviewed after 30 days or immediately when
  identity changes. A transport/invalid-response failure preserves the old
  cache and backs off one hour; an older successful identity/genre result
  cannot be silently replaced by incomplete/conflicting provider data.
* The 31 reviewed artist-scope sources originally applied only to their exact
  individual release records. On each future preview a validated MusicBrainz
  core release-group with the exact original reviewed artist/name/title/date
  and single canonical artist UUID creates a durable bridge to that source
  record. No new source content is downloaded. The bridge consists solely of
  reviewed record UUID, CC0 artist UUID, source-review fingerprint and status.
  It survives expiration of the anchor and is used only when a future
  independent core release has the same stable artist UUID and normalized
  artist name, only if no stronger genre evidence exists. Conflicting
  identities and disagreements between reviewed artist sources are withheld.
  A changed/deleted review invalidates stale bridges; no name-only matching or
  automatic reinterpretation of album-specific labels as artist labels.
* Fresh candidates receive priority in bounded Wikidata artist and exact
  album queues, with an older due job reserved when budget permits. Existing
  provider budgets remain bounded (not a promise to classify every candidate).
  Aggregate prepublication audit reports evaluated, still unclassified,
  unavailable core identities and new releases still unclassified. Every
  remaining blank is intentionally uncategorized and eligible for future
  provider retry; provider rights or identity gaps are not guessed.
* New cache sections contain only existing approved CC0 and Electric Eye
  editorial-reviewed binding evidence. The actual existing cache file is
  reused: preview and production read the same genre cache. No new source
  registrations, credentials, raw provider responses, audio or restricted
  scraping. The full Discogs release-dump module would require a multi-GB
  retrieval; that is not added to daily publication. Master/identity shards
  and existing retained fact caches remain the authorized bounded route.

## Delayed-job publication guard

The current workflows are independently scheduled. A production run can
previously recover a new private checkpoint and consume yesterday's preview
genre cache before today's preview has run. The isolated preview workflow now
commits an additional validation stamp in the same commit as its checksummed
immutable asset, pointer and cache files. The stamp contains only digests of
the verified private export, the public preview asset, the four exact
enrichment inputs (genre/Apple/Electric Eye/reviewed), and aggregate genre
maintenance diagnostics. The production scheduled and confirmed manual paths
read the same preview commit and require the exact matching verified private
export, all four input digests, the immutable preview asset digest and the
same upcoming release IDs/artist/title/date/genre values/scope/status before
any production asset changes. Normal expiration is allowed. Rollback retains
its independently approved immutable-asset path. Missing or stale preview,
partial cache writes, source changes or a mismatched release cohort fail
closed, leaving the previous validated production calendar intact.

No extra cron or trigger is added, so this guard cannot create duplicate
publish jobs. If GitHub fires production before preview the old production
remains intact until the next successful scheduled/retried publication. A
completion-trigger chain can be considered separately if scheduled job delays
continue; it is not needed to prove that unprocessed entries cannot slip into
production. The existing refresh/preview/production daily schedule and manual
approval/rollback controls are unchanged. Workflow edits must be promoted
only after a hosted rehearsal and in coordination with the existing +82
publication. The preview code and main production code must understand the new
cache keys together. Do not copy caches, public assets or state between branches
manually; do not deploy the isolated branch directly.

## Validation

Tests cover new release artist inheritance with expired anchor, stable identity
and date checks, ambiguous/conflicting IDs and stale review invalidation, exact
album evidence overriding artist fallback, manual genre locks, cache and merge,
future priority, provider outages/negative retry and preservation of old
positive results, and immutable preview input/generation/genre-cohort mismatch
guards. This is a staged code change, not verification of live metadata or
new coverage. The exact number of reviewed artist bridges is determined only
from the actual validated private core inventory on the next hosted preview.
