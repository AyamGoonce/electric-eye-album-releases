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

The eventual automatic schedule has a single root: the existing 04:17 UTC
private core refresh. Replace the two independent downstream crons with
completion events. Preview accepts only a successful completed scheduled
refresh on main from this repository; production accepts only a successful
automatic preview resulting from that chain on main from this repository.
Manual preview does not trigger automatic production; manual production still
requires the existing activation input and publication-enabled variable.
Concurrency groups and nonforce atomic branch publication remain.

The independent recovery job of the scheduled refresh transfers only a
generation fingerprint and public run/repository/head/attempt identifiers in
one tiny immutable v4 receipt artifact, retained three days. Preview downloads
the exact successful triggering run attempt using the existing GitHub token
and actions:read, verifies event provenance and six-hour freshness, and
refuses a different current private generation. After preview validation and
successful immutable branch push, it transfers a digest-only receipt binding
the runtime generation, exact preview commit and validation stamp checksum.
Production retrieves that exact upstream run receipt, verifies provenance,
recovers the same verified current generation, reads all input data from the
exact committed preview revision and checks no later preview stamp superseded
it. No raw runtime state, credentials, personal metadata or copyrighted
provider payloads are transferred. The publisher validates export and exact
generation digests, cache digests and upcoming identity/genre projection before
moving the production pointer. A duplicate/replayed event cannot publish a
different generation; unchanged output produces no git commit. The chain's
two workflow_run levels are within GitHub's documented limit. Official
references: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run
and https://docs.github.com/en/actions/tutorials/store-and-share-data .

## Coordinated rollout

1. Finish the separate +82 actual preview and main/production promotion.
   Nothing in this branch touches those live refs.
2. On idle workflow branches, stage exact reviewed source/validator/tests on
   main first (support all new cache keys but not enable new workflow gates
   yet), then the matching source on test-publication. Use leases and do not
   overwrite other concurrent source, cache or public-data commits.
3. For an isolated hosted rehearsal, the intermediate staged workflow
   revision in commit 0661506dc5cdd3842955d23fb69043096e5bf20e uses the original
   cron/manual preview trigger and produces a validation stamp with no
   production workflow change required. This demonstrates real cache,
   reviewed bindings and public preview coverage before the final
   orchestration change; repeat after final stamp schema if needed.
4. Only when the deployed source is identical and the rehearsal passes,
   atomically replace all three default-branch workflow definitions from
   this isolated branch (private refresh, preview, production). Do not
   enable a chained preview before the refresh receipt producer exists.
   Ensure no active/queued legacy job before switching. The next normal
   scheduled private refresh automatically invokes both guards in sequence.
   Verify the exact upstream run/artifact receipts, digest-matching hosted
   preview and actual production immutable asset. Old public calendar remains
   accessible if a provider or any validation stage fails. No direct writes
   to production or manual trigger to bypass the validated chain.

## Validation

Tests cover new release artist inheritance with expired anchor, stable identity
and date checks, ambiguous/conflicting IDs and stale review invalidation, exact
album evidence overriding artist fallback, manual genre locks, cache and merge,
future priority, provider outages/negative retry and preservation of old
positive results, and immutable preview input/generation/genre-cohort mismatch
guards. This is a staged code change, not verification of live metadata or
new coverage. The exact number of reviewed artist bridges is determined only
from the actual validated private core inventory on the next hosted preview.
