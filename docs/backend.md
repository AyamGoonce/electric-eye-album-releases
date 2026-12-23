# Backend state, assessment and export

This backend is independent from Blogger and from final editorial selection.
It discovers and retains candidates, reconciles source observations, applies
reviewed evidence, assigns configurable assessment bands and emits a complete
integration export. It does not publish or filter the inventory.

## Build command

Given a healthy unified-shadow artifact:

```sh
python -m engine.backend \
  --shadow shadow-all.json \
  --checkpoint-root backend-checkpoints
```

Optional arguments select the registry, assessment policy and reviewed
enrichment evidence files. `--resolutions` selects the reviewed research
decisions file. `--metadata-cache` and `--label-mappings` select cached
release-level metadata and exact reviewed label aliases. The command refuses to advance state if any active
source is partial, failed, deferred, missing an adapter or otherwise unhealthy.
It also rejects an unexpected zero-yield regression when a reviewed live
baseline previously established a populated feed or structured candidate set.
`not_qualified` registry entries are retained in source-health output but are
not collected.

For a future production run, `--mode retained` allows a limited number of
unhealthy qualified sources only when a previously verified checkpoint exists
and each affected source has a prior successful run.
At most ten percent of qualified sources (or one source, whichever is greater)
may fail. Partial rows from affected sources are discarded, retained observations
remain in inventory, and their health is marked failed. Invalid checkpoint,
invalid history, widespread failure, incomplete registry coverage, and invalid
exports still fail closed. Strict mode remains the default for qualification.
Retained source health escalates to a warning after seven days and critical
after thirty days; age never deletes the retained observations.

`docs/production-publication.yml.template` is inert outside `.github/workflows`.
It specifies one daily schedule and manual dispatch with a shared job and
non-cancelling concurrency. The manual mode can select full collection,
enrichment-only or validation-only. It restores a verified runtime bundle,
then prepares a replacement artifact only after tests and backend validation.
The first run requires a valid seed artifact; artifact retention is 90 days,
so backups and availability must be established before activation. Publication
destination and atomic promotion are deliberately not implemented. This is not
an activated production workflow.

For isolated publication rehearsals, `python -m engine.publication publish
--checkpoint-root <checkpoint-root> --publication-root <local-directory>`
verifies the current checkpoint, writes an immutable content-addressed export
and immutable manifest, verifies both, then atomically replaces `current.json`.
It rejects empty upcoming inventories, loss of prior stable identities without
redirects, and a drop greater than 50% when at least ten previously upcoming
releases are still due. The baseline is recalculated at the candidate date so
normal expiration is not treated as collapse. Date comparisons use Paris time.
`verify --publication-root <local-directory>` validates the current pointer;
`rollback --publication-root <local-directory> --generation <sha256>` validates
and promotes an earlier immutable manifest. A filesystem lock serializes local
writers. Generations are retained until an explicit future retention policy.

These are local filesystem guarantees, not a deployed hosting adapter. Any
future remote publisher must separately implement serialized writes, durable
storage, conditional/atomic pointer promotion and post-upload verification.
The inactive workflow does not yet provide those guarantees.

`python -m engine.runtime_bundle capture --bundle-root <directory>
--checkpoint-root <checkpoint-root> --genre-queue <queue.json>` snapshots the
verified current checkpoint together with genre queue/cache, release metadata
cache and Electric Eye snapshot into a checksummed immutable local bundle.
`verify --bundle-root <directory> --generation <sha256>` validates every
file and the checkpoint's cross-file consistency. `restore --bundle-root
<directory> --generation <sha256> --destination <new-directory>` restores
the bundle without overwriting existing state. The restored checkpoint and
caches live in `checkpoint/` and `cache/` respectively; subsequent commands
must point to those paths explicitly. Bundle transport, remote retention and
the production workflow's backup/restore integration remain unfinished.

## Persistent inventory

Inventory schema version 1 stores:

- stable canonical record IDs;
- permanent redirects from provisional IDs retired by authoritative merges;
- authoritative release-group identity where available;
- stable per-provider observation IDs;
- complete current source evidence and first/last-seen timestamps;
- append-only date-change history;
- latest run health and last successful run for every source;
- a durable research queue with occurrence counts and resolution state.

Records merge automatically only when observations share an explicit
authoritative release-group identifier. Exact normalized artist/title/type
similarity without that identifier creates a `possible_duplicate` research
item and never silently merges records. Missing rows, failed sources and source
disappearance never imply deletion, cancellation or postponement.
When a provisional record later gains an authoritative group already represented
by another record, its observations and date history are consolidated, its old
ID becomes a permanent redirect, and reviewed evidence keyed to that ID follows
the redirect.

Incomplete album announcements use stable source-URL research identities.
Repeated observations increment their occurrence count while preserving the
original `first_seen`. A manually resolved research entry retains its
resolution if the issue reappears.

Reviewed queue decisions live in `data/research_resolutions.json`, not in an
immutable checkpoint. Each entry identifies a queue ID, sets `resolved` or
`dismissed`, and records a typed, timezone-stamped review note with optional
record or source evidence. Unknown queue IDs, unknown record IDs and malformed
decisions fail the build. Applying the file after reconciliation makes the
decision reproducible and ensures that a recurring observation cannot silently
reopen reviewed work.

## Enrichment evidence

`data/enrichment_evidence.json` is keyed by stable inventory record ID. Each
entry may contain:

```json
{
  "record-id": {
    "dates": [
      {
        "kind": "official_release",
        "date": "2027-01-15",
        "origin_id": "label.example",
        "source_url": "https://label.example/release",
        "territory": "worldwide",
        "authority": "primary"
      }
    ],
    "styles": [
      {
        "label": "jazz-funk",
        "scope": "album",
        "audited": true,
        "source_url": "https://label.example/release"
      }
    ],
    "editorial": [
      {
        "category": "career",
        "strength": 1,
        "audited": true,
        "source_url": "https://evidence.example/artist"
      }
    ],
    "override": "include"
  }
}
```

Discovery dates are not verification evidence. A date becomes verified only
under the explicit independent-origin rules in `engine.verification`. Registry
genre families are nonbinding hints; they never become confirmed album or
artist genres. Unknown style labels remain visible for taxonomy review.

Genre maintenance is independent of discovery. Run
`python -m engine.genre_cache --export <checkpoint>/export.json --max-requests 25`
to fill the persistent identifier-keyed cache using MusicBrainz structured
genres. Requests are spaced by at least 1.1 seconds and failures remain
retryable. Album and single-artist IDs are alternated; the Various Artists ID
and ambiguous multiple-artist credits never supply artist fallback genres.
Only genre entries with at least two net community votes are accepted, and only
exact recognized style mappings classify. These community metadata assertions
are evidence, not editorial review or a guarantee of accuracy. Album and artist
source URLs appear in schema-5 `genre_evidence`; the cache retains retrieval
timestamps. Existing retained Wikidata and source-native album observations
continue to contribute their own typed evidence. Empty cache entries are kept
to avoid repeated requests; entries become eligible for refresh after 90 days
by default, configurable with `--max-age-days`.

For incremental maintenance, `python -m engine.enrichment_queue --export
<checkpoint>/export.json --queue <durable-path>/genre-queue.json --budget 25`
creates or resumes a queue keyed by release-group and artist IDs. It seeds
from the existing cache, prioritizes due jobs and nearer release dates, applies
exponential failure backoff, and records errors. Empty results retry after
seven days near release or 30 days otherwise; positive results refresh after
90 days. Inactive identifiers are retained but are not queried. Each request
checkpoints the cache and queue separately; an interruption between those
writes can repeat at most the last lookup. Both files need durable storage in
the future production workflow. The inactive template carries the queue and cache in its bundled artifact;
its remote retention and publication behavior still require deployment design
and isolated workflow validation.

`.github/workflows/shadow-runtime.yml` is a manually dispatched, non-publishing
rehearsal. It can bootstrap from a healthy `unified-shadow` artifact or resume a
previous `runtime-state-shadow` artifact, process three bounded enrichment
requests, verify a local publication and upload a three-day state artifact.
It does not activate the daily production template or establish durable backup.
`python -m engine.source_diagnostic --source <exact-name>` runs one qualified
source without changing inventory and reports its strict health result. The
manual `shadow-source.yml` workflow exposes the same diagnostic in GitHub and
shares the full-shadow concurrency group.

`engine.apple_match` contains a conservative matcher for Apple Search API
results. It requires a separately verified Apple artist ID,
matching artist and album names, a matching exact date and storefront, and a
unique original album result. It rejects short track lists, track-specific
links, multi-artist credits, reissues and editions until they can be resolved
reliably. Bounded cached searches can use independently verified MusicBrainz or
Wikidata identity crosswalks. Links use the French storefront, `l=en`, and the
configured affiliate token. Verified matches, artwork provenance and display
conditions are retained in the standard export; the owner handles compliant
frontend presentation.

`python -m engine.diagnostics --checkpoint-root <checkpoint-root>` reports
overall and dated-upcoming genre coverage, evidence scope, unresolved identity,
per-source contribution and retained-observation health. Supply
`--previous-checkpoint-root` to compare stable IDs and classification changes.
Genre counts are overlapping, and source counts are not additive because a
release may have observations from multiple sources.

Electric Eye artist evidence comes from a read-only snapshot of the concert
project's reviewed mappings, identity overrides and published artist index.
The daily preview workflow resolves both branch tips, fetches commit-pinned
source documents and refreshes the snapshot before enrichment. Validation or
network failures retain the previous snapshot, and reviewed identity bridges
and retry state survive compatible updates. A published direct-article Apple
payload can independently corroborate a verified Apple artist ID; only a
unique, distinctive subject with a high-confidence exact match is accepted.
The existing projection reevaluates all forthcoming releases, including those
with Apple links. No concert-calendar files are written. A manual offline
snapshot remains available with:

```sh
python -m engine.electric_eye --concert-repo /path/to/idf_concert_calendar \
  --source-ref <reviewed-commit> --index-ref <published-index-commit>
```

The cache records both commit hashes and reviewed evidence. Exact names and
index aliases require a unique match; conflicting MusicBrainz IDs and ambiguous
identities are rejected. Name-only matches and their styles are provisional
hints, while matching MusicBrainz IDs can support an artist classification.
An Electric Eye artist URL is exported for a confirmed identifier or the
existing conservative distinctive-name rule when the published index records
a direct or reviewed article association. Published-payload identity bridges
require a matching verified Apple artist identifier and a single exact subject.
Combined concert-display genre buckets are not split into invented genres.
Schema 6 exports the Electric Eye artist URL when present, match details and
genre classifications with album/artist scope, source and confidence level.
The cache is bundled: backend builds never access the concert repository.
ListenBrainz release tags are retained as provisional album-scoped observations
with the API endpoint as provenance; a tag alone does not confirm a genre.
`python -m engine.reenrich --checkpoint-root <checkpoint-root>` re-evaluates
cached evidence without discovery or altering source run timestamps. It also
updates date-driven expiry using the current Paris date.

The optional MusicBrainz archive importer streams the release-group member and
enforces configurable scan, output and line-size limits. A malformed record or
reached limit returns partial status; the CLI then exits nonzero and leaves its
previous output untouched. It has only been tested with synthetic archives and
is not an enabled source or a substitute for provisioning the upstream dump.

## Owner-authored releases

`python -m engine.manual_entries --checkpoint-root <checkpoint> --entry <entry.json>
--metadata-cache <runtime>/cache/release-metadata-cache.json --genre-cache
<runtime>/cache/genre-cache.json --electric-eye-cache <runtime>/cache/electric-eye-cache.json
--wikidata-cache <runtime>/cache/wikidata-genre-cache.json --apple-cache
<runtime>/cache/apple-cache.json` creates a verified, atomic checkpoint using
the existing runtime caches. The JSON is a complete replacement record, not a
patch: `schema_version` is 1; `artist`, `title` and ISO day-precision `date`
are required. The printed `manual_id` must be included as `id` on revisions.
Optional fields are `release_type`, `source_url`, `genres` (album styles),
`override` (`auto`, `include`, `exclude`), `protected_fields`, `labels`, and `artwork`.
`protected_fields` is a list drawn from `artist`, `title`, `release_type`, `date`, `genres`, `labels`, and `artwork`;
omitting it protects all three for backward compatibility. A protected value
survives reviewed merges and later automated observations; conflicting manual
values fail closed. An empty list releases the locks and restores the latest
automated values if an automated observation exists. A `genres` lock selects
only the owner's supplied styles; an empty `genres` list deliberately blanks
the public genre, and releasing the lock restores automated evidence. Original
source observations and caches remain intact. `labels` and `artwork` locks
likewise select the owner's supplied values, including an intentional empty
list; artwork locks take precedence over Apple artwork in the preview.
Release the lock to restore automated metadata. A `date` lock controls expiry
and preview date selection; releasing it restores eligible automatic date
selection when available. It does not erase source date conflicts or assert
that the owner's date has independent verification. Each
label accepts `name`, optional `imprint`, `territory`, `catalogue_number`,
`catalogue_url`, `official_label_url` and `verified` (boolean). A verified
label requires an explicit evidence URL. Artwork entries contain `url` and
`usage_rights` (`link_only`, `licensed`, `public_domain`); reusable artwork
requires an explicit evidence URL. The owner is responsible for those rights
and verification assertions. Missing source URLs use the Electric Eye site
solely as the location of the owner's editorial assertion, not as third-party
corroboration. Input files are private administration data and are not
credentials; do not commit them to the public repository.

Records retain stable manual observation IDs and enter ordinary inventory,
export, enrichment, expiry and checkpoint recovery. Exact later discoveries
create a review queue item, not an automatic name-only merge. Apply the existing
reviewed authoritative-identity merge to consolidate them. The shadow runtime
also runs `python -m engine.manual_lookup --checkpoint-root <checkpoint> --budget 3`:
it searches MusicBrainz core release-group metadata, requires one exact
artist/title/type/day-date match and a non-truncated result, and records only a
review candidate. It never silently merges namesakes. Negative and failed
lookups are cached in the inventory with 30-day and one-hour retry intervals;
changing the manually entered identity invalidates the prior attempt. `auto` restores
normal editorial assessment; `include` and `exclude` are explicit owner
decisions and do not claim independent date verification. The isolated preview
accepts owner-authored albums without MusicBrainz IDs, and excludes explicit
manual exclusions. `preview/presentation-policy.json` accepts optional
`groups`, a list of lists of reviewed release IDs, as well as `separate` IDs.
Groups are reversible presentation-only aliases and require identical visible
metadata, release type, edition and catalogue numbers; conflicting records
fail closed. Provider URL and provider identity verification, and conflict
resolution beyond the identity fields above, are not yet implemented in this interface. The standard runtime caches supplied
to the command must be the current ones; a guard refuses promotion if unrelated
genres, genre evidence, labels, artwork, Apple data or artist links disappear.

## Record-label and artwork metadata

Label and artwork enrichment is additive and never an eligibility gate. The
build combines metadata exposed by a source, audited official-label source
identity, and `data/release_metadata_cache.json`. Cache lookups reuse stable
record IDs, MusicBrainz release-group IDs and Wikidata entity IDs; the normal
backend build performs no per-record network requests. Exact reviewed aliases
in `data/label_mappings.json` normalize names without fuzzy matching. Territory,
imprint and catalogue number remain paired, preserving regional issues and
reissues.

Every assignment is typed as `record_label`, carries provenance and has an
`official_source`, `verified_metadata` or `unverified` status. Distributor,
retailer and publication entities are rejected. Artwork carries provenance and
an explicit `link_only`, `licensed` or `public_domain` usage mode; a URL does
not imply permission to copy an image.
When duplicate assignments or artwork URLs are combined, all distinct source
provenance is retained. Conflicting artwork usage modes reduce to `link_only`
until rights are independently resolved.

MusicBrainz enrichment is a bounded, cache-first maintenance operation:

```sh
python -m engine.metadata_refresh \
  --export backend-checkpoints/<generation>/export.json \
  --cache data/release_metadata_cache.json \
  --max-requests 25
```

Only uncached release groups are requested, at most the configured budget, and
requests are spaced. Release-level label-info retains multiple labels,
territories and catalogue numbers. Cover Art Archive front-image URLs are
link-only metadata with MusicBrainz release provenance. Missing metadata never
removes a release.

## Configurable assessment

`data/editorial_policy.json` defines:

- policy version;
- in-scope genre families and release types;
- weights for audited evidence categories;
- thresholds for album, non-album and review bands.

Assessment bands are `high`, `review`, `low`, `research` and `excluded`.
They are backend metadata, not publication decisions. Unverified dates or
unresolved genres remain `research` regardless of score. Final calibration and
selection are intentionally deferred.

## Checkpoints and recovery

Each successful build creates an immutable, content-addressed generation:

```text
backend-checkpoints/
  CURRENT
  <timestamp>-<digest>/
    manifest.json
    inventory.json
    export.json
    releases.jsonl
```

The manifest records SHA-256 and byte length for every payload. Files are
written and synchronized in a temporary generation before an atomic directory
rename. `CURRENT` advances only after the generation verifies. A failed or
unhealthy build therefore leaves the previous generation addressable. Loading
`CURRENT` rechecks hashes, schemas, the exact inventory-to-export projection
and JSONL-to-JSON equality, and fails closed on tampering, cross-file drift or
partial writes.

Before reconciliation, the shadow artifact must cover the registry exactly and
its qualification state must match every entry: automated sources may not be
reported as `not_qualified`, and gated sources may not carry live results. This
prevents an older artifact from silently bypassing a newly qualified adapter.

If `CURRENT` itself points to a damaged generation, recovery is explicit:

```sh
python -m engine.recovery --checkpoint-root backend-checkpoints
python -m engine.recovery --checkpoint-root backend-checkpoints --repair-current
```

The first command reports the newest hash-valid generation without changing
state. The second atomically repoints `CURRENT`. Recovery skips corrupt or
partial generations and never deletes or rewrites checkpoint history.

## Export format

`export.json` schema version 7 contains (versions 4–6 remain readable):

- `generated_at` and `inventory_updated_at`;
- record, research and source counts;
- the complete `releases` array;
- the complete persistent `research_queue`;
- latest `source_health` for all registry entries;
- `record_redirects`, mapping retired provisional IDs to live canonical IDs.
- label and artwork coverage diagnostics, including verified-label and
  catalogue-number coverage.
- classified postponement, advancement and date-removal diagnostics.

Every release includes stable identity, release type and edition,
authoritative IDs, candidate dates, verification state, confirmed genres,
genre hints, unknown styles, explicit research reasons, assessment details,
first/last-seen timestamps, source evidence and date history. Unassessed and
low-assessment records are not filtered out. Reviewed evidence is schema-checked
and must reference a live or redirected record ID; malformed or orphaned
evidence fails the build instead of disappearing silently.

The label contract exposes `label_assignments` plus the integration-friendly
`record_label_names`, `official_label_urls`, `label_catalogue_urls`,
`catalogue_numbers`, `label_metadata_provenance` and
`label_verification_status` fields. Artwork is exposed as `artwork_urls` and
`artwork_provenance`; structured `artwork` entries retain their usage mode.
Fields remain empty, with status `missing`, when no
legitimate evidence is available.

`apple_music` is null unless a cached match passes independent identity and
current release/date checks. When present it includes the matched identity,
Apple album and artist IDs and affiliate URLs, identity provenance, and optional
artwork URL, provenance and usage condition. A verified Electric Eye artist
URL takes precedence when constructing a public artist link. `genre_evidence`
and `genre_classifications` distinguish artist/album scope and supported,
confirmed or provisional evidence. Cached Wikidata styles are supported
artist-level evidence, not proof of an album's genre.

Typed `date_evidence` retains the source, authority and territory of each date
claim. `territorial_dates` is the deterministic, de-duplicated projection for
integration consumers. A primary date claim for one territory is never silently
promoted to a worldwide date. Date history classifies initial assignment,
postponement, advancement and removal without treating a missing source as a
release-state change.

Inventory lifecycle is date-driven. A record becomes `past` only after every
current exact source date is earlier than the build date; source disappearance
does not cause expiry, cancellation or deletion. A later explicit postponement
reactivates the same stable record as `candidate`. Both states remain in the
complete export, with status totals reported in diagnostics.

Each exported source observation includes `seen_in_latest_run`. Retained
observations remain false after a source failure, partial disappearance or
empty complete run; they are not deleted or reinterpreted. Source-retention
diagnostics count current and retained observations plus records with no
observation seen in the latest run.

`releases.jsonl` contains the same complete release objects, one per line, for
batch consumers. Downstream website integration should consume this documented
schema or a separately versioned projection; it must not read internal state
files directly.

Reviewed Wikipedia identities for releases without MusicBrainz artist IDs are
stored in `data/reviewed_wikipedia_identities.json`. Each record-ID entry must
name the exact artist and Wikidata entity, carry two independent HTTPS
identity-evidence URLs on different hosts, a timezone-aware review timestamp,
and `reviewed_by: "Electric Eye Editorial"`. The reviewer must verify that
both sources actually corroborate the same artist; URL syntax alone is not
proof. Entries are record-specific and may be removed to revoke the mapping.
Existing identity-bound Wikipedia facts can be reused for another reviewed
record naming the same Wikidata entity and artist. Unreviewed names and
multi-artist records do not receive this fallback.
