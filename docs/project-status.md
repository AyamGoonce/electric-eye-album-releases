# Project status

## Genre throughput and identity audit (2026-12-26)

Production run `51977862831` published 234 classified releases out of 485,
up from 231, with no prior genre, artwork, artist-link, album-link or label
loss. Resin Tomb and Philip Frobos gained Discogs classifications through a
verified Apple identity plus a distinctive exact album/year match and unique
Discogs ID; Delivery gained a classification from the existing CC0 EMK path.
The immutable production asset SHA-256 is
`e3b8d0b9bf9183e8e0f139f0810d0587b117c079c573541c609ac9c399a2dc31`.

The full-inventory audit initially found 254 unclassified releases: 242 had
one MusicBrainz artist ID, 226 had no Wikidata match, 157 had no exact-name
Discogs masters, and 97 had indexed masters. These categories overlap. All
33 eligible Apple-to-Wikidata bridges had already returned no match. A sampled
DBpedia check found 14 absent records and the rejected Point North collision.
Twenty-six bounded Apple catalogue requests under the revised identity policy
resolved five artists, two with immediately usable genres; three identity-only
crosswalks remain available for other sources. Provider backoff stopped the
MusicBrainz relationship batch after three total requests; 199 candidates
remained queued in hosted preview `51977680716`.

New and returning artists now enter the same scheduled cycle, while aliases,
expired candidates and cache reuse are handled in cohort diagnostics. The
EMK path retains earlier successes after an individual failure. Historic
AcousticBrainz recordings can supply separately attributed artist evidence,
but its API still timed out; no live AcousticBrainz classification has been
verified. The CC0 full dump is split into approximately 30 large archives;
its 85 MB sample is not a practical substitute for an indexed full corpus.
The hosted preview reported no new-release cohort in this run. Final hosted
preview and production suites passed 458 and 471 tests respectively.

## Licensed genre-source integration (2026-12-26)

Daily preview enrichment now includes the CC0 Discogs-derived Electronic Music
Knowledge artist subset, CC BY-SA 3.0 DBpedia artist/album facts, and CC0
AcousticBrainz recording predictions. Source rights and bounded retrieval are
documented in `docs/open-genre-sources.md`. A verified production publication
(`51966927634`) contains 485 releases, 231 classified, up from 229. DBpedia
added Ralph; Electronic Music Knowledge added Baby Berserk. No previous
classifications, artwork, artist links, album links or labels were lost.
Production SHA-256: `b2dcd1c9fb6b47760eaee1c714a7ada9d3caf78ac9809cf18c269779ac73af1d`.

The first preview incorrectly linked Point North to DBpedia's Points North.
Production was rolled back (`51965570469`), the bad generations were revoked
from both rollback allowlists, and commit `d1f8d12` added exact resource-name
checks and regression tests. Corrected preview run `51966754866` rejected the
match; the final public asset leaves that genre blank. AcousticBrainz timed
out on its bounded hosted request and remains scheduled with backoff; it has
not yet produced a public classification. The first hosted preview took 64
seconds and the corrected run 36 seconds, versus 22 seconds for a previous
preview run; provider latency varies. Final hosted preview and production
suites passed 449 and 462 tests respectively.

## Every Noise provisional adapter (2026-12-26)

The artist-genre retention fix `4a7b6ef` passed preview run `51945416802`
and production run `51945530216`; the checksum-verified production asset has
485 releases and 229 classified. The immediately preceding production
generation had the same counts and no retained-release genre losses.

Every Noise support is disabled by default and stores nothing in the public
preview cache. A bounded, memory-only pilot checked 17 existing verified
Wikidata identities: five had a unique P1902 crosswalk; four returned genre
labels and one matched the pre-existing exact taxonomy. The remaining 12 had
no verified Spotify crosswalk in that pilot; this does not establish that the
artists are absent from Spotify. No source response was retained or published.

The adapter provides direct-ID batches, existing-identity and MusicBrainz
relationship resolution, bounded retries, a separate source cache, purge,
and a publication-clearance gate. The optional `genre_maintenance` cache path
requires explicit private-retention review and refuses repository paths. It is
not wired into the hosted schedule or durable private bundle because source
retention permission has not been established. A defensible source-specific
private-retention and public-reuse basis, followed by retention-policy and
private-transport integration, is required before unattended persistent use
or publication. Source removal and rights changes must also account for older
immutable publication generations before enabling public output.

## Artist-level genre maintenance (2026-12-24)

Production run `51582246637` published 232 classified releases out of 495,
up from 230, with all prior classifications retained. Discogs broad-genre
fallback added Murry Hammond and Prima Queen. The independent public asset
SHA-256 is `89e67b4924ad76b17dd9b02580ebc5ca721ca265dd9a8519f103ed73d7b2d310`.
Preview runs `51581286266` and `51581516145` passed; the local suite passed
440 tests. Wikidata historical styles can support a shared umbrella while
remaining artist-level evidence. Verified Discogs IDs are now retained even
when an exact-name lookup has no masters; numeric disambiguation variants are
checked through the existing bounded shard cache and adopted only by ID.

The earlier 166 misses were exact-name index misses, not proof of absent
discographies. Eight additional Wikidata identity crosswalks have no exact-name
master; the first three-shard pass checked seven variants and found none, with
17 variants queued. The 263 currently unclassified releases comprise 145
exact-name misses without a verified crosswalk, eight with one, 96 with indexed
masters but no verified identity, and 14 without one usable artist ID. These
are diagnostic categories, not proof that artists or releases are absent from
Discogs. MusicBrainz returned an HTTP error after a bounded run; the observed
one-hour provider backoff is retained. The existing daily workflow continues
the queue under its three-shard and provider budgets.

## Discogs crosswalk and index maintenance (2026-12-24)

The 24 December scheduled Apple workflows completed; as of the first check the
scheduled private refresh, daily preview and production jobs had not yet run.
A single bounded MusicBrainz relationship attempt returned an HTTP error and
entered provider backoff. The current preview contains 495 forthcoming
releases, 227 classified. A batched Wikidata P434/P1953 crosswalk uses existing
unique artist entities, exact labels or aliases, and the CC0 master index;
identity conflicts and partial provider responses fail closed. Five identities
matched in a local replay, yielding three projected classifications. The daily
preview now runs this bounded crosswalk independently of MusicBrainz.

The existing verified December master dump was processed locally into 16
independently checksummed, compact CC0 shards: 82,516,348 bytes, 2,107,724
solo master records, 64 seconds and about 41 MiB peak memory. They are stored
as an immutable release in the existing verified private state repository, not
in Git history. An independent private-shard recovery reproduced an existing
artist index in 2.8 seconds. Daily maintenance can fetch at most three shards
for newly encountered artist names, retaining positive and negative results;
monthly source updates rebuild and verify the shards alongside the existing
dump refresh. The initial local backfill checked 155 absent names: none had a
master in this dump. Hosted run `51573529243` verified an independent shard
recovery; its first hydration safely retained the old index after rejecting
unusable source titles. Run `51574104046` validated the correction and added
two formerly unindexed names from two shards. The source index is cached
incrementally between monthly rebuilds, with bounded downloads and backoff.

The multilingual Wikidata crosswalk produced three additional classifications
in production run `51571505305`, bringing the current preview to 230/495.
An Apple-verified Wikipedia identity crosswalk is now reusable by the same
Discogs path, with identity conflicts rejected; no current indexed candidate
used that fallback in the local benchmark. The 265 unclassified releases
comprise 166 without usable December-dump masters, 79 indexed without a
reusable crosswalk, 14 indexed with an unresolved Apple identity, three with
an unresolved Wikidata identity, two with verified crosswalks but no genre
consensus, and one with no single artist ID. MusicBrainz returned an HTTP error
on one bounded retry; its queue and one-hour backoff are retained. The final
production validation is `51574294452`, asset SHA-256
`9b0c026f311474a3c61181d60c48d0b67012bc9642d8ce995fce8077a62f7c02`.
The 24 December scheduled private refresh and production runs had not appeared
as of the final check; publication used the latest verified private state.

## Electric Eye published-index synchronization (2026-12-23)

The daily preview refresh now reads the concert calendar source and published
artist-index revisions without writing to that repository. Snapshot validation
preserves compatible reviewed identity bridges and retains the last valid
snapshot on failure. For exact, unique indexed artists, a high-confidence
published article payload can corroborate an already verified Apple artist ID;
only the compact identity proof is retained. The projection rechecks every
upcoming release, including Apple-linked artists, and rejects loss of an
existing Electric Eye link. A local projection against published index
`49bc42420e93ffccef711454f60ee63f69e056c6` corrected four artist links with
no other release metadata changes. Hosted preview run `51425680636` refreshed
2,573 artist records, retained all 12 prior bridges, and independently
corroborated beabadoobee from the published direct-article Apple payload.
The four corrected artists are beabadoobee, Clap Your Hands Say Yeah, Bruce
Dickinson and The Molotovs. Production run `51425879967` published all four;
the independently retrieved public asset matched its SHA-256 and the preview.
It retains 496 releases, 227 genre classifications, 404 artworks, 199 artist
links (23 Electric Eye), 129 album links and five label records.

## Discogs targeted genre optimization (2026-12-23)

The existing daily Discogs maintenance now accepts a unique, explicit
MusicBrainz core Discogs relationship as artist identity evidence, independent
of Apple and Wikidata. It caches the core relationship, rejects identity
conflicts and respects a separate one-hour provider backoff. Prior unresolved
Apple attempts are reconsidered once under the revised policy; transient errors
still observe backoff. A single nonconflicting historical master can support an
artist-level genre; where specific styles lack consensus, a compatible broader
source genre can qualify. Editorial locks and publication loss guards remain.
The verified production asset has 496 releases and 227 genre classifications,
up from 213: ten Discogs-related gains (one MusicBrainz relationship and nine
Wikidata P434/P1953 crosswalks, including one single-master classification),
plus four independent Wikipedia gains. No published gain required the broader
genre fallback in this batch. The Wikidata crosswalk requires exact name or
alias, unique identity and unique Discogs ID; it remains guarded on reuse.
All 18 previously unresolved Apple-backed candidates were rechecked with no
new matches. The MusicBrainz queue resumed after its prior backoff but its
first request returned an HTTP error; the new one-hour backoff is persisted.
Preview runs 51415733390, 51415981691, 51417115232 and 51418574028 passed;
production run 51418859356 passed. The production asset SHA-256 is
`9a9c137887555635a43b43c93ab47b824c6f583bd2038b7dab50644bd7a8a2ff`.
Inventory, artwork, artist links, album links and labels were retained.

## Discogs dump enrichment (2026-12-23)

Discogs' official [dump landing page](https://data.discogs.com/) explicitly
licenses its Artist and Master Release dumps CC0. API terms are separate. The
December master (609.1 MB) and artist (480.1 MB) archives matched the official
SHA-256 checksums. A 44-second master scan found 133 exact artist-name
candidates among 303 unclassified releases, but no exact upcoming
artist/title/year match. Exact names alone were not accepted. Of 24 artists
with pre-verified Apple IDs, 19 independently matched at least two historical
Discogs titles and years in a bounded Apple catalogue benchmark. Eight of the
second 12 have a usable conservative genre consensus and project locally.

The selective reader, historical consensus, identity-bound cache, editorial
precedence and public projection are tested. The daily preview pipeline uses
up to ten Apple catalogue lookups for eligible unclassified artists against a
compact Discogs index, with persistent negative attempts and provider
backoff. A monthly check rebuilds the index from the official dump only when
a newer dataset is available; downloaded bytes must match its official SHA-256.
Prior classified evidence retains its source dataset version. Provider
failures keep the previous index and do not block unrelated publication.
A direct identity-checked album match takes precedence when its artist, exact
title and release year agree. Releases without MusicBrainz artist IDs can use
an independently verified exact Apple album/date identity with the same
two-title Discogs corroboration; neither path has yet produced a live gain.
The bulk index refresh and longer-term automated retries require hosted
observation; initial backfill does not imply complete identity coverage.

Production run 51411146661 and preview run 51411031899 validated 496 releases,
213 with genres (13 Discogs, all artist-level), 404 artworks, 199 artist links,
129 album links and five label records. The checksummed public release rows
are identical. The initial automated run 51410118755 completed in 49 seconds:
nine bounded Apple catalogue requests yielded nine unresolved results and
were cached. The compact targeted master index is 108 KiB; the initial local
master scan took 44 seconds. A separate offline artist-dump comparison found
three Wikipedia URL overlaps, two not already in the Apple-backed seed.
One MusicBrainz core crosswalk probe succeeded; the next returned HTTP 503,
so further core requests were stopped. Further independent identity
corroboration and the first actual monthly index refresh remain outstanding.

## Wikipedia factual genre enrichment (2026-12-23)

A bounded benchmark of the existing English-only research adapter resolved
10 of 20 selected unclassified artists. The new production path uses only
exact mapped genre labels from recognized musical-artist infobox fields or a
strict exact-name English lead sentence; it never retains article prose. It
checks a unique existing MusicBrainz-to-Wikidata identity against a Wikidata
label or alias, rejects conflicts, and records the language, source revision,
retrieval time, scope and CC BY-SA attribution. English, French, German,
Spanish and Japanese sitelinks are supported. MediaWiki requests are serial,
use maxlag, and persist provider backoff and unsuccessful attempts.

The first identity-checked batch resolved six unclassified releases (five
English and two French articles, with overlap); preview and production have
496 releases, 193 genres, 404 artworks and five labels. The hosted follow-up
encountered a MediaWiki API error and stored a one-hour backoff; no successful
evidence was discarded. Album-specific extraction now uses a release-group
and performer identity crosswalk, exact artist and album name corroboration,
revision credits, independent retry state and album-over-artist precedence.
One bounded identity benchmark found one album entity among 40 groups; no
album-level gain has yet been published. A separately cached, identity-safe
Apple-to-Wikidata path now supports artists whose MusicBrainz-to-Wikidata
crosswalk is missing: it requires a unique verified Apple ID, an exact
Wikidata label, and no conflicting MusicBrainz ID. It respects the shared
provider backoff and has not yet been exercised against the live provider.
For releases without a MusicBrainz artist ID, explicitly reviewed record
identities with two independent HTTPS sources can now use Wikipedia facts;
unreviewed names and multi-artist records remain excluded. No reviewed
no-MusicBrainz entries exist yet, so this path has no live coverage gain.
Further initial backfill remains pending the provider backoff. The daily
preview path budgets at most 40 identity checks, 20 artists and 20 album
groups.

## Cover Art Archive enrichment (2026-12-19)

The existing daily private refresh now checks a bounded batch of existing
release-group IDs against the official Cover Art Archive. It accepts a unique
community-approved front cover and its 500px URL, retains the actual source
release ID, and marks copyright permission as not established rather than
claiming a licence. Positives, negatives and temporary failures have bounded
retry intervals and provider backoff. Per-group and per-image exclusions are
reversible; matching older public assets are removed from rollback approvals.
Manual artwork locks and independent/Apple artwork are preserved. The public
field contract and owner-managed renderer changes are in
`docs/cover-art-contract.md`. A bounded real pass found 15 covers among 20
records without artwork; a five-record Apple-artwork sample found two archive
alternatives. Private cache generation `5c646d4da1eef08b65ab836493a7929ab60f8d45b9d37af66d98227216f2bbf9` was promoted with the guarded pointer. Preview runs `50505757298` and
`50506040722` passed; production runs `50505830931` and `50506108428` publish
the first validated state. Hosted private refresh `50506244572` then checked
20 more release groups and found 14 additional archive covers; independent
recovery succeeded. Preview `50506509309` and production `50506559242`
publish 144/450 primary artworks: 31 archive and 113 Apple, with two Apple
alternatives retained. A concurrent MusicBrainz core label refresh increased
label coverage from two to four. Publication does not establish copyright permission;
the owner-directed editorial usage basis and unresolved permission are
explicit in each archive record.

## Historical artist identity correction (2026-12-19)

The first hosted maintenance batch incorrectly matched Point North to the
historical recordings of Points North through an erroneous Wikidata identifier
crosswalk. The affected preview and production generations were rolled back
(`50502157440` for production), and the genre was removed. Historical
classifications now additionally require the inventory artist name to match
Wikidata's artist label exactly after canonical normalization; old unverified
historical cache entries are ignored until refreshed. Axelle Red and Helena
Deland were revalidated and remain classified. The Point North/Points North
collision and legacy-cache behavior have explicit regression tests. No
name-only classification or fabricated aliases are accepted.

## Identity-bound historical Wikidata genres (2026-12-19)

A bounded Wikidata CC0 query checked 40 uniquely identified artists with
unclassified upcoming releases. Two or more past solo albums sharing an exact
mapped genre now supply reusable artist-level evidence; album identities and
labels are retained, ambiguous artist crosswalks are rejected, and query
failures or truncated responses never overwrite evidence. The 30-day cache is
maintained through the existing scheduled preview workflow, with at most 40
artists per request. Initial preview: 450 releases, 173 genres (up from 171),
two labels, 115 artwork URLs, with no identity or metadata loss. Axelle Red
and Helena Deland gained the broad classification pop. This is artist-level
historical evidence, not an album-specific classification. Four focused
historical identity and retry tests and the full suite passed.

## Hosted label workflow and artwork handoff (2026-12-19)

Private refresh and independent recovery `50494742346` passed 367 tests;
two of 450 due MusicBrainz groups were examined, with no labels, before the
provider returned an HTTP error. One independent health request returned 503;
known cache facts were preserved. `50499819087` published the preview and
`50499898017` published production. Both independently verified assets contain
450 releases, 171 genres, two labels, and 115 Apple artwork URLs with identical
record IDs and metadata. No label or genre coverage gain is claimed.

One bounded Wikidata P436/P136 query found no genre-bearing matches among 40
unclassified release groups. A historical-discography query for 20 verified
artist identities found genre facts for two; this small benchmark was not
imported or generalized into artist labels. Search API lookup for one Apple
album did not establish pre-add eligibility; MusicKit `playParams` indicates
some playable tracks but does not itself confirm pre-add. No availability is
invented. The owner-managed renderer patch is in
`docs/blogger-artwork-patch.md`; the live Blogger page was not edited.

## Targeted core label and artwork projection (2026-12-19)

The scheduled private refresh now has a bounded (20 requests/day) MusicBrainz
release-group browse step. It joins only existing original inventory records
with one known date to official releases on that exact date, retains CC0 label
and catalogue facts in the private metadata cache, and preserves existing
facts and protected editorial labels. Empty and successful matches retry after
30 days; provider errors or incomplete responses stop the batch without
poisoning retry state. Core-only preview/production reads the verified bundle
cache and the retention gate distinguishes this narrowly validated CC0 cache
from arbitrary nonempty metadata. Production use requires the specific
`cache/release-metadata-cache.json#musicbrainz-core-labels` retention approval.
A local MusicBrainz attempt returned HTTP error before processing any record;
no live label gains have been verified yet. A synthetic end-to-end test covers
private bundle capture, retention enforcement and production projection.

Independently licensed/public-domain artwork now retains its usage condition
and provenance in the projection and is preferred over Apple artwork. Apple
artwork remains subject to its promotional badge condition. Apple documents
`playParams` for streaming availability in its authenticated MusicKit API,
but this is not proof of pre-add eligibility; no date-based pre-add inference
is made. Badge availability automation and renderer integration remain open.

## Release-level label dump join (2026-12-19)

`engine.mb_release_dump` streams an existing, SHA-256-verified MusicBrainz
release JSON archive, joins release-group IDs and exact inventory dates, and
retains only official releases and CC0 label/catalogue fields. It preserves
existing cache entries and rejects malformed scans, mismatched dates, bootlegs,
distributors and non-original inventory editions. A bounded live core API
check for Clap Your Hands Say Yeah — Burned matched US label CYHSY; this is a
parser demonstration, not published enrichment. The 2026-12-16 release dump
is 23.4 GB compressed, so a complete scan has not been run. This standalone
join is not wired into private state or core-only public projection: that path
currently rejects MusicBrainz-derived label assignments, and must be extended
with identity, permissions and retention guards before any publication.

MusicBrainz documents core JSON dump data as CC0, with annotations, genres,
ratings and tags excluded. Discogs directs data-dump licensing to its dump
landing page, which was inaccessible; general service terms cannot establish
commercial reuse rights for dump genre/style fields. No Discogs data was used.
Production baseline on 2026-12-19: 450 releases, 171 with genres, two with
labels and 115 with artwork; the new join has not changed those figures.

## Automatic enrichment check (2026-12-15)

The scheduled bulk, incremental and preview chain succeeded on December 14
(runs `49350488450`, `49390979819`, `49400306496`). The three enrichment
workflows are active at 03:23, 03:31 and 03:39 UTC daily, share the preview
publication lock and commit validated cache and preview changes together.
Their first scheduled executions have not yet appeared in GitHub history.
Manual validations `49490697745`, `49490807172` and `49490305372` succeeded;
no work was due and the preview remained at 474 releases, 175 genres,
180 artist links and 115 Apple albums/artworks. Production remains disabled.
The artist route uses identity-bound Wikidata discographies without requiring
MusicBrainz; the production workflow reads the current preview caches.
Diagnostics now distinguish artist search outcomes and new ambiguous album
matches; older rejected entries cannot be retroactively disambiguated.

## Independent artist resolution and genre evidence audit (2026-12-15)

The latest verified isolated preview asset is
`releases-3be0b493831041a689cdb1edd79a7f0c94bb2375200ef65f33f5f73efa429622.json`:
474 releases, 175 genre classifications (36.9%), 180 artist links (38.0%;
178 distinct artists), 18 Electric Eye links, 115 Apple album links/artwork
URLs, and two official label links. The prior baseline was 174 genres, 173
artist links/171 distinct, and the same album/artwork coverage. Apple links
retain French storefront URLs, a single affiliate token and `l=en`.

The previously interrupted run `49328845986` used existing identity-bound
Wikidata discographies instead of the unavailable MusicBrainz API: 20 artists
had two albums across 88 queried identities, 13 were searched and four
verified. Follow-up run `49487290153` used two bounded Wikidata queries and
six Apple requests, verifying three more artists without MusicBrainz. Negative
Wikidata discography results now have validated 30-day retry state; truncated
responses never establish a negative. Artist identity conflicts, album/title
corroboration and Electric Eye precedence remain guarded. Album retry run
`49487767336` searched the eight due candidates, found none and retained all
published metadata. Genre schema validation run `49488051555` passed.

The owner-controlled archive feed audit examined 1,615 returned titles out of
its reported 1,663 posts; feed pagination returned fewer items than requested
on some pages, so it is not a complete archive audit. It identified one
additional identity-corroborated genre: Lowland Brothers, from an owner-authored
article and independently checked album/artist evidence. Loose title matches
such as Delivery and Stone were rejected. Reviewed artist evidence now records
source, scope, classification and confidence; editorial locks still take
precedence. The temporary private diagnostic copies were removed after use.

The direct MusicBrainz artist API returned HTTP 503 on hosted and local
batches. A CC0 Discogs-derived third-party dataset benchmark returned four
exact-name candidates among unclassified artists, but no sufficient stable
identity proof; no matches were published. The official Discogs dump landing
page returned HTTP 403, and a documented independent CC0 API timed out; no
access restriction was bypassed. The MusicBrainz supplementary provider
remains disabled and disconnected until an explicit, applicable license is
received. The 85% genre target remains unmet: 299 releases have no public
genre; 294 releases have no artist link. Source permissions, provider
availability and lack of identity-safe evidence remain material limitations.

## Identity and owned-genre continuation (2026-12-14)

Isolated preview run `49324061166` published 474 releases in verified asset
`07f1812b59972c3bc05f14dbde6a43b35ce2704e1cd681fd1951067f45bf9087`.
It contains 174 genre classifications (36.7%), 173 artist links (36.5%,
171 distinct artists), including 18 Electric Eye and 155 Apple links, and
115 Apple album links/artwork URLs (24.3%). The baseline was 171 genres,
170 artist links, 13 Electric Eye links, and 115 albums/artworks. All 18
artists found in the eligible Electric Eye index are now linked: Wargasm was
corroborated with independently matched members; Delain and Saxon with
reviewed discographies; Gans and Knives with distinct artist identifiers,
owner articles and independently matched factual identity evidence.

Three newly classified releases use identity-bound, manually reviewed owner
articles (Ayron Jones, Wargasm and Knives); genre fallback respects protected
editorial overrides. Of 174 classified releases, 170 have mapped Wikidata
artist evidence, three have reviewed owner-authored artist evidence, and one
has retained editorial evidence. There are 300 unclassified releases across
292 artist identities. Overlapping identity groups include 58 with Apple
links, 50 with Wikidata identities, three with Electric Eye links, 285 with a
single MusicBrainz core ID and 15 without a sufficiently corroborated identity.

Apple album diagnostics: 115 verified, 153 not attempted, 110 not found in
search, 64 conflicting/unsupported, 15 identity unresolved and 17 temporary
failures. The direct album queue has no currently due candidates under its
retry rules. Artist-only run `49321585805` stopped at MusicBrainz HTTP 503
on the hosted runner after five requests; one subsequent bounded local batch
also stopped at MusicBrainz HTTP 503 after three requests, with no identities
resolved. Sanitized retry outcomes are retained on test-publication. Do not
repeat provider requests until its circuit-breaker retry interval and health
are satisfied.

`engine/licensed_genres.py` is a disabled-by-default preparation adapter: it
performs no network or file I/O and requires an explicit, current commercial
retention/publication grant and enablement before mapping supplied labels.
It is not connected to ingestion or publication and no supplementary data
was imported or retained. The 85% genre and 90% artist-link targets remain
unmet; 300 releases have no reliable genre and 301 have no artist link.
Full local suite: 353 tests. Production remains disabled.

## Bulk metadata recovery (2026-12-14)

The checksum-verified isolated preview run `49320107932` published 474 releases
in `releases-61261fd490644d5f40824c380f30d5b3a53f84c169137802b5e700d7ed6d1f3b.json`.
It contains 171 genre classifications (36.1%), 170 artist links (35.9%),
including 13 Electric Eye and 157 Apple links; 115 Apple album links and 115
artwork URLs (24.3% each); and two official label links. These correspond to
168 distinct linked artists out of 464 distinct artists. All Apple links in
the published asset have a single affiliate token and `l=en`. The 474-release
inventory was retained. The starting baseline was 169 genres, 84 artist links,
13 Electric Eye links, and 39 Apple album links/artworks.

Bulk identifier run `49315532667` queried 143 eligible cached Wikidata
identities in three requests, found 23 Apple IDs and published 21 new artist
links. A separate bounded French-storefront lookup returned all 21 published
IDs. Future bulk joins require French storefront verification. Five subsequent
direct Apple Search runs `49316337516`, `49317178381`, `49318068509`,
`49319285447` and `49320107932` processed 244 candidates at 3.1-second minimum spacing and
verified 76 exact artist/title/date album matches, retaining existing metadata.
An initial attempt `49316050625` failed before provider search on a transient
GitHub private-state HTTP 503; retry succeeded. Direct results are stored as
minimal identity and promotional metadata, not raw responses. They require a
single exact French album with matching artist and date; ambiguous candidates,
conflicting known IDs, and unsafe single-name/collaboration matches are
rejected. Verified artist IDs are reused for future releases. Separate daily
bounded artist-identity and direct-album workflows are configured but their
first scheduled runs have not yet been observed.

Artist-only run `49318959911` stopped at a provider HTTP error after seven
requests; four artists were attempted and none resolved. It does not
establish absence. The independent pathway requires two exact historical
MusicBrainz core/Apple album titles and years and does not require the upcoming
album to exist. Its later diagnostics identify the failed provider and status.
The current snapshot has 18 distinct artists present in the Electric Eye index;
13 are linked. Delain, Gans, Knives, Saxon and Wargasm remain unresolved.

Apple album diagnostics across the 474 releases: 115 verified, 153 not
attempted, 110 not found, 64 conflicting or unsupported, 15 artist identity
unresolved and 17 temporary failures. The genre maintenance queue has 184
resolved and 327 unresolved artist entries across its whole cache, not all
current releases. Two exact electronic taxonomy additions published two new
classifications. Missing genre evidence is not fabricated; 303 releases still
lack genres. A reproducible permitted estimate of MusicBrainz supplementary
tag yield is unavailable; `docs/genre-licensing-assessment.md` records the
licensing conditions and the upper bound rather than asserting an estimate.
The 85% genre and 90% artist-link objectives remain substantially unmet.

Main commits `1354e88` through `4c76350` implement the bulk join, direct
matching, scheduled maintenance, evidence reuse and identity conflict guards.
Full local suite: 346 tests. No production activation, Blogger change or
concert-calendar modification occurred.

## Launch sprint and guarded recovery (2026-12-14)

The weekly bulk workflow is active on default branch `main`, cron Monday 02:17
UTC, but its scheduled-run history remains empty; no cause was established.
Guarded manual run `49311705413` verified the 20261212-001002 dump, retained
505 private inventory records and promoted generation `8e4e12c7...`. The
post-bulk incremental refresh and independent recovery `49312942799` promoted
`f86fc874...`, retaining 505 inventory records. Preview run `49313139557`
published 474 current releases in checksum-verified asset
`83266a521e4b19fdda009881484da793ba36c53c8ddeec1063dc389d1822c969`.
The only two IDs absent from yesterday's 476 were dated December 13 and have
expired; 474 surviving IDs, 169 genres, 84 artist links, 13 Electric Eye links,
39 Apple albums/artworks and two official label links were retained.

The production code now reads the same three enrichment caches as preview.
Because this materially changed the production inputs, isolated rehearsal
`49313347659` staged 474 releases and independently verified checksum,
preview identities, metadata and guarded rollback. Production remains disabled.
Two existing Electric Eye links gained stronger member evidence in artist run
`49312066804`; eight provider errors blocked additional corroboration. A
circuit breaker now stops further attempts on 429/503. Five indexed single-word
artists still require corroboration.

A code-only backup in the private state repository was independently cloned
and checksum verified; the independently recovered runtime remains separate.
It does not include data or old Git history. Historical cleanup targets and
remaining specific rewrite approvals are recorded in
`docs/production-contract-and-remediation.md`. Historical exposure does not
by itself invalidate the independently cleared current projection. Before
activation, the owner must resolve applicable Apple promotional presentation
conditions (or omit that optional metadata), configure the separately managed
frontend and explicitly authorize production. Scheduler reliability and
historical cleanup continue independently; direct Apple matching and broader
genre/label enrichment remain future improvements.

## Enrichment restructuring progress (2026-12-13)

NOT READY FOR LAUNCH. The checksum-verified isolated preview run `49172594268`
published 476 releases in asset
`346180d6bbafbcff6bdd10a674ba860b43644b11f5958235a8649ba360d303b3`:
169 classified (35.5%), 84 artist links (17.6%), including 13 Electric Eye
links; 39 Apple album links and artwork URLs each (8.2%); and two official
label links (0.4%). The 466 distinct release artists include 18 in the
current authorized index snapshot, of whom 13 are linked. Single-word Delain,
Gans, Knives, Saxon and Wargasm remain unresolved, not asserted matches.
All Apple links in the asset use a single affiliate token and language setting.

The local exact-index comparison now identifies uniquely indexed distinctive
multiword names without provider lookups, rejects identifier conflicts,
collaborations, index collisions and short ambiguous names, and never promotes
name-only genre evidence. Electric Eye precedes Apple artist links. Genre cache
maintenance has 184 resolved and 327 unresolved artist entries across its
entire persistent queue, with no pending entries in that queue. Apple album
diagnostics for these 476 releases: 39 verified, 343 not attempted, 19 not
found, 40 identity unresolved, 17 conflicting or unsupported, and 18 temporary
failures. These are release counts and not claims about individual artists.

Separate manual Apple maintenance run `49172332385` made 29 bounded requests,
reported eight HTTP 503 failures, and published no additional album or artwork
matches. Verified positive cache entries now survive absent responses; future
runs stop at the first 429/503. Do not retry the outage blindly. The workflow
remains independent of ordinary publication. Direct Apple identity and album
matching without intermediary identifiers, scheduled independent enrichment,
comprehensive artist-level diagnostics, and efficient CC0 release-level label
extraction remain unfinished. The artist name fallback does not claim that
all distinctive homonyms have been ruled out; reviewed index identity quality
remains a limitation.

Production contract and a non-destructive exposure-response procedure are in
`docs/production-contract-and-remediation.md`. Restricted historical assets
are still reachable; no historical backup or cleanup has been executed. First
weekly scheduled MusicBrainz bulk import remains unobserved, due Monday 02:17
UTC, followed by scheduled incremental and preview refreshes. Production is
disabled, and no Blogger or concert-calendar changes were made.

## Launch stabilization (2026-12-13)

NOT READY FOR LAUNCH. Hosted isolated production rehearsal `49114977617`
recovered private state on one runner, staged 476 records, exercised guarded
rollback and stale-pointer rejection, then independently verified the asset
checksum, all 476 preview identities and metadata, and 39 artwork URLs on a
fresh runner. No production branch or live website was changed. The production
projector now applies reviewed presentation groups and the validated preview
genre cache; manual preview publication now enforces the cleared-source gate.
Local full suite: 328 tests passed. Main commits: `0e8938f`, `f0da7e4`;
preview workflow safeguard: `2255976`.

The actual trial Blogger renderer showed 476 releases; month/genre filters,
search and pagination worked, LAUREL artwork rendered at 100px, and Floor
Jansen linked to Electric Eye while its album linked to Apple Music. The
renderer checks the pointer and SHA-256, filters expired dates in Paris time,
warns after 48 hours, and retains verified data in memory on a refresh error;
its fallback does not survive a fresh page load. Responsive layouts, injected
failure behavior and Apple presentation conditions still require validation.
The renderer reads `attributions`, while production emits
`attribution_sources`: those optional credits are not displayed. Preserve the
owner's instruction not to display discovery-provider names; review any
mandatory attribution independently before launch.

Historical mixed-license preview assets remain reachable in public Git history
(e.g. commit `4e479e2`), despite their removal from current branch tips and
rollback allowlists. Exposure remediation remains open. The first actual weekly
bulk schedule (Monday 02:17 UTC) has not yet been observed; manual runs do not
prove it. Production remains disabled and the renderer's production endpoint
and mode are unconfigured. The checksum-verified rehearsal is not a production
deployment or a live frontend production-mode test.

## CC0 recovery and verified promotional projection (2026-12-13)

NOT READY FOR LAUNCH. The authoritative isolated preview run 49113757546
published 476 unique releases in checksum-verified asset
`f402c2910ceb4c992a6882c518134e1357f21b7146ce810bd9d900eaf394f277`.
It has 147 genres, 39 Apple album links, 39 Apple artwork URLs, 78 artist
links (five Electric Eye), and two verified Pure Noise label links. All 112
Apple links checked use the French storefront, a single `at=1010lScn` and
`l=en`. Three representative Apple artwork URLs returned HTTP 200 image/jpeg;
actual Blogger rendering and Apple-compliant presentation remain owner-managed
and were not tested. No new Apple metadata cache was created: the projector
uses only existing identity-verified promotional crosswalks, with an explicit
opt-in, schema validation and provenance/display-condition fields.

The 476 public IDs overlap 357 of 360 records still future-dated from the old
412-release reference on 2026-12-13. The CC0 full dump run and post-bulk
official refresh are documented below. Weekly private bulk refresh is
configured but no actual scheduled bulk run has yet been observed. The
normal official-only refresh has succeeded with zero MusicBrainz API calls.
Production remains disabled; label enrichment, artwork and editorial quality,
hosted production validation and historical exposure remediation remain open.

## CC0 bulk recovery demonstrated (2026-12-13)

NOT READY FOR LAUNCH. Hosted run 49112129303 streamed and SHA-256 verified
the 20261212-001002 release-group dump: 1,222,112,024 compressed bytes,
4,709,726 groups scanned, 476 qualifying album groups, zero malformed JSON
lines and two malformed candidate entities rejected. The complete scan took
approximately 4 minutes 44 seconds. It promoted private generation
`05bde3c13a8b6df3a6f28988653d001a6669dff1d78fa090c97345bbf9946dd1`
with 504 backend records. No mixed-license archive was stored. A local
independent recovery verified that generation.

Preview run 49112657261 initially published 477 entries, including a duplicate
Silent Planet release. The official announcement and the CC0 group agree on
artist, full album title and date; label and independent discography corroborate
the reviewed identification. Commit 00b8733 applies a reversible, explicit
presentation group, preserves the first published official ID and compatible
metadata, and leaves both backend observations intact. Corrected preview run
49112929540 published 476 unique presentations, checksum verified:
`36c3fbef33a89e37fd4ca1d1e6418bc94ef092a229b96bfafc2ac0eb94877bef`.
It has 131 genre classifications, five Electric Eye artist links, one label
link and no Apple links or artwork. Its 476 entries overlap 357 of the 360
still-future records in the old 412-release preview by stable ID and exact
artist/title/date. Exact presentation duplicates: zero.

Official-only refresh 49113026502 succeeded after the bulk run, retained the
CC0 state, made zero MusicBrainz requests and accepted two Pure Noise records;
the second, Cloud Nothings / What Kind of Hell Did You Survive? / 2027-01-29,
was independently confirmed against the label's linked catalogue. A reviewed
presentation group preserves the already-published MusicBrainz-based public ID
and merges compatible metadata without deleting either source observation.
The full suite passes 327 tests. Release-group first-release dates are CC0
dump evidence, not individually verified release-event dates. Label and artwork
coverage, independent production validation, scheduled-run verification and
historical exposure remediation remain open. Weekly private bulk refresh is
scheduled after the demonstrated import; production remains disabled.

## MusicBrainz CC0 bulk recovery in progress (2026-12-13)

NOT READY FOR LAUNCH. The original 412-record preview had 360 records still
future-dated on 2026-12-13; natural expiry does not explain the collapse to
19 public releases. The permitted MusicBrainz JSON dump is a distinct source
from ListenBrainz: core fields are CC0; annotation, genres, ratings and tags
are excluded at ingestion. The hosted MusicBrainz API has a separate
commercial-use condition, so the scheduled daily refresh no longer calls it.

`engine.mb_bulk_stream` streams the official release-group dump, checks the
published SHA-256 and writes only whitelisted core rows after full validation.
`core_bootstrap --bulk-import` reconciles those rows against retained state;
the preview accepts independently sourced first-release dates without requiring
release-level API verification. Label/catalogue-number details are not present
in the release-group dump and have not been fabricated. The release-group file
for snapshot 20261212-001002 is 1,222,112,024 compressed bytes.

First hosted run 49111455264 streamed for approximately six minutes but failed
the completeness gate; private state was unchanged. Per-entity malformed-row
handling and aggregate failure diagnostics were added afterwards. Corrected
run 49112129303 is in progress at handoff; check its actual status before any
retry or preview refresh. Automatic bulk scheduling is disabled pending a
successful hosted import. Synthetic 5,000-record testing measured approximately
13.8 MB inventory and 12.6 MB export; existing archive size guards may require
careful scaling if the real result exceeds their bounds. No user-data reset or
production activation was performed.

Commits 4c0e577, 11e9a5c, fd96f28, 701473a, 72f3ef3 and 154d20b
contain the bulk path and subsequent guards; the current local suite passes 326
tests. The 19-record Pure Noise preview and prior private checkpoints remain
last-known-good until bulk verification and guarded promotion succeed.

## First independent label release published (2026-12-13)

NOT READY FOR LAUNCH. The Pure Noise RSS feed and bounded official article
extractor independently established Silent Planet / Infinite Sleep / 2027-01-29
from an official artist link, album link and explicit album date. No article
text is retained. The official-only record has stable ID
`7cf2b4bb-5f4a-5127-8128-a7ba764e8fed` and no MusicBrainz release-group ID.
Private refresh 49110275113 accepted one official record and independently
recovered the checkpoint; isolated preview 49110413761 published it with
`date_verified: true`. SHA-256 verified asset:
`36cad2d77550bb4b3b48c8c705791d6ba4f3bf4628a4f42aacf7d27a9f32f28f`.
The public generation has 19 releases, four more than the prior 15 (one Pure
Noise, three MusicBrainz), with six genres and one Electric Eye artist link.
No albums have public label, Apple or artwork links yet.

Repeat private refresh 49110473104 succeeded; independent recovery of
generation `4060fb13b2ebac69e7e9403ffac2f801c9c5b77b1caf1f86c3f3effc4a36cd97`
confirmed the same stable ID, no MusicBrainz ID and Pure Noise provenance.
Commits 2f0e9c0 and 58016bf implement the bounded official source pipeline;
preview-branch equivalents are df10a0b and 9446bdf. Full suite: 321 tests.
This is the first functioning independent source, not a resolution of the
historic approximately 417-to-19 inventory regression. Further qualified
sources, enrichment and conservative reconciliation remain essential.

## Launch resumption (2026-12-13)

NOT READY FOR LAUNCH. The former `/private/tmp` working checkout was partially
removed by system cleanup; this checkout was recloned from main at 374a11e.
The uncommitted status-only update from the interrupted execution was lost;
its substantive state was recovered from hosted workflows. Private scheduled
refreshes 48094798213, 48368048810, 48631959660, 48874133063 and 49017788695
succeeded. The last reports 42 backend records, with one final HTTP 503 after
retry. Scheduled preview 49020889029 failed safely because its percentage
collapse guard counted already expired releases. The old pointer stayed live.

The guard now compares against prior still-upcoming records; the separate
identity-loss and metadata-loss gates remain in force. Full suite: 319 tests.
Manual preview run 49106797836 passed and the public asset SHA-256 verified:
`1565f63d7472bfaafd73fabb0049f0b593821e7c07cec153412a5aa9589607c4`.
The preceding 33-record preview had 19 expired and 14 still-upcoming records;
the new preview has those 14 plus one new record, for 15 total, six genres,
one Electric Eye artist link and no labels, Apple album links or artwork.
Genuine scheduled execution after this fix has not yet been observed.

The Numero Group adapter is implemented but not production-cleared. A single
local diagnostic returned eight dated candidates. Subsequent inspection of
the current `/agents.md` found that server-to-server agent requests require
Web Bot Auth; the diagnostic did not implement that requirement. Do not repeat
it or retain/publish its records until compliant access and reuse are reviewed.
The registry now disables this source and corrects its permission status. The
other previously restricted sources remain deferred. No direct-label source
was newly integrated into the private or public runtime in this batch.

Production remains disabled. Direct-label independent discovery, permission-
cleared metadata restoration, hosted production validation and historical
exposure remediation remain outstanding. Prior isolated rehearsal 47958958388
is not proof of actual production publication or frontend compatibility.

## Inventory recovery and production staging (2026-12-08)

NOT READY FOR LAUNCH. The former 412-record preview contained four now-expired
records, 14 retained in the 17-record reseed, and 394 other forthcoming
ListenBrainz-only records. Three of the 17 were new. All 394 carry MusicBrainz
release-group identifiers and are potential independent verification targets,
not confirmed recoveries. The core-only reseed deliberately omitted the old
observations and auxiliary enrichment caches, explaining the loss of artwork,
links and labels; field-level rights and identity checks are still needed. The
available audit does not attribute every exclusion to a specific lookup error,
identity failure or missing date.

Core lookups now request group identity and linked release events together,
falling back to a complete browse for potentially truncated results. Hosted
run 47957085513 accepted 12 of 30 checked groups and independently recovered
the checkpoint. Preview run 47957973525 published a checksum-verified 21
releases: seven with genres, none with label, artwork, artist or album links.
Accepted group checks are not equivalent to new public releases.

The legacy 28 assets were removed from the tips of main and test-publication;
rollback is limited to explicitly approved core-only assets. Historic commits,
caches and external copies remain exposed; deleting branch-tip files does not
remove history. Targeted history remediation and rights-safe backup remain open.
The live preview was refreshed; production remains disabled.

The production workflow and `preview.production` implement isolated staging,
retention-policy enforcement, immutable checksummed assets, guarded rollback
and non-force branch publication, with the schedule and manual dispatch gated
by an owner-controlled variable. Local tests cover two generations and rollback;
hosted production publication, frontend attribution compatibility and real
scheduled execution remain unverified. Do not enable the variable yet.

MusicBrainz core dumps are CC0; supplementary derived datasets are not assumed
to be. The available JSON group dump is approximately 1 GB compressed and
the release dump approximately 22 GB, so a complete local index has not been
benchmarked on a standard runner. Continue permission-cleared reconstruction,
field-level enrichment recovery and scheduled dependency safeguards before
launch; avoid replaying completed provider audits.

## Authoritative preview pointer and genre maintenance (2026-12-08)

Hosted run 47953266128 passed with bounded Wikidata maintenance: two artists
requested, six resolved and ten unresolved unique artists. The authoritative
GitHub branch pointer and SHA-256 verified asset
`releases-ffc6caa480e3a4662c4ddc0eb9a15e3d8e99a85c8f869b7d7574118abd8eaa39.json`
contain 17 releases, six with genres and none with labels, artwork, artist
links or album links. An earlier raw-content request returned the preceding
cached 17-record, zero-genre generation, so the zero-genre observation in
the following historical entries is not the current branch state. Both the
original 412-record asset and the preceding core-only asset remain immutable;
do not republish the uncleared 412-record asset without a rights review.

## Verified preview refresh and remaining launch gates (2026-12-08)

Hosted run 47952943943 successfully refreshed the isolated preview with the
cleared Wikidata cache and normal regression guards. Public pointer and asset
were re-fetched and checksum-verified: 17 releases, zero public genres, labels,
artwork, artist links or album links. The 412-record prior asset remains
accessible for rollback, but must not be republished without resolving its
retention/publication rights. The private core inventory and both scheduled
jobs are not sufficient to declare production launch ready: actual scheduled
runs, more useful reliable discovery, sustained updates, production publisher
and endpoint, and production-grade attribution contract remain unproven.
Run 47952279934 recovered its 17-record result independently after 15 errors in
30 checks. The core-only public reseed was explicitly authorized by the launch
sprint; it was not a production publication.

## Permission-cleared isolated preview (2026-12-08)

Hosted run 47952649592 explicitly transitioned the isolated preview from the
412-record mixed-source pointer to 17 core-sourced releases. The published
asset `releases-a1cdf4ef1f5277e4640773bb1854f0b79b8d03f855b986afaba69d950292be5e.json`
and its SHA-256 were verified through the public endpoint; the previous
412-record immutable asset remains accessible for rollback. Initial published
coverage was zero genres, labels, artwork, artist links and album links. This
is an isolated preview, not production, and older asset accessibility is not
permission to republish uncleared material. Private-state and isolated-preview
daily schedules are configured at 04:17 and 04:47 UTC respectively; neither
schedule has yet executed. Source errors remain frequent and the 17-record
inventory is not sufficient evidence of a useful, reliable public launch.

The core-only projector can additionally consume the checked-in Wikidata
structured-data cache after schema validation and identity collision checks;
Wikipedia research and other external caches remain prohibited in that mode.
It still rejects uncleared source observations and derived metadata.

## Core backlog and persisted cursor (2026-12-08)

Hosted run 47951888180 attempted 30 groups, accepted 11 candidates and
encountered 13 provider errors; retained inventory grew from six to 14.
It promoted a verified third private generation and recovered on a separate
runner. These 14 are not a public preview publication and do not by themselves
establish a useful launch inventory. The backlog cursor is now stored as a
validated integer in the checkpoint, so repeated batches advance even on the
same day without retaining discovery-provider rows or tags.

## Cache-retention safeguard (2026-12-08)

The retention audit now requires a separate `#nonempty` permission for every
populated auxiliary cache. Approval of an empty cache path can no longer
silently authorize later provider data. Existing provider-specific Wikipedia
and iTunes research permissions remain additional requirements. The current
core-only policy has no `#nonempty` permissions and therefore fails closed if
these caches acquire data without explicit review.

## First new core discoveries (2026-12-08)

Hosted incremental run 47951428463 fetched ten groups, accepted five core
candidates and encountered five provider errors. The retained inventory grew
from two to six releases, demonstrating four new records without importing
ListenBrainz dates or tags. Private promotion retained three generations.
The subsequent independent-runner recovery must be checked separately.
The core refresh path now also permits owner-authored manual editorial records
and tests preservation of an inclusion and locked genre; uncleared third-party
providers still fail closed. This local test does not demonstrate hosted manual
administration or end-to-end publication. The narrow retention policy permits
MusicBrainz core and owner-authored Electric Eye Editorial observations only;
its six approved caches must remain empty or independently reviewed.

## Private rollback and daily state maintenance (2026-12-08)

Hosted rollback run 47951349267 verified the previous immutable private
generation, moved the guarded pointer back, restored the original current
generation and recovered it. The private core-only refresh is configured for
04:17 UTC daily as well as manual dispatch; this schedule updates private
state only and does not publish the preview or activate production. A real
scheduled execution is still required to prove the trigger. Isolated preview
and production endpoints remain unchanged.

## Private incremental source-failure rehearsal (2026-12-08)

Hosted run 47951093946 restored the private core seed and promoted a second
generation. Discovery failed and one of two retained-group lookups errored;
the two existing records remained in the new inventory. There were no newly
discovered releases. The remote pointer retained two generations. A separate
runner recovery and an explicit rollback-and-restore rehearsal are tracked by
their hosted runs, not assumed from the promotion alone. The planned frontend
contract is in `launch-frontend-contract.md`; no production endpoint exists.

## Private core seed and incremental rehearsal (2026-12-08)

Hosted run 47950706570 promoted a core-only bundle containing two releases
(three requested groups, one provider error) to the dedicated private state
repository and verified an independent fresh-runner recovery. Generation
`f0408849290950889619b28aa481f2b6b1b6ad7242b2e878302d4ee8ec0787be` was
checksum-verified; no public runtime artifact was uploaded. This is a recovery
proof, not a useful launch inventory, a rollback proof, or a refreshed preview.
The incremental rehearsal now uses fresh-release IDs only as ephemeral
discovery pointers and independently fetches MusicBrainz core identity and
explicit release events; it rotates batches and revisits retained groups.
It is manual-only pending a successful hosted incremental and review.

## Core-only launch bootstrap (2026-12-08)

The dedicated `AyamGoonce/electric-eye-album-releases-state` repository is now
private and the album repository lists `EE_PRIVATE_STATE_TOKEN`; the token's
effective access is not established by its presence. A manually dispatched
core-only bootstrap workflow checks the secret and private repository, requires
an absent remote pointer, builds fresh MusicBrainz core release-event records
without retaining discovery-provider tags or dates, audits its empty caches,
uploads an immutable verified bundle, and then attempts recovery in a separate
runner. It produces no public raw artifact. The policy is narrowly limited to
`MusicBrainz core release events` and six empty auxiliary caches.

A local three-group live attempt accepted one core candidate and returned two
provider errors, producing a local checkpoint; this is a feasibility seed, not
a useful launch inventory or proof of unattended discovery. The historical
mixed-source checkpoint has not been uploaded or silently replaced. The public
preview can project core-source observations but remains paused; its existing
collapse and identity-loss guards still reject an unreviewed reseed. Fresh-runner
recovery, independent rollback, live preview transition, automated discovery,
and the production endpoint remain unproven.

## Manual date protection (2026-12-07)

A manual `date` lock now governs release expiry and preview date selection;
conflicting locked dates fail closed. Releasing it restores normal retained
source-date handling and eligible automatic preview dates, without deleting
the underlying source observations or treating the editorial date as
independent verification. A focused lifecycle test demonstrates a locked
date expiring despite a later source date, then restoration to candidate status
after the lock is released. Live preview remains frozen pending a safe seed.

## Manual label and artwork protection (2026-12-07)

Manual `labels` and `artwork` locks now select owner-supplied values, including
an explicit empty list, without deleting cached or source metadata. Conflicting
manual values fail closed; releasing a lock restores automatic values. Preview
projection respects an artwork lock even when a verified Apple album has its
own artwork. Date locking remains outstanding. The existing public preview was
not rebuilt; private bootstrap and permission gates remain in force.

## Manual genre protection and cached taxonomy (2026-12-07)

Owner-authored manual records now support a reversible `genres` field lock,
including an explicit blank. Conflicting owner locks fail closed, source
observations remain intact, and releasing the lock restores automated
classifications. Schema-7 export carries the manual lock on its evidence entry,
and the preview projector honors it even if a separate Wikidata cache exists.
Date, label and artwork field locks remain outstanding.

Reviewed exact taxonomy now maps `neofolk` to folk and preserves experimental,
emo and dance as distinct categories without inferring broader genres. An
offline join against the 412-release preview and the existing Wikidata cache
found two previously unclassified releases with newly mappable structured
Wikidata evidence: Aidan Baker and Heilung. This is eligibility in local
projection, not a published preview change. Shared Wikidata entities claimed
by multiple artist IDs are now rejected for new cache-based classification.
Last.fm is intentionally excluded from discovery, enrichment and corroboration.
Prior commit b5688ad hosted validation 47900455260 succeeded; sibling run
47900499869 failed at startup, before a validation job ran.

## iTunes artist genre research and Wikipedia expansion (2026-12-07)

An independent iTunes Lookup provider uses already-verified Apple artist IDs,
not album matches or name-only searches. It enforces crosswalk collision
rejection, bounded requests and provider-specific 90-day resolved, 30-day
unresolved and one-hour failure retries; successful evidence survives outages.
Private cache entries are explicitly research-only and separately gated in
retention audit. Shadow runtime integration defaults to zero requests and
requires a separate retention attestation. Evidence is inherited only as
provisional; public projection is unchanged. Ten unresolved artists yielded
seven mapped genres in ten live requests. Results were not persisted because
independent retention rights have not been established.

A separate 20-artist Wikipedia batch yielded 11 mapped classifications in
two grouped requests. Its result joins the previous eight in the owner-only
local research cache; public genres have not increased. Wikimedia's terms
distinguish contributed facts from licensed text, but the applicable public
reuse and attribution decision remains open. See `genre-provider-benchmark.md`
for source-specific findings and permission drafts. The private seed,
independent recovery, preview refresh and targeted history cleanup remain
blocked on a rights-permitted recoverable state, not on this genre provider.

## Independent Wikipedia genre research (2026-12-07)

A bounded, grouped Wikipedia infobox provider now uses previously verified
MusicBrainz-to-Wikidata identities and exact Wikidata sitelinks, reads only
explicit linked genres from musical-artist infoboxes, and caches mapped labels,
article revision, CC BY-SA provenance and provider-specific retry state. It
never fetches by name alone. Eight currently unresolved preview artists were
benchmarked in two requests: three had English articles and two yielded mapped
styles (Heilung and Patty Gurdy); six yielded no mapped result. This is a small,
nonrepresentative sample, not a population-wide coverage estimate. Upstream
independence is not assumed. The eight-artist result, including both resolved
entries and six negative outcomes, is persisted in an owner-only local research
cache and has not been incorporated into a production runtime. Failed requests
retain previous evidence and are retried after one hour; unresolved results
after 30 days and resolved after 90.

`genre_maintenance --wikipedia-budget N` persists this separate artist-level
research and automatically carries it forward to future matching releases as
provisional classifications. Public projection still excludes it: Wikimedia
attribution and applicable share-alike requirements are not implemented in the
public presentation. The shadow runtime budget defaults to zero via Actions
variable `EE_WIKIPEDIA_RESEARCH_BUDGET`; enabling it requires separate
Wikipedia cache retention approval (`cache/wikidata-genre-cache.json#wikipedia`).
No live preview was refreshed and no change in public genre coverage is claimed.

## Authorized history rewrite rehearsal (2026-12-07)

The requested targeted history cleanup was rehearsed locally, not pushed.
Rewritten `920be8e` maps to `01f7cc73c256d9945e3d9ec1e79bb737f604841e` in
the isolated clone. All 269 commit subjects and unrelated historical trees
were retained, the branch-tip trees match exactly, identified reachable cache
blobs were clean, `git fsck` and 292 tests passed. Remote branch/tag/PR-ref
inventory found two branches and no tags or PR refs. An independently
recoverable, rights-permitted pre-rewrite history backup is not established;
the shared rehearsal clone is not one. Other historical data also remains
unreviewed. No force-push was made.

## ListenBrainz date provenance finding (2026-12-07)

The upstream sitewide fresh-release SQL draws artist/release identities from
MusicBrainz tables, tags from `release_tag`, and its displayed first-release
date from `release_group_meta`. MusicBrainz lists the latter in the derived
dump, so CC0 core-data permission must not automatically be assumed for this
date. The 430 ListenBrainz-only records cannot be promoted merely by stripping
genre hints: their dates need independently permitted core evidence or a
reviewed license decision. See the retention matrix for primary-source links.

## Manual identity corrections and source evidence (2026-12-07)

Manual entry accepts `protected_fields` for artist, title and release type.
Protected corrections survive a reviewed merge and subsequent automated
updates; an empty list restores the latest automated identity when available.
Conflicting protected values fail closed. Dates, labels, artwork and genre
field-locking are not yet supported; this is not the complete manual lifecycle.
Source-specific retention evidence and exclusions are summarized in
`docs/retention-permission-matrix.md`. An offline snapshot scan found source-
native structured genre evidence only from HeavyMusicGuide (59 records), with
unreviewed permission; ListenBrainz supplied 31 tag hints. Neither was used as
a new public genre source.

## Private preview recovery path (2026-12-07)

The manual isolated preview workflow now uses verified private-state transport
instead of the deleted public Actions artifact. It requires a private repository,
the scoped secret, explicit per-run retention confirmation, and a passing
source/cache retention policy before rendering. Manual rollback remains
independent. Automatic preview triggers remain paused. The path has not been
run against an actual private repository; source-level rights, bootstrap,
fresh-runner recovery and rollback proof are still outstanding.

## Reviewed Electric Eye genre benchmark (2026-12-07)

An offline benchmark against the encrypted snapshot found ten identifier-
confirmed Electric Eye matches, but zero with independently reviewed override
genre evidence and zero new classifications from that path. No speculative
genre assignments or further requests were made.

## Preview pause and local recovery hygiene (2026-12-07)

The verified latest plaintext generation and its obsolete temporary pointer
were removed after the encrypted persistent recovery copy was verified. Seven
older distinct plaintext generations remain owner-only locally pending review;
they were not assumed redundant. A snapshot change triggered isolated preview
run 47830946160, which failed safely because the artifact was deleted; the
published pointer was not replaced. Automatic preview push triggers are paused
until a permission-cleared private seed and recovery are operational. Manual
rollback remains available. No production workflow was activated.

## Electric Eye genre rights guard (2026-12-07)

The previously tracked Electric Eye snapshot included classifications and
review notes derived from MusicBrainz supplementary tags. Matching and future
snapshotting now exclude such evidence conservatively while preserving
independent reviewed overrides. The current snapshot removes 227 evidence
items and redacts 116 notes; Git history still contains older versions. The
existing isolated preview was not rebuilt and needs a provenance recheck.
This is a rights safeguard, not new genre coverage; it may reduce coverage.

## Recovery and sanitization continuation (2026-12-07)

Encrypted recovery and key were moved separately to protected local Application
Support directories. Decryption, archive hash and inner-bundle restoration
passed again. The plaintext working copy remains temporarily; source-retention
rights are not established. The exposure report now identifies the two
nonempty historical supplementary-genre blobs and outlines, but does not
authorize, targeted Git-history cleanup.

`engine.state_sanitize.sanitize_inventory` is a conservative primitive, not a
permission determination or complete bundle sanitizer. It requires explicit
source/field attestations, drops unapproved observations and fields, rejects
identities unsupported by a retained observation and its stable ID, drops
research, redirects and run metadata, and rebuilds derived fields without old
caches. Synthetic tests exercise checkpoint, bundle verification, restoration
and local publication. An in-memory hypothetical all-source core-field test on
the old 511-record snapshot retained 511 records, removed 1,400 observation
fields, 56 research items and 138 source-run entries; it asserts no permission
and is not a production seed. Cache sanitization, manual-decision preservation,
historical checkpoint filtering, a safe bootstrap and real rights review remain
outstanding. The live preview was not refreshed.

Follow-up: `python -m engine.state_sanitize` can build a new local bundle from
a verified single generation and a local JSON source-to-`fields`/`basis`
attestation. It creates a fresh checkpoint, resets all auxiliary caches, refuses
output inside a Git repository, verifies the resulting bundle and reports loss
counts; no old checkpoints are copied. A synthetic owner-authored manual
override and genre survive when their fields are explicitly permitted. Tests
restore and locally publish the sanitized synthetic bundle. Cache-level
retention, reviewed identities after manual merges, operational private bootstrap,
and source-specific rights evidence remain unfinished; this command must not be
interpreted as approval to upload or publish the result.

## Exposure remediation (2026-12-07)

The owner-authorized removal of raw public Actions artifacts is complete;
the API reports zero artifacts and caches, and no release assets. The latest
seed was verified through encrypted local pack/decrypt/install before removal;
temporary local storage is not durable and retention permissions remain open.
The registry assessment was another raw upload and now has the private-repo
guard. Preview rebuild and private rehearsal still reference the deleted seed
and will fail safely until a permitted replacement is available. See
`docs/artifact-exposure-incident-2026-12-07.md` for IDs and limitations.
The public default MusicBrainz supplementary-genre cache is now empty, and
the shadow runtime no longer refreshes that uncleared cache automatically.
The old cache remains accessible in Git history; its removal from current
branches is not historical erasure. Source-level sanitization is not yet
implemented, and no private retention permission has been inferred.

## Artifact exposure and current seed deadline (2026-12-07)

GitHub API reports the current runtime-state-shadow artifact from run
47673973631 is unexpired and expires 2026-12-09 16:35:52 UTC. Because the
repository is public, GitHub's documented artifact access means signed-in
readers may be able to download it. It contains source evidence not cleared
for public redistribution. No access by anyone is asserted. It was not
deleted because it is the current remote seed; review deletion versus
recovery immediately. All future raw shadow artifact uploads now fail closed
unless their repository is currently private. Hosted validation runs
47809982319 and 47809982281 passed; full local suite: 279 tests. The private
rehearsal and preview remain dependent on the expiring historical seed until
private retention permission and credentials are established.

## Public artifact exposure guard (2026-12-07)

GitHub documents that signed-in users with repository read access can download
workflow artifacts. Prior shadow artifacts in this public repository contain
runtime/discovery data with uncleared redistribution rights and may therefore
have been accessible. Future shadow and template raw-artifact uploads now
fail closed unless the repository is verified private at upload time. This
deliberately blocks raw shadow-artifact creation in the public repo; private
state transport and source-retention review must replace it. Existing
artifacts were not deleted because they include the last remote seed; review
the exposure versus recovery tradeoff promptly. This is not a claim that
anyone accessed them. Local tests include a workflow guard regression.

## Manual identity lookup (2026-12-07)

The shadow runtime now runs a bounded MusicBrainz core release-group lookup
for eligible manual entries. A unique, non-truncated exact artist/title/type/
date match creates a normal authoritative candidate and existing review queue
item; it never merges on name alone. Attempts and sanitized failure codes are
checkpointed, with one-hour error and 30-day negative/success cooldowns, and
identity changes invalidate earlier attempts. Unit tests cover matches,
ambiguity, truncated results, date conflict and retry behavior. A live
one-record benchmark encountered HTTP 503; successful live resolution and
hosted runtime operation are not yet demonstrated. Full local suite: 278
tests. Provider URLs, automatic reviewed merges and field-level conflict
resolution remain unfinished.

## Private draft inspection (2026-12-07)

Private transport now provides a bounded, read-only orphan-draft report. It
excludes retained pointer IDs, ignores recent drafts and fails if the pointer
changes during the scan; it never deletes a candidate. Concurrent-writer
exclusion is still necessary before any manual cleanup. Full local suite: 275
tests. Hosted validation 47808756729 passed for the retention approval gate;
real private-repository upload and independent recovery remain untested.

## Cached genre concept repair and retention preflight (2026-12-07)

Run 47808179023 published a checksum-verified 412-row isolated preview with
141 artist-genre rows, 41 album/artwork URLs and six Electric Eye links.
The five removed presentations all had 2026-12-06 dates and expired, including
Helpers Street Boys; the backend records remain. Before expiry, an offline
comparison showed 120 to 142 genre rows using exact Wikidata style mappings
and reviewed concept Q3071 (punk rock), with no requests. The queue now
reclassifies cached unresolved evidence when taxonomy changes: 140 resolved,
257 unresolved. No new independent automated genre source was implemented.

The verified 511-record runtime seed contains 59 HeavyMusicGuide-only and
430 ListenBrainz-only records, and 130 MusicBrainz supplementary-genre cache
entries. `engine.retention_audit` reports source/caches without exposing
release data and never treats qualification as retention permission. Remote
upload now fails before asset creation unless explicit per-observed-source and
per-cache approvals and derived-state review are supplied. This is an owner
attestation, not automatic license verification or sanitization. Removing
sole-source records would make recovery incomplete. Live private recovery,
sanitization and unattended scheduling remain blocked on retention decisions
and private-repository setup. Smithsonian Open Access is CC0 for designated
metadata, but its API requires a free key; no yield benchmark was completed
and it is not integrated. Full local suite: 274 tests.

## Handoff: hosted cache validation (2026-12-06)

Preview run 47679253659 passed after adding runtime-cache validation; its
checksum-verified pointer still references the 417-row generation with 120
artist-level genres, 41 album/artwork URLs, 84 artist links including six
Electric Eye links, and 67 label-name rows. The queue contains 118 resolved
and 279 processed-but-unresolved artists for the snapshot, with no pending
entries in that snapshot. Validation run 47679253641 passed; full local
suite: 262. The private rehearsal now verifies the exact promoted generation
on a fresh runner, but has not been run against an owner-configured private
repository. See `docs/private-runtime-state-plan.md` for owner prerequisites
and limitations. Source qualification and independent non-Wikidata automated
genre evidence did not advance in this batch.

## Latest validation (2026-12-06)

Manual entry now has a real local checkpoint CLI round-trip test in addition
to lifecycle and preview-projection tests. Full local suite: 262 tests.
Hosted preview run 47678989931 and validation runs 47678989880 / 47678989742
passed for reviewed grouping; the public pointer remains the previously
verified 417-row generation. No private GitHub state or production publication
has been activated. Private repository credentials, explicit source-retention
rights and an independent hosted recovery remain necessary before scheduling.

## Reviewed presentation groups (2026-12-06)

Explicit presentation groups now support manually reviewed duplicates without
requiring artist IDs. They remain reversible aliases and fail closed unless
all visible metadata, release type, edition and catalogue numbers agree;
separation overrides cannot overlap a group. Backend records remain intact.
The Helpers regression and conflicting-group cases are tested. Full local
suite: 261 tests. Hosted validation of the private-state transport passed in
runs 47678855905 and 47678855880; the private-state rehearsal has not been run
because repository credentials and retention permission are not configured.

## Private-state transport and latest preview (2026-12-06)

`engine.github_state` implements authenticated GitHub private draft-release
assets, private-visibility checks, content-SHA guarded pointer updates with
unique revisions, checksum/inner-bundle verification, three referenced
generations, rollback and independent-directory recovery. Simulated tests
exercise stale writers, interrupted promotion/upload, corrupted data,
private/permission checks and retained-generation pruning. The manual-only
`private-state-rehearsal.yml` has a separate fresh-runner recovery job. This
has not been exercised against GitHub: owner setup and explicit source-retention
permission are still required. Failed uploads or ambiguous errors can leave
orphan draft releases; automatic orphan pruning is intentionally absent.

Hosted preview 47678298730 checksum-verifies 417 presentations, 120 artist
genre rows, 41 album/artwork rows, 84 artist links including six Electric Eye
links, 67 label-name rows and one Helpers Street Boys presentation. The
preview queue contains 118 resolved and 279 processed-but-unresolved artists.
Full suite: 260 tests. Manual intake remains partial (no verified provider URL
entry or generic grouping controls); the queue is Wikidata-only and not yet
scheduled independently of expiring runtime seeds. No production activation.

## Manual release entry and hosted queue (2026-12-06)

Run 47677762467 published a checksum-verified 417-row isolated preview with
120 artist-genre rows, 39 artwork rows and six Electric Eye artist links.
Its persisted queue reports 118 resolved and 279 processed-but-unresolved
artists; its initial backlog is consumed for that preview snapshot. Local
manual-entry code now creates/revises versioned owner records in standard
checkpoints, accepts explicit genres, labels and rights-qualified artwork,
and supports owner inclusion/exclusion and return to automatic assessment.
Tests cover a record without external IDs, a later reviewed identity merge,
postponement, expiry, an isolated projection and unrelated-metadata loss.
The interface does not yet support manually verified provider URLs, automatic
identity enrichment without an ID, generic grouping/separation controls or
full protected field-level conflict handling. The full local suite passes 246
tests; hosted validation of manual entry is pending. Private remote storage,
fresh-runner recovery and unattended scheduling remain outstanding.

## Persistent genre maintenance (2026-12-06)

`engine.genre_maintenance` adds a versioned per-artist queue within the
Wikidata cache: pending/resolved/unresolved/error states, bounded batches,
oldest-due fairness with date tie-breaking, persisted exponential outage
backoff and reuse of existing artist evidence. It is called by preview refresh
and the shadow runtime, and its state survives cache merging and runtime bundle
validation. It is still Wikidata-only and runs only when those workflows run;
there is no reliable unattended schedule until a durable seed is available.
Focused tests cover reuse, outage/recovery and cache merging; the full local
suite passes 242 tests. Hosted validation and preview publication are pending.
Manual entry and private remote storage remain unimplemented.

## Latest verified isolated payload (2026-12-06)

Run 47676002701 published and checksum-verified 417 presentations, with 119
artist-level genre rows, 34 Apple album/artwork rows, 75 artist links (five
Electric Eye: Doro, Floor Jansen, Clutch, Simple Minds and Cage the Elephant),
67 label-name rows and one Helpers Street Boys presentation. The previous
baseline was 417 / 66 / 22 / 48 / three / 67 respectively. Genre gains combine
batched Wikidata retrieval and exact taxonomy mappings; this is not album-level
classification or a completed enrichment backlog. Artwork is present in the
payload; this run did not independently test browser rendering or image rights.
Full suite passed 239 tests; hosted validation runs 47676002792 and 47676002778
passed. The complete runtime remains in an expiring Actions artifact, not
private durable storage. Manual ingestion, remote transport and recovery,
unattended backlog processing, further source qualification and final
production gates remain unfinished. Production is inactive.

## Preview crosswalk run (2026-12-06)

Hosted run 47675846995 completed the automated resolver and published a
checksum-verified 417-row preview: 101 artist-genre rows, 30 Apple
album/artwork links, 63 artist links including four Electric Eye links, and
67 rows with labels. Simple Minds was newly corroborated; two attempts failed
and remain retryable. Local taxonomy now recognizes the exact Wikidata styles
traditional folk music, hyperpop, alternative hip-hop and pop rap; unknown
labels remain unclassified. Preview push triggers include taxonomy changes.
Full suite: 239 tests. Manual intake, durable private remote state and an
independent unattended enrichment schedule remain outstanding.

## Preview enrichment and artist backlog (2026-12-06)

Preview run 47675638562 verified its immutable asset and published 417
presentations, including 85 artist-genre rows, 26 Apple album/artwork rows,
55 artist links (three Electric Eye), and 67 rows with labels. Helpers Street
Boys remains one presentation. The increase from 66 to 85 genre rows comes from
larger bounded Wikidata batches, not a new rights-cleared source. Eight cached
Wikidata misses were sampled for MusicBrainz reverse links: none of six
successful responses had one; two requests failed. That approach was deferred.

The preview workflow now runs the existing three-artist bounded corroboration
resolver per refresh and commits its positive and negative retry cache together
with the payload. This is automatic on refresh, not an independent scheduled
backlog: the runtime seed remains an expiring Actions artifact, so reliable
unattended operation still depends on durable private state. Hosted validation
of this workflow addition is pending.

## Genre cache audit (2026-12-06)

An offline audit of the 511-record checkpoint found 407 distinct single-ID
artists: 64 with mapped Wikidata styles, 169 never retrieved, 134 without a
Wikidata entity and 40 legacy matched entries whose discarded unknown styles
need rechecking. Another 95 records have no single artist ID. These categories
are diagnostics, not mutually exclusive release-eligibility decisions. The
new offline `engine.wikidata_genre_diagnostic` reports them without network
requests. New Wikidata results preserve unmapped labels for later exact
taxonomy review, and legacy empty matched entries become eligible for one
recheck. Preview retrieval now batches up to 20 identities per request, three
requests per refresh, with cached evidence and existing outage safeguards.
A bounded sample of 50 release groups produced only one Wikidata album-genre
match; this path was not scaled. A second artist-style probe returned HTTP 502
and was deferred. Full local suite: 238 tests. These mechanisms do not yet
constitute automatic backlog completion or substantial coverage improvement.

## Validation concurrency (2026-12-06)

Validation previously used one global concurrency key, so a simultaneous
test-publication push could cancel the main-branch validation run. The key is
now scoped by Git ref; each branch still cancels its own superseded runs.
The latest local full suite passed 236 tests. Hosted validation of this
workflow change remains to be verified.

## Latest verified isolated payload (2026-12-06)

Run 47674154190 published and checksum-verified 417 presentations from the
418-release baseline, with the Helpers Street Boys alias group preserved.
It has 66 artist-level genres (15.83%), no album-level genres, 67 label
names, six official label URLs, 22 Apple album/artwork links, 45 Apple artist
links and three Electric Eye artist links (Doro, Floor Jansen and Clutch).
Artist-only Apple links are based on verified cached identifier crosswalks;
French storefront availability has not been individually checked for every
link. New genre and album coverage arose from the existing preview workflow.

Electric Eye snapshot merges now retain timestamped negative/error identity
attempts as well as positive bridges, preventing unnecessary retries after
runtime restoration. Explicit source retention permission, private remote
transport, remote retention and independent recovery remain open. Manual
editorial ingestion and broader artist/genre orchestration remain open.

## Hosted crosswalk retention (2026-12-06)

Run 47673973631 restored runtime state, merged the Electric Eye bridge cache,
rebuilt and captured a new checkpoint. The downloaded bundle was independently
checksum-verified and its standard export retains Doro, Clutch and Floor
Jansen artist URLs. The isolated preview seed now references this newer
checkpoint. This remains a three-day Actions artifact, not durable remote
storage; independent private-repository recovery is still required.

## Published three verified artist links (2026-12-06)

Run 47673817985 published a checksum-verified isolated payload of 417
presentations: 60 artist-level genres (14.39%), no album-level genres,
67 label names, six official label URLs, 21 Apple album/artwork links,
42 Apple artist links and three Electric Eye artist links (Doro, Floor
Jansen and Clutch). Helpers Street Boys appears once, with its two backend
IDs preserved via a presentation alias. An offline runtime-cache merge and
checkpoint rebuild retained all three Electric Eye links. This is not a
production release, and the extra classifications/album matches are from
existing bounded preview enrichment rather than a new genre source.

Portable runtime archive packing and installation now have a local CLI and
tests for inner-file tampering, traversal and interrupted installation.
Archives contain plaintext source evidence and must not be uploaded publicly.
Private remote transport, bounded remote retention and fresh-runner recovery
are still unimplemented. Manual editorial entries and a broader genre
orchestrator remain outstanding.

## Doro crosswalk and portable runtime archives (2026-12-06)

After the transient-provider cooldown, the same member-corroboration resolver
verified Doro: the artist's MusicBrainz band membership includes Doro Pesch,
and the directly associated Electric Eye concert article identifies her by
that full name. The proof and artist ID are persisted in the snapshot; an
offline projection now resolves Doro and Clutch, while Floor Jansen continues
through the reviewed Wikidata path. Hosted preview publication is pending.

`engine.state_archive` adds deterministic, size-bounded portable bundle
archives and safe verified installation, rejecting checksum mismatches,
unsafe paths, duplicate entries and interrupted promotion. A local roundtrip
of a real schema-2 bundle succeeded (529,657 compressed bytes). This is only
a transport building block: there is no remote private repository transport,
retention automation or independent hosted recovery demonstration yet.

## Published artist fallback and Apple diagnostics (2026-12-06)

Run 47673227345 published and checksum-verified 417 presentations from the
418-release baseline; the single reduction is the reversible Helpers Street
Boys grouping. It contains 55 artist-level genres, no album-level genres,
67 label names, six official label URLs, 19 Apple album/artwork links,
37 Apple artist links and two Electric Eye artist links (Clutch and Floor
Jansen). The Apple artist fallback uses previously verified crosswalks even
when no album is available, with no new request per release. Doro remains
unresolved after a transient HTTP error and is in retry cooldown.

Apple album matching now uses a shared stage-by-stage rejection classifier
for diagnostics and matching, distinguishing incorrect artist, title, type,
track count, edition, date, URL and storefront. Direct-attempt cache entries
retain the counts. Typographic apostrophe/dash differences are normalized
without stripping descriptors; artist, edition, date and storefront checks
remain mandatory. These changes are tested; the resulting rejection
distribution and further coverage improvement have not yet been measured.
Manual entry, broad genre orchestration and durable remote recovery remain
unfinished. The public renderer is owner-managed and production is inactive.

## Independent Apple artist fallback (2026-12-06)

Hosted preview run 47673000827 published 417 presentations from the prior
418 records, grouping only the two identical Helpers Street Boys rows and
recording a reversible presentation alias. It has 51 artist-level genres,
15 Apple album/artwork links, 13 Apple artist links and two Electric Eye
artist links (Clutch and Floor Jansen). Clutch's independently corroborated
member identity is reused from the snapshot; Doro encountered a temporary
HTTP error and remains in cooldown.

Apple artist URLs are now independently resolvable from an existing unique
MusicBrainz or Wikidata-to-Apple crosswalk, without requiring an album match.
Conflicting crosswalks are rejected and Electric Eye remains preferred. An
offline projection produced 29 total artist links versus 15 in the hosted
baseline, without new provider requests. Hosted publication of this fallback
remains to be verified. Manual entry, richer genre orchestration, Doro live
resolution and durable private-state recovery remain unfinished.

## Artist crosswalk and presentation grouping (2026-12-06)

The Electric Eye snapshot now retains indexed members and direct article
associations. `engine.artist_crosswalk` compares distinctive exact/alias
identity against independently obtained MusicBrainz band members and either
two indexed members or a matching member in a directly associated article;
ambiguous names, conflicting identifiers and missing evidence fail closed.
It deduplicates work by artist ID and caches retry outcomes. In a bounded
live batch Clutch was resolved from three corroborating members; its crosswalk
is retained in the snapshot and inherited by future releases. Doro's attempt
encountered an HTTP error and is in retry cooldown; Floor Jansen remains
supported by the earlier Wikidata path. Offline preview projection preferred
the verified Clutch archive URL over Apple without losing the Apple album link.

The official linked release page and MusicBrainz both show the full title
`I Seed It That Way (Tous nos plus grands classiques)`, so no parenthetical
text was stripped. The preview groups exact indistinguishable presentation
duplicates only when artist ID, full title, date, type, edition, catalogue
numbers and displayed metadata agree. Backend records remain separate;
the public payload records reversible presentation aliases, and a versioned
separation policy can force records apart. An offline build against the
previous preview's regression guards produced 417 rows from 418 by grouping
the two Helpers Street Boys entries. Hosted results remain to be verified.

Still outstanding: a live Doro bridge, artist-independent Apple matching,
genre orchestration, manual-entry publication, additional source work and
durable private-state transport/recovery. No production or Blogger changes.

## Collision review sample (2026-12-06)

Two MusicBrainz release groups in the Helpers Street Boys exact-name/date
collision each describe an official album and each contains a different
release ID dated 2026-12-06. The sampled response did not establish that the
releases are the same edition, so neither record was merged or suppressed.
The other collision groups remain for authoritative review.

## Latest isolated preview (2026-12-06)

Run 47652675457 succeeded; its immutable asset and pointer checksum verified.
It contains 418 releases, 44 artist-level genres (10.53%) and no album-level
genres, 67 label names, six official label links, 13 verified Apple album
links and artwork URLs, 12 Apple artist links and one Electric Eye artist
link. The two new official label links come from reviewed entity mappings;
the two additional genres and one Apple match came from the existing bounded
preview workflow, not the five-query diagnostic sample below. The preview
cache is newer than the runtime seed and must be merged in the next rebuild.

## Source and private-state handoff (2026-12-06)

The owner reports applying the test-page renderer correction; frontend and
Apple presentation are owner-managed and were not re-audited this turn.
MusicAvis says its feed derives from Wikipedia; its advertised feed's twelve
dated entries were empty and covered today and past days only. It is not an
independent corroborator or useful upcoming source in this sample. Its
downstream reuse terms remain unreviewed.

`docs/private-runtime-state-plan.md` records a proposed private-repository,
immutable-release-asset design and minimal owner setup. This is not an
implementation or a recovery demonstration. Private GitHub storage requires
source-retention permission and appropriately scoped authentication; no
restricted source data or credential was published.

## Metadata audit and label-site mappings (2026-12-06)

Registry: 138 sources, comprising 58 adapter-tested, five shadow-validated,
52 pending, 20 manual-only and three blocked; 63 have adapters. Apple cache:
12 verified releases, 71 unresolved legacy artist records, 40 Wikidata
crosswalks without an Apple artist ID and 25 with one; direct attempts include
12 verified, nine rejected and six absent. Five bounded French Apple searches
for releases lacking a crosswalk took 14.3 seconds and returned no result
meeting existing strict album matching even under a hypothetical candidate
artist ID; no uncorroborated results were promoted. This small sample does not
establish which individual matching requirement failed.

MusicBrainz's published license distinguishes CC0 core data from supplementary
noncommercial/share-alike data; its genre-entity assignments use user tags.
Those genre assignments remain excluded from public commercial preview pending
clearance. Two reviewed entity-level official URL mappings, Season of Mist and
Memphis Industries, have been added using their own sites; mapping a URL never
establishes a label assignment. Thirty Tigers describes itself as a
distribution/label-services business; its existing attribution requires
separate review rather than assuming it is a record label. Private durable
state and recovery remain unimplemented.

## Latest renderer and editorial checkpoint (2026-12-06)

Isolated preview run 47651643289 succeeded and its pointer checksum was
verified: 418 releases, 42 artist-level genres (10.05%), no album-level
genres, 67 label names, four official label links, 12 Apple album links,
12 artwork URLs, 11 Apple artist links and one Electric Eye artist link.
The unmodified test page still drops all those optional URLs; the exact
unapplied patch and responsive-cover adjustment are in
`docs/test-page-renderer-patch.md`. Eleven earlier artwork URLs returned
image/jpeg HTTP 200; one was displayed independently in a browser, while
zero were verified visible within the existing upcoming calendar.

`engine.editorial_diagnostic --checkpoint-root PATH --today YYYY-MM-DD` is a
read-only audit of existing assessment/type/edition values and exact
artist/title/date collision groups; it never merges records or selects
releases. The offline 485-upcoming-record checkpoint had all 485 in research
and 12 collision groups. These groups are leads, not proven duplicates.
Durable remote recovery and frontend application remain outstanding.

## Verified internal link in isolated preview (2026-12-06)

Hosted runtime run 47651450776 and preview run 47651526986 succeeded. The
checksum-verified 418-record payload now contains one independently
corroborated Electric Eye artist link (Floor Jansen), 12 Apple album links,
11 Apple artist links, 12 Apple artwork URLs, 40 artist-level genres (9.57%),
zero album-level genres, 67 label names and four official label links. The
owner's current Blogger renderer drops these URLs, so the internal link and
artwork are not yet visible there. See the unapplied exact renderer patch.
The newer preview cache must be merged into the next runtime checkpoint.
Durable restricted-data-safe remote state and production recovery remain open.

## Renderer and Electric Eye identity audit (2026-12-06)

The actual isolated Blogger test page loads 418 records but its `normalizeRow`
discards `artwork_url`, `album_url`, `artist_url` and label URLs; its cover
renderer expects `r.cover`. Thus no upcoming covers or artist/album links can
appear even though the payload contains them. All 11 current artwork URLs
returned HTTP 200 `image/jpeg`; one was independently displayed in a browser.
That does not mean they are visible in the unmodified calendar. An exact
unapplied frontend patch is in `docs/test-page-renderer-patch.md`.

Offline index comparison found 25 exact-name candidate releases, most without
an independently corroborated index identity. One (Floor Jansen) uniquely
matched a reviewed index Wikidata entity and the release artist's cached
MusicBrainz-to-Wikidata entity; the indexed artist page returned HTTP 200.
The matcher now supports this exact reviewed-entity crosswalk, rejects
conflicts and records identity provenance. An offline 511-record rebuild yielded
one verified internal link. Hosted publication has yet to confirm it. No
name-only match was promoted.

## Latest verified isolated preview (2026-12-06)

Run 47649354318 used the schema-7 runtime seed and published 418 releases.
The checked asset has 32 artist-level genres (7.66%), zero album-level
genres, 67 label names, four official label links, and 11 each of verified
Apple album links, Apple artist links and artwork; there are no verified
Electric Eye artist links. The preview cache is newer than the seed and must
be merged into the next runtime checkpoint. Durable remote state, wider
qualified source coverage and substantially higher genre coverage remain open.

## Hosted schema-7 checkpoint (2026-12-06)

Run 47649210261 restored and merged caches, rebuilt and captured a schema-7
checkpoint, and passed publication rehearsal; the downloaded bundle verified
independently. Its 511 records include four Apple matches and 86 classified
records. A later preview run 47649201732 retained 418 public releases and
raised coverage to 27 artist-level genres (6.46%) and seven each of verified
Apple album links, artist links and artwork; 67 have label names, four have
official label links and zero have verified Electric Eye artist links. The
preview caches have advanced beyond that checkpoint and will be merged into
the next runtime rebuild. The pointer and immutable asset checksum verified.

## 90-day hosted inventory and preview (2026-12-06)

Retained-source run 47648611604 succeeded with 511 inventory records, 485
upcoming and 418 ListenBrainz candidates. Preview run 47648983161 published
418 releases, up from 119, with 67 label names, four official label links,
24 artist-level genres (5.74%), no album-level genres, four verified Apple
album links, four Apple artist links and four Apple artwork URLs; verified
Electric Eye artist links remain zero. The public asset checksum was verified.
Month counts are 101 December, 177 January, 126 February and 14 March.
These are candidates, not an editorially calibrated selection.

Runtime restoration now merges the checked preview evidence caches by
timestamp before rebuilding, rejecting equal-time conflicts. Preview seed
points to the new retained checkpoint. Runtime artifacts still expire after
three days. A public state branch cannot safely hold the complete bundle in
plaintext: it includes source data whose public redistribution is not cleared.
An appropriately protected, bounded durable remote-state design and a fresh
runner recovery from it remain necessary before production.

## Standard export Apple evidence (2026-12-06)

Schema 7 retains verified, identity-bound Apple album/artist links, artwork,
provenance and display conditions in the normal inventory and export. The
shared matcher is also used by the preview; schema 6 checkpoints remain
readable. An offline rebuild of the restored 212-record checkpoint with the
persisted caches produced four verified Apple album matches and four artwork
URLs, without provider requests. Evidence survives cache-free rebuilding only
while the complete release identity and dates remain unchanged. The owner
handles frontend presentation. Durable remote state remains unfinished.

## ListenBrainz 90-day comparative probe (2026-12-06)

A single 90-day request took 0.94 seconds and returned 306,729 bytes: 708 raw
rows, 71 with secondary release types, and 418 distinct eligible primary
album groups with full dates. Of those, 120 fell within 30 days and 298
beyond; month counts were 101 December, 177 January, 126 February and 14
March. These are discovery candidates, not a measured increase in the public
inventory: overlap with retained releases, editions, date accuracy and
editorial relevance require reconciliation. Only sparse unverified source
tags mapped to the genre taxonomy. The adapter now requests the documented
90-day maximum with the existing parser, duplicate checks and retention rules;
its effect on the published preview remains to be measured in a fresh run.

## Standard export Wikidata evidence (2026-12-06)

Cached Wikidata artist styles now enter the normal inventory assessment,
genre evidence and classifications through the same identity-bound helper used
by the preview. They are artist-level, strongly supported evidence, not
album-level confirmation. An offline rebuild of the restored schema-2 bundle
produced 83 genre-classified records out of 212 inventory records (39.15%;
this is not the public-preview coverage). A subsequent rebuild without a
cache retains the evidence only while the artist identifier is unchanged.
Apple evidence is still not integrated into the standard export. Runtime
artifacts still expire and durable remote state remains unimplemented.

## Verified preview and runtime-cache rehearsal (2026-12-06)

Hosted preview run 47646744928 published 119 upcoming releases: 67 with
label names, four with official label links, 22 with artist-level genres,
and three each with verified Apple album links, artist links and artwork.
The immutable public asset's checksum was verified against its pointer.
Apple artwork carries its source and promotional-badge condition; the owner
is responsible for frontend compliance. Matching uses a unique Wikidata
MusicBrainz-to-Apple artist crosswalk and strict album identity checks.

Runtime bundle schema 2 captures Apple and Wikidata caches with the existing
validated checkpoint and enrichment caches; schema 1 remains restorable.
Hosted shadow run 47647110200 exercised capture after restoration and a
discovery-independent rebuild. This is not durable remote production storage:
the Actions artifact expires, and cached Apple/Wikidata evidence is not yet
incorporated into the standard backend export. Genre coverage remains 22/119
(18.49%), well below the requested 85% target; broader eligible inventory,
source qualification, identity corroboration and production recovery remain
open. No production publication or Blogger changes were made.

## Direct Apple search with independent artist crosswalk (2026-12-06)

A bounded sample checked three upcoming releases plus a known released-album
control. Wikidata's independently verified P434/P2850 artist crosswalk and the
French Apple Search API produced one exact upcoming match: Patty Gurdy,
*Greatest Melodies of a Decade*, including the album and artist links and
Apple artwork URL. One search returned no results; one returned only other
releases. The known Radiohead album was also present. The verified match was
persisted with its source and badge-condition metadata; the local projection
contains 119 releases, 67 labeled, 22 artist-level genres, one Apple album
link, one Apple artist link and one artwork URL before the subsequent hosted
run. No MusicBrainz-to-Apple URL relationship is required for this
path. Missing crosswalks, absent results, rejected results and transient
errors remain distinct and cached; conflicting identity evidence is rejected.

## Apple artwork URL retention (2026-12-06)

When a verified Apple album match supplies an HTTPS Apple CDN artwork URL, the
match cache now retains the URL, Apple Search API provenance and a conditional
promotional-badge requirement. At that earlier checkpoint artwork had not yet
been projected; the later owner-authorized preview results are recorded above.

## Latest isolated-preview checkpoint (2026-12-06)

Hosted run 47644699598 left 119 upcoming public releases, 67 with label names,
four with verified official label URLs, and 22 with strongly supported
artist-level Wikidata genres (18.49% of the complete public inventory).
Artwork and verified Apple/internal artist links remain at zero. The Apple
cache contains 73 unresolved artist cases after hosted run 47645543315; the
group-link fallback has not yet yielded a match. Wikidata has processed 108
artist IDs. A five-release-group
sample for Wikidata album-level genres returned no matches after about 25
seconds; defer broader probing until a higher-yield route is identified.

Hosted run 47644648473 successfully exercised the guarded rollback workflow
against the already-current asset; the displayed generation did not change.
The preview's per-record regression guard also protects existing official
label links and rejects loss of an upcoming release unless the backend records
expiry or a redirect to a published replacement. At this checkpoint the
runtime-state artifacts expired, and Apple and Wikidata caches were not yet
included in the runtime bundle or standard backend export; see the newer
rehearsal above. The existing Blogger
renderer has not been inspected for support of the new optional link fields.
Main production deployment, broader source rights, artwork, genre targets,
artist matching and durable remote backend state remain unfinished.

## Published isolated preview and rollback (2026-12-06)

Hosted preview run 47644286015 published the newer checkpoint: 119 releases,
67 with label names, four with reviewed official label links, and 17 with
Wikidata-backed artist-level genres. Artwork, Apple album links and artist
links remain at zero. Explicit test-preview rollback now verifies both current
and target checksums, requires the expected current asset, rejects unsafe
source-bearing legacy payloads, and atomically changes only the pointer. The
rollback path is regression-tested locally; it has not been exercised against
the live test branch. Persistent production state, wider cleared discovery,
Apple linking, artwork and genre coverage remain outstanding.

## Fresh retained-mode hosted checkpoint (2026-12-06)

Manual run 47643849293 restored the earlier runtime bundle, collected sources,
and completed guarded reconciliation and local publication validation. Its
checkpoint contains 212 records, 186 with upcoming dates, and 63 qualified
sources reported complete. An isolated preview projection from this checkpoint
passed the previous-generation gates and increased the eligible public count
from 107 to 119, with 14 artist-level genres, 67 labeled releases and four
reviewed official label links. This is a shadow checkpoint, not production.
The subsequent hosted preview must still be verified after publication.

## Reviewed label URLs (2026-12-06)

The preview may attach an exact reviewed official-site mapping to an already
verified record-label assignment; it never infers an assignment from a label
name alone. Three mappings were checked against the labels' own sites:
https://label.napalmrecords.com/, https://www.playitagainsam.net/pages/about,
and https://room40.org/. An isolated projection produced four releases with
official label links. Direct preview builds now verify the complete runtime
bundle and compare timezone-aware publication timestamps.

## Guarded live-discovery rehearsal (2026-12-06)

The manual runtime shadow workflow has an optional `retained` mode: it
restores a validated bundle, collects qualified sources, and invokes the
existing guarded retained-source reconciliation before checkpointing. The
strict qualification workflow remains unchanged. This mode is isolated from
production and requires hosted validation before it can be considered proven.
The latest preview run 47643604595 published 107 releases, 67 with labels and
six with Wikidata-backed artist-level genres; no Apple links or artwork were
published. The cache had examined 50 Wikidata artist IDs and 43 Apple artist
relationships; the new release-group fallback has not yet yielded a match.

## Preview enrichment progress (2026-12-06)

Hosted run 47643314173 published 107 upcoming releases, 67 with label names,
four with Wikidata-backed artist-level genres, and no artwork or artist/album
links. The Wikidata cache covered 35 artist IDs; the Apple cache contained 39
unresolved artist relationships. A second Apple path now checks a unique
MusicBrainz release-group-to-Apple album relationship and then independently
matches the French storefront result by artist, title, type and date. Its
live yield is not yet established. Apple promotional artwork still requires a
compliant badge in the eventual frontend and is not exposed here.

For the seed underlying this preview, 174 records have future dates as of
December 6: 107 ListenBrainz, 59 HeavyMusicGuide, five Metal Blade and three
Numero Group. The latter 67 lack cleared public reuse; the original reported
190-entry page has not been recovered for an exact row-by-row comparison.
Do not equate the current 107-entry preview with full inventory coverage.

## Identifier-backed Wikidata genre batch (2026-12-06)

A separate, cached preview enrichment matches a single MusicBrainz artist ID
to a unique Wikidata P434 entity and classifies recognized P136 labels as
strongly supported **artist-level**, not album-level, genres. Ambiguous IDs,
collaborations and unknown labels remain unclassified. Wikidata structured
data is CC0; no provider links or provenance are emitted in public rows.
One live five-artist batch produced one usable classification, and an isolated
preview build showed one classified release out of 107. A 25-artist query timed
out, so the workflow uses at most three five-ID batches per run and preserves
each successful batch if the provider fails. Hosted run 47643020502 published
one artist-level classification among 107 releases. Coverage targets and
durable integration with the main backend remain open.

## Apple-enabled preview rehearsal (2026-12-06)

Hosted preview run 47642453228 completed successfully. Its first bounded batch
stored seven unresolved artist crosswalks and two temporary failures; it found
no verified Apple links. The public payload remains at 107 releases. The cache
is retained on the isolated test branch, and new/unattempted records are
prioritized ahead of old attempts. Negative matches retry faster as release
dates approach; transient errors have a one-hour cooldown. This is not yet a
runtime-bundle cache or a complete Apple integration. Apple promotional art
remains withheld pending compliance with the badge conditions in
https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/.

## Isolated preview and Apple work (2026-12-06)

The active preview is on the separate `test-publication` branch, not main.
Its 107 entries come from a 197-record runtime seed and are limited to dated,
ListenBrainz-backed MusicBrainz core data. A later local 208-record checkpoint
has 179 upcoming: 112 ListenBrainz observations, 59 HeavyMusicGuide, five
Metal Blade and three Numero Group. These are not a reconstruction of the
original 190-entry page. The latter three sources lack cleared public reuse;
their records cannot simply be republished. Existing artwork is link-only and
MusicBrainz genre associations are supplementary CC BY-NC-SA data, unsuitable
for unreviewed commercial publication. See MusicBrainz's data-license and
database documentation. Further independently licensed sources and matching
are needed before the lost inventory, images and genres can safely return.

The preview no longer exposes discovery-source names or links; it can project
licensed/public-domain artwork, verified official label URLs, and confirmed
Electric Eye artist links when present. A previous-generation checksum and
per-record metadata-loss guard were added. Against the current seed the
result remains 107 releases, 67 labeled, zero cleared artwork, genres or
artist/album links. The actual Blogger renderer's support for the new optional
fields is not established by this backend test.

Apple affiliate URL formatting now centralizes token `1010lScn`, `l=en`, and
the French storefront default. A separate bounded, cache-first maintenance
prototype requires a unique MusicBrainz artist-to-Apple URL relationship and
strict album matching. The isolated preview workflow now stores its separate
Apple cache on the test branch and projects eligible matches, with internal
artist links taking precedence; it is not yet part of the backend runtime
bundle or standard export. A five-request local live attempt produced three unresolved artist links
and two HTTP 503 errors, not a verified album. Runtime-bundle cache durability,
artwork rights, standard-export integration, independent hosted live testing
and actual link coverage remain outstanding. Failures are retried after one
hour and do not replace prior positive matches. Apple Search API artwork is
not exposed until the presentation satisfies Apple's applicable promotional
badge requirements. Do not treat this as completed Apple integration.

## Discovery date boundary (2026-12-06)

Discovery adapters and enrichment-queue release-date prioritization now use
Europe/Paris rather than the runner's local date. The issue appeared when a
UTC-hosted shadow ran after midnight in Paris; tests cover that boundary.
The second retained-data replay preserved all prior IDs with 208 total records
and 179 dated upcoming records, while Metal Blade remained unavailable.

## Source-shadow retry (2026-12-06)

Unified shadow retry 47582040071 again failed its strict gate because Metal
Blade was unavailable from the hosted runner. A separate manual HeavyMusicGuide
diagnostic, run 47582461799, succeeded. The earlier isolated retained-data
rehearsal demonstrates recovery from a Metal Blade outage, but a healthy full
run after these changes has not yet been established.

## Source-specific diagnostics (2026-12-06)

A read-only single-source diagnostic now checks qualification, candidate and
genre-evidence counts, and the strict expected-yield health gate. It is also
available through a manual-only GitHub shadow workflow. A local ACT diagnostic
completed after the earlier runner network failure, but returned an empty feed;
its useful release yield remains unresolved.

## CDCat source qualification (2026-12-06)

CDCat offers a documented free API with CC BY-SA catalogue metadata; artwork
and lyrics are excluded. One five-record sample showed no upcoming release,
and included publisher rather than performing-artist bylines. It is manual-only
pending demonstrated relevant future yield, safe artist extraction and a
reviewed attribution/share-alike plan; a five-record sample is not a census.

## Independent runtime shadow runs (2026-12-06)

Manual-only GitHub rehearsal 47581860670 bootstrapped from an earlier healthy
unified-shadow artifact, processed three bounded enrichment jobs, verified a
local publication and uploaded a runtime bundle. Rehearsal 47581907649 restored
that bundle in a separate runner, processed three more jobs and uploaded a new
bundle. Downloaded artifacts verified successfully: both retained the same 197
release IDs and 228 queue jobs; cumulative attempts increased from three to six.
These are shadow runs seeded from an older discovery artifact, not proof of a
live scheduled run, remote publication or durable production retention.

## Metadata provenance preservation (2026-12-06)

Duplicate label assignments and artwork URLs now combine distinct provenance
instead of discarding later sources. Conflicting artwork usage-rights claims
are conservatively reduced to link-only. Territorial label and catalogue-number
differences remain separate.

## Alligator source qualification (2026-12-06)

Alligator Records has a relevant upcoming blues announcement and permits its
news path in robots.txt. A publisher-advertised subscription or explicit
automated collection and redistribution permission was not located, so the
source is manual-only pending further permission evidence. This does not
assert an explicit automation prohibition.

## Export identity validation (2026-12-06)

Export validation now rejects duplicate authoritative release-group IDs and
duplicate source-observation IDs, in addition to duplicate public release IDs.
Existing validation checkpoints remain readable. This strengthens the local
publication gate; cross-source provisional matches still require review.

## Inactive runtime workflow and enrichment-only path (2026-12-06)

The inactive daily/manual template now restores and captures runtime bundles
and supports full collection, enrichment-only and validation-only modes.
An enrichment-only command has been tested against the restored 204-record
checkpoint, retaining source observations and history. Date-driven expiry now
uses the Paris date in both collection and enrichment-only runs. The template
has not been installed or executed in GitHub Actions; remote durable storage,
source-specific modes, atomic remote promotion and deployment remain open.

## Portable state snapshot (2026-12-06)

An immutable local runtime bundle now captures a verified checkpoint with the
genre queue, genre cache, label/artwork cache and Electric Eye snapshot.
Checksums and checkpoint cross-file consistency are verified on capture and
restore; restore refuses to overwrite an existing destination. An isolated
204-record state and 241 queue jobs were captured and restored successfully.
The bundle is local only: durable remote transport, workflow integration,
Apple caches and independent backup retention remain outstanding.

## ListenBrainz release-tag retention (2026-12-06)

The fresh-release response exposes `release_tags`, previously discarded.
The adapter now retains these as provisional album-scoped evidence with
ListenBrainz provenance, never as confirmed genre on their own. An isolated
one-request refresh returned 112 album candidates, nine with tags; the
retained inventory grew to 204 records and 23 have provisional-only genre
hints. Confirmed genre coverage remained 62 records (30.39%). Tag origin and
confidence are insufficient to treat unreviewed tag clouds as authoritative.

## Apple matching groundwork (2026-12-06)

An offline Apple Search API result matcher now requires a separately verified
Apple artist ID and exact name, title, date, storefront and unique album match.
It rejects short or track-specific results, multiple artists and unverified
editions; tests cover ambiguity and affiliate query formatting. This is not a
live provider integration: no artist crosswalk, persisted Apple cache, exported
links or verified affiliate token has been established. Apple promotional
artwork requirements also remain for later frontend integration.

## Degraded shadow recovery (2026-12-06)

Strict unified shadow run 47579880713 failed closed: ACT reported network
unreachable and Metal Blade timed out. HeavyMusicGuide completed with 59
records and 59 explicit genre categories. Replaying the same artifact in an
isolated retained-data build preserved previous observations and produced 200
inventory records, 175 dated upcoming records, 62 classified records (31.0%
overall; 35.43% upcoming), and seven retained observations. A local immutable
publication of that checkpoint and rollback to the previous validated local
generation both succeeded. This does not constitute a hosted production
publication test; provider reuse restrictions and durable hosting remain open.

## Bounded MusicBrainz dump import (2026-12-06)

The streaming importer now enforces configurable scan, match and line-size
ceilings, deduplicates release-group identifiers, and reports partial results
when a limit or malformed input is encountered. A synthetic 100,000-line
stream completed with one deduplicated record and approximately 4.9 KB of
traced Python allocations after the fixture was constructed. This is a bounded
synthetic check, not validation of the full upstream archive; the full dump
remains resource-blocked and has not been promoted to an automated source.

## Artist link safety (2026-12-06)

Electric Eye artist URLs now require a matching MusicBrainz identifier and an
indexed direct or reviewed article association. Prior name-only URL matches
were provisional and must not be used as live artist links. Re-enriching the
197-record shadow inventory retains 12 provisional matches but exports zero
verified Electric Eye artist URLs. The refreshed snapshot contains 418
identities with usable style evidence after the taxonomy expansion.
On 2026-12-06 in Paris, the same shadow inventory contains 174 dated
upcoming records, of which 62 have classified genres (35.63%); the lower
upcoming total reflects dates passing, not deletion. A local publication
rehearsal passed with the corrected link gate.

## Explicit subscription genres (2026-12-05)

HeavyMusicGuide's publisher-advertised calendar subscription supplies an
explicit `CATEGORIES` value per release. The qualified adapter now retains
these as source-supplied album-level evidence; generic calendars do not gain
this behavior. An isolated live refresh returned 59 records, all with usable
categories. Against a copy of the validated 197-record inventory, 59 records
were newly classified: total coverage is 62/197 (31.47%), or 62/186 (33.33%)
among dated upcoming records. Source identity and existing records remained
stable. This source is qualified for shadow subscription use only; public
redistribution rights remain unresolved. Further coverage is required.

## Genre scheduling and coverage diagnostics (2026-12-05)

The incremental MusicBrainz queue seeds existing positive and negative cache
entries, rotates failed lookups, spaces requests, prioritizes near releases,
and persists retries and errors after each request. Its future production
storage is still to be wired. The exact taxonomy now includes alternative,
indie, electronic, Americana and hip-hop as distinct, potentially overlapping
families. On the existing 197-record validation inventory, cached evidence
classifies 3 releases (1.52%), including 3 of 186 dated upcoming releases
(1.61%). This remains far below the requested coverage target. One bounded
25-request run returned 17 negative results, eight failures and no new
positive results; failures remain retryable. Diagnostics expose the full
inventory, upcoming subset, source contribution, evidence scope and changes.

## Local publication safeguards (2026-12-05)

Local shadow publication now creates content-addressed export assets and
manifests, verifies checksums and schema, guards stable IDs and unexpected
upcoming-inventory collapse, serializes writers, and atomically promotes a
pointer. Previous generations can be verified and explicitly restored. Tests
cover interrupted promotion, idempotency, corrupt or missing assets, invalid
checkpoints, identity loss, collapse and rollback. This is an isolated local
implementation; durable remote storage and atomic hosting promotion remain
unfinished and publication is not activated.

## Electric Eye snapshot and retention update (2026-12-05)

A read-only, commit-pinned snapshot combines 851 indexed identities and
1,165 additional reviewed mapping identities. It retains 386 identities with
usable exact style evidence, reviewed provenance and available artist URLs.
On the 197-record validation inventory, 12 records have unique provisional
artist matches, including 10 Electric Eye URLs. Confirmed genre coverage is
unchanged at 1 record (0.51%); name matches remain hints until identity is
corroborated. Schema 6 exports match confidence and scoped genre evidence.
The backend has no runtime dependency on the concert repository.

Retained-source staleness now raises warnings after seven days and critical
warnings after 30, preserving observations. Strict qualification and the
production failure-count limit remain in place. The scheduled publication
template remains inactive; durable production storage, atomic promotion and
rollback remain unfinished, so the project is not yet MVP production ready.

## Cache-first genre and production preparation (2026-12-05)

Genre maintenance now uses a persistent MusicBrainz release-group and
single-artist ID cache, independent of discovery. It retains structured,
positively voted genre names and source links, bounds and spaces requests,
retries failures, and refreshes cached entries after 90 days. The export adds
genre evidence and coverage diagnostics (schema 5); schema-4 checkpoints still
verify. The first bounded live sample cached 56 release groups and 39 artists;
one of 197 current records received a recognized genre (0.51%). Many responses
had no qualifying genre and some returned 503. Coverage remains a significant
open task, not a basis for claiming the genre requirement is complete.

The backend now has an explicit retained-data mode with a failure-count ceiling.
The later update above replaces its original seven-day hard limit with warnings. Strict qualification remains the
default. A disabled production workflow template specifies daily and manual
triggers, shared concurrency, checkpoint restoration and validation. Its seed
artifact, durable backup, publication destination and atomic promotion remain
to be established before activation. No scheduled production job is active.

Updated: 2026-12-05 (Europe/Paris)

This document is the persistent hand-off for source integration and production
readiness. Source-state counts come from `data/source_registry.json`; a live
HTTP response alone never advances a source through the qualification ladder.

## Source integration

The current work retains all 138 registered providers and adds a
registry-driven adapter layer across general/rock, metal, punk, jazz, blues,
folk, country, soul/funk and archival coverage. Feed/API ownership, applicable
robots policies and published terms are reviewed before activation, and every
qualified endpoint is parsed with bounded requests. Adapter-tested sources are
not production-ready or editorially verified.

Current registry state:

- Total registered: 138
- Automated adapter sources: 63
- Successfully shadow-validated: 5
- Adapter-tested: 58
- Last successful unified-shadow result: 63 complete, 75 gated, 0 partial, 0 failed
- Unexpected-empty feeds still requiring usefulness review: 4 (`Stax`, `Rise Above`, `ACT`, `Smoke Sessions`)
- Blocked: 3 (`Matador`, `4AD`, `MusicBrainz core data dumps`)
- Production-ready/enabled: 0
- Manual-only: 20
- Audit/qualification pending: 52
- Registry entries with an automated, manual or blocked disposition: 86
- Remaining before every registry entry is integrated or justified: 52

The eleven sources added in this batch are Stereogum, Heavy Music HQ, Decibel,
Dying Scene, Prog Report, Jazzfuel, Blues Blast, KLOF Mag, Saving Country
Music, Delmark and Resonance. Their live probes validate access and feed
extraction only. Release-date usefulness, identity accuracy, unique yield and
reuse for public publication still require shadow evidence and review.

A focused post-integration shadow parsed all eleven feeds successfully with no
feed errors. Conservative headline triage produced one undated candidate
(Piers Faccini, *Fault Lines*, from KLOF Mag); the other ten feeds produced zero
release candidates in their current windows. They therefore remain
`adapter_tested`. The result is useful negative evidence: generic announcement
headlines alone do not yet provide adequate release-calendar yield.

The second feed batch adds Louder, Mojo, Ultimate Classic Rock, Punknews,
Marlbank, Blues Magazine, Blues Matters, The Boot, No Depression, SoulTracks
and Stereofox. All feeds were populated and parsed cleanly, but conservative
headline triage produced no release candidates in the observed windows.

The third feed batch adds Mascot, Peaceville, Southern Lord, Rise Above, Pure
Noise, Dischord, Blue Note, ACT, Verve, Edition and Smoke Sessions. Mascot and
Peaceville supplied 11 incomplete album announcements retained for research;
Pure Noise supplied one candidate and three research items. Rise Above, ACT and
Smoke Sessions returned valid but empty feeds and are explicitly marked
`unexpected_empty`; their live usefulness is unresolved. Verve's two current
items were non-release placeholders.

The fourth feed batch adds Ruf, Blind Pig, Little Village, Yep Roc, Stax,
Jalapeno and Ace. Ruf, Little Village and Jalapeno parsed cleanly without
current candidates. Blind Pig retained two incomplete announcements for
research. Yep Roc produced two undated, apparently historical candidates and
therefore has not established forthcoming-calendar usefulness. Stax returned
a valid but empty feed and is marked `unexpected_empty`. Ace exposed 153 rows
plus one historical 2022 item with an exact URL but an empty title. That URL is
now a reviewed exact exclusion; all other malformed entries still fail visibly.

The malformed SmoothJazz press feed is now formally deferred: all 31 observed
items had empty title elements, and article-body inference is not permitted for
identity extraction. The retained new-music feed parses 378 items without an
error, but has not established dated candidate yield. Deferral makes that
limitation explicit instead of leaving an irreparable feed in the active set.

The fifth feed batch adds Metal Injection, Clash, Pitchfork, All About Jazz and
Holler. Every feed is explicitly advertised by its publisher and parsed cleanly
under bounded requests. Metal Injection produced one candidate and one research
item; Pitchfork retained two incomplete album announcements for research; the
other feeds produced no candidates in their current windows. Pitchfork remains
shadow-only because its terms do not clear content reuse. All About Jazz's feed
directory explicitly permits compatible-site display, but its editorial yield
and accuracy are still unproven. No source was enabled or promoted.

The sixth feed batch adds Blabbermouth, Loudwire, No Ripcord, JazzWeek and
MusicRow. All five publisher-advertised feeds parsed cleanly with bounded
requests and zero feed errors. Blabbermouth produced one undated candidate and
three research items; Loudwire produced one research item; the other three
feeds produced no current candidates. The access scopes remain deliberately
narrow: Blabbermouth and JazzWeek are noncommercial research shadows,
Loudwire collection is confined to the specifically permitted RSS surface,
No Ripcord's supporter-only release calendar was not accessed, and MusicRow's
richer monthly calendar page remains uncollected. No source was enabled or
cleared for public content reuse.

ListenBrainz fresh releases is now a structured metadata adapter. It makes one
identified request per run against the documented public endpoint, uses a
30-day window within the published 90-day maximum, and retains only primary
albums with full dates and valid release-group identities. The bounded live
probe returned 746 releases and 282 deduplicated album candidates. They remain
unverified open-metadata candidates; the adapter collects no artwork, audio,
user history or personal data and is not production-enabled.

The next terms-first review resolved three more registry entries. The Bluegrass
Situation's publisher-hosted RSS feed parsed 20 announcements without error;
its current window produced no candidates or research items, so it remains an
unproven shadow source. Uncut was moved to `manual_only` because its robots file
delegates to a Search Only Terms contract restricting automated extraction and
dataset use. NME was also moved to `manual_only`: its current terms expressly
prohibit bots, crawlers, systematic collection and metadata harvesting outside
a narrow search/social-preview exception. Reachable RSS endpoints did not
override either publisher's terms, and neither restricted feed is configured
for collection.

The following aggregator review resolved Sputnikmusic and Album of the Year as
`manual_only`. Sputnikmusic's official terms prohibit unauthorized spidering,
scraping, data mining, harvesting and other automated gathering. Album of the
Year's official terms prohibit automated access, systematic retrieval, bots,
scrapers and data-gathering tools without written permission. Neither source
has an adapter or automated endpoint; Album of the Year's invitation to request
API/data-partnership access is recorded without treating it as permission.

The next label review resolved Stony Plain, International Anthem and New West.
Stony Plain's publisher-hosted WordPress feed parsed ten announcements without
error and retained one incomplete forthcoming-album announcement for research;
its robots policy permits the endpoint, though the homepage does not explicitly
advertise RSS. International Anthem is `manual_only` because its terms limit
Store content to personal, non-commercial use and prohibit reproduction or use
without permission. New West is `manual_only` because its terms expressly ban
robots, retrieval applications, scraping and data mining without prior written
consent. Reachable Shopify Atom endpoints do not override those restrictions.

Tru Thoughts' publisher-hosted WordPress feed was also qualified for shadow
discovery. Its robots policy permits the endpoint, the official terms contain
no automation restriction found in the review, and a bounded parse retained 16
announcements with no errors. The current headline window yielded no release
candidates or research items, so usefulness and public reuse remain unproven.

Merge Records is now `manual_only`. Its current official terms expressly
prohibit robots, spiders, scraping, data-gathering and extraction tools, AI
agents, and automated or manual means used to access the service. The general
crawl allowance and shopping-agent guidance in its robots file do not override
that workflow-specific restriction. No Merge endpoint is configured or
collected.

Partisan and Epitaph are also finalized as `manual_only`. Partisan's official
site terms limit materials to personal use and prohibit unapproved commercial
reproduction, distribution and public display. Epitaph's official store and
label-wide terms expressly prohibit spidering, crawling, scraping and screen
scraping. Neither source has an automated endpoint configured.

Relapse and Fat Wreck Chords are finalized as `manual_only` under current
official terms that expressly prohibit spidering, crawling or scraping. Fat
Wreck's publisher-hosted Atom feed is reachable, but endpoint availability and
robots allowance do not override those terms; it is not configured.

Season of Mist is also `manual_only`. Its international terms permit only
personal, noncommercial use and prohibit reproduction of its catalogue or
database; its North American store terms additionally prohibit automated
extraction and agentic-AI access. The identified catalogue is not collected.

Metal Blade is now adapter-tested through the RSS feed explicitly advertised
by its official homepage. A bounded 50-item parse completed with no malformed
entries. The expanded conservative label-headline grammar extracted seven
album candidates, five with explicit 2027 dates, while four incomplete album
announcements remained in research. This validates discovery only; dates are
still unverified and the source is not production-enabled.

Acid Jazz is finalized as `manual_only`. Its official terms limit supplied
site content to personal, noncommercial use and prohibit copying,
distribution, sale or transmission without permission. No automated endpoint
is configured.

## Implementation state

- Persistent schema-versioned inventory now retains source observations,
  stable identities, first/last-seen state, date history and source health
  without treating disappearance or failure as cancellation.
- Cross-source consolidation requires an authoritative release-group ID;
  weaker exact similarities enter a durable possible-duplicate research queue.
- Late authoritative IDs now consolidate provisional records safely, retain a
  permanent redirect for retired IDs, resolve obsolete duplicate-review items,
  and carry reviewed enrichment evidence forward through the redirect.
- Incomplete announcements use durable URL identities with occurrence counts,
  and manual research resolutions survive re-observation.
- Reviewed research decisions now have a strict versioned input file; unknown
  queue IDs, unknown record references, malformed timestamps and invalid
  statuses fail closed before a checkpoint can advance.
- Reviewed date, style and editorial evidence can enrich stable records;
  discovery dates remain unverified and registry genres remain hints only.
- Editorial scoring is policy-file driven and emits non-final assessment bands.
- Registry validation rejects duplicate providers, malformed endpoints,
  restricted sources with adapters and qualified sources without permission
  evidence; every backend build also requires exact shadow/registry coverage.
- Atomic content-addressed checkpoints retain hash-verified generations and
  export complete schema-versioned JSON plus JSONL without publication
  filtering. Verification also recomputes the inventory-to-export projection
  and checks exact JSONL equality. Explicit recovery can inspect or atomically
  restore the newest valid generation without deleting history.
- Strict shadow run `47451569403` passed the source-health and expected-yield
  gates with 61 complete sources, 77 gated sources, 186 candidates and 39
  adapter research items. A clean local backend build from that artifact
  retained all 186 releases, created one additional conservative duplicate
  review, exported 40 open research items and verified recovery. All 120
  regression tests passed before the research workflow commit.
- After Metal Blade integration, strict shadow run `47509661078` passed with
  62 complete sources, 76 gated sources, 200 candidates and 44 adapter research
  items. A clean backend build retained all 200 releases, added two conservative
  duplicate reviews, exported 46 open research items and verified checkpoint
  recovery. All 122 regression tests passed before the run.

- RSS/Atom, iCalendar, JSON-LD, MusicRow HTML and Wikidata discovery now use a
  registry-selected adapter layer and one normalized candidate contract.
- ListenBrainz fresh releases uses the same contract with one request per run,
  a fixed 30-day future window and exact release-group deduplication.
- Source failures remain isolated, collection is source-budgeted and
  deadline-bounded, and malformed candidate rows fail only their source.
- The unified workflow uploads its diagnostic artifact and then fails the job
  if any qualified source is partial, failed, deferred, missing an adapter or
  reports an unknown state. A green run therefore cannot conceal source loss.
- The strict health gate also fails when a source with a reviewed populated
  baseline unexpectedly returns zero announcements or structured candidates;
  the four explicitly reviewed empty feeds remain exempt until they establish
  a nonempty baseline.
- A failed Wikidata fallback slice is subdivided once under a ten-request cap;
  unrecovered coverage remains explicitly partial instead of being reported as
  complete. The post-push live shadow recovered all fallback slices.
- iCalendar rows retain provider attribution and deduplicate repeated UIDs.
- Candidate IDs are date-independent so a postponement does not create a new
  source identity.
- Structurally relevant but incomplete album announcements are retained in a
  validated research collection; generic news, reviews and singles are kept
  out to control noise.
- The bounded unified runner now supports the complete 138-source registry
  under the existing wall-clock deadline; sources beyond the deadline remain
  explicitly deferred and fail the strict health gate.
- The MusicBrainz CC0 JSON-dump importer is streaming and bounded-memory, but
  the current release-group archive is approximately 1 GB compressed and does
  not fit the zero-cost 12-minute runner envelope. It is explicitly
  resource-blocked rather than presented as an operational source.
- No source is enabled, no scheduled discovery is active, and no publication
  feed or Blogger component is deployed.

## Workflow evidence

At the initial audit, GitHub Actions had 53 runs: 28 successful, 24 superseded
validation runs cancelled by concurrency, and one historical Wikidata timeout.
Validation run `47390400433` passed all 71 tests in the first adapter batch.
Unified shadow run `47390427075` then completed with 17 complete sources, one
partial source and 120 gated sources. Its artifact showed 14 Wikidata rows, 59
HeavyMusicGuide rows, two Press Noise candidates and one KLOF candidate; the
other new feeds yielded no candidates. The historical Wikidata failure remains
corrected by a 30-day window with a 10-day sliced fallback.

Validation run `47392061060` passed all 78 tests after the second and third
batches. Unified shadow run `47392078929` completed in 2 minutes 18 seconds;
its downloaded artifact contained 39 complete sources, one partial source, 98
gated sources, 78 candidates, 34 research items and zero failed sources. The
candidate breakdown was 59 Heavy Music Guide, 15 Wikidata, two Press Noise,
one KLOF and one Pure Noise row.

Commit `4a29af0` was pushed after the fourth feed batch, 60-source budget,
SmoothJazz deferral and runtime upgrade. Validation run `47393515351` passed
all 78 tests on `setup-python@v7`. Unified shadow run `47393543448` succeeded;
its downloaded artifact contained 45 complete sources, two partial sources, 91
gated (`not_qualified`) sources, 80 candidates, 36 research items and zero
failed sources. SmoothJazz completed with its malformed press feed deferred.
Ace remained partial because of one malformed item. Wikidata timed out after
retaining 15 rows, so it was partial rather than failed. This evidence does not
promote any source to production readiness.

Commit `6ae99a6` hardened the Wikidata fallback and validation run
`47395593344` passed all 80 tests. Unified shadow run `47395618240` completed in
4 minutes 3 seconds. Its downloaded artifact contained 46 complete sources,
one partial source, 91 gated sources, 79 candidates, 36 research items and zero
failed sources. The broad Wikidata request timed out, but bounded subdivision
recovered 14 deduplicated rows with no residual errors; Ace was the sole
partial source. No source was promoted to production readiness.

Commit `2188b30` added the exact reviewed Ace exclusion. Validation run
`47396859192` passed all 81 tests. Unified shadow run `47396889882` completed in
2 minutes 33 seconds; its downloaded artifact contained 47 complete sources,
zero partial or failed sources, 91 gated sources, 80 candidates and 36 research
items. Ace parsed 153 announcements with zero errors and reported its one
reviewed exclusion explicitly. Wikidata completed with 15 rows. Transport
completion still does not establish editorial accuracy, unique yield, public
reuse clearance or production readiness.

Commit `8762697` added the fifth feed batch. Validation run `47398251573`
passed all 81 tests. The first unified run, `47398281139`, completed in 3
minutes 9 seconds but its downloaded artifact exposed a transient
HeavyMusicGuide runner-network failure: 51 complete sources, one failed source,
86 gated sources, 22 candidates and 39 research items. The provider endpoint
then returned HTTP 200 in a direct bounded reachability check. Retry run
`47399081835` completed in 2 minutes 57 seconds; its artifact contained 52
complete sources, zero partial or failed sources, 86 gated sources, 81
candidates and 39 research items. HeavyMusicGuide recovered its 59 candidates.
The five new sources all completed with zero feed errors: Metal Injection
produced one candidate and one research item, Pitchfork produced two research
items, and Clash, All About Jazz and Holler produced no current candidates.
The transient green-with-failed-artifact result prompted the strict post-upload
health gate described above; local validation now passes all 84 tests.

Commit `9719555` added the sixth feed batch. Validation run `47401242611`
passed all 84 tests. Strict unified shadow run `47401251815` completed in 3
minutes 2 seconds, including the post-upload health gate. Its downloaded
artifact contained 57 complete sources, zero partial or failed sources, 81
gated sources, 82 candidates and 42 research items. The five new feeds all
completed with zero errors: Blabbermouth contributed one candidate and three
research items, Loudwire contributed one research item, and No Ripcord,
JazzWeek and MusicRow contributed no current candidates. Transport health does
not expand any source's recorded permission scope or establish production
readiness.

Commit `ec0d149` added the ListenBrainz fresh-releases adapter. Validation run
`47402384266` passed all 89 tests. The first strict unified run,
`47402393374`, completed in 7 minutes 2 seconds and correctly failed its health
gate: ListenBrainz itself completed with 282 candidates, but four bounded
Wikidata slices timed out, leaving 57 complete sources, one partial source, 80
gated sources, 365 candidates and 42 research items. The artifact remained
available for diagnosis and no publication state was advanced. Retry run
`47403685077` completed in 3 minutes 22 seconds and passed the strict gate. Its
downloaded artifact contained 58 complete sources, zero partial or failed
sources, 80 gated sources, 365 candidates and 42 research items. ListenBrainz
contributed 283 deduplicated primary-album candidates, while Wikidata completed
with 15 candidates. This validates bounded transport and parsing only; the new
records remain unverified candidates and no source was promoted to production
readiness.

Commit `e0b62e8` qualified The Bluegrass Situation feed and recorded Uncut and
NME as manual-only under their published restrictions. Validation run
`47446311868` passed all 89 tests. Strict unified shadow run `47446366849`
completed in 3 minutes 2 seconds and passed the artifact health gate. Its
downloaded artifact contained 59 complete sources, zero partial or failed
sources, 79 gated sources, 386 candidates and 38 research items. The Bluegrass
Situation parsed 20 announcements with zero errors and produced no candidate
or research rows. ListenBrainz contributed 304 candidates and Wikidata
completed with 15. No restricted feed was requested by the unified runner and
no source was promoted to production readiness.

Commit `937204e` added the reviewed expected-yield regression gate. Strict
unified shadow run `47451569403` completed in 3 minutes 8 seconds and passed:
61 sources completed, 77 were correctly gated, and none was partial or failed.
The artifact contained 186 candidates and 39 incomplete-announcement research
items. Candidate volume is lower than the immediately preceding run because
the bounded live metadata windows changed; this is normal inventory input, not
deletion evidence. The persistent backend retained the artifact as 186 release
records and 40 research items, with no publication or website mutation.

Commit `ad1b49c` added the Metal Blade feed and exact label-headline extraction
fixtures. Strict unified shadow run `47509661078` completed in 3 minutes 25
seconds and passed every health and expected-yield gate. Its artifact contained
62 complete sources, 76 gated sources, 200 candidates and 44 source research
items; Metal Blade contributed seven candidates and four research items. The
complete local backend rebuild retained all 200 release records, exported 46
open research items and passed explicit recovery inspection. No production or
website state was changed.

The backend now includes additive record-label and artwork enrichment. Audited
official-label sources, source-native metadata, MusicBrainz release-level
label-info and Wikidata metadata converge through an identifier-keyed cache.
The schema preserves multiple labels, territories, imprints and catalogue
numbers with exact alias normalization and claim-level provenance; non-label
commercial entities are rejected. Export schema version 4 exposes flattened
integration fields and structured assignments, while diagnostics report label,
verified-label, catalogue-number and artwork coverage. Missing metadata does
not affect discovery, assessment or retention, and the normal build never
performs per-record enrichment requests.
The validated 200-release baseline currently has verified record-label metadata
for 77 releases (38.5%), catalogue numbers for 16 (8%) and artwork links for 86
(43%). The cache holds 115 of 116 reusable MusicBrainz release-group lookups;
one identifier remains retryable after a provider-side 503. MusicBrainz's
special-purpose `[no label]` entity is explicitly rejected and is not counted
as label coverage.

The current backend batch adds source-owned typed date and album-genre
evidence, territorial date projections and classified date history for
postponements, advancements and removals. Exact artist/title/type/date matches
between a provisional record and one authoritative release-group record now
enter a durable review queue; only an explicit reviewed resolution can merge
them, preserving redirects and stable downstream identity. JSON-LD and
Wikidata album genres can therefore classify records when their structured
claim maps unambiguously to the controlled taxonomy, while unknown or
multi-bucket styles remain visible for research.

ECM is the first dedicated direct label-catalogue adapter. Its official shop is
parsed for artist, title, catalogue number, product link, release month and
label-hosted artwork; exact dates come from a bounded set of product pages and
are retained as German territorial claims. The 2026-12-05 bounded inspection
found 37 catalogue cards but no December-or-later listing, so a zero-current
result is valid. Matador and 4AD were moved from pending to blocked because
their otherwise useful official shops return an AWS WAF challenge to bounded
non-browser requests; the backend does not bypass that control. Numero Group
now joins ECM with a one-request official preorder carousel, which
currently yields three exact US-dated albums with catalogue numbers and
link-only artwork. Light in the Attic is manual-only because its mixed retail
catalogue exposes mutable fulfillment dates, and Cherry Red is manual-only
under an explicit automated-extraction prohibition. Registry state is now 54
audit-pending, 58 adapter-tested, 5 shadow-validated, 18 manual-only and 3
blocked (84 of 138 sources dispositioned; 63 automated adapters).

Persistent lifecycle now marks a record `past` only when every current exact
source date precedes the build date. The record and its evidence remain in the
inventory and export, source disappearance has no lifecycle meaning, and an
explicit later postponement reactivates the same stable ID. Export diagnostics
report candidate/past totals. Exact structured genre aliases used by Wikidata
(`rock music`, `pop music`, `heavy metal music`, and their controlled peers)
now map without substring inference. Shadow artifacts must also match the
registry's automated/gated state, preventing stale pre-qualification artifacts
from advancing a checkpoint.
Every exported observation now also reports whether it was seen in its source's
latest run. Retained observations and records with no current observation are
counted diagnostically, making failure/disappearance retention observable
without converting it into cancellation or deletion.

Unified shadow runs `47536138245` and `47536879574` failed closed without
advancing backend state: the first saw a transient Metal Blade timeout plus
partial Wikidata coverage, and the retry isolated Wikidata as partial. The
genre-enriched Wikidata query now skips the timeout-prone 31-day broad request
and uses five deterministic seven-day slices with recursive subdivision under
a strict ten-request ceiling. Partial coverage remains a hard failure rather than being
accepted as a successful empty or incomplete run.

After four strict runs repeatedly returned partial Wikidata coverage despite
bounded slicing, Wikidata was removed from the live discovery gate and retained
as a manual/cached research and enrichment source. Existing observations remain
in persistent inventory. This preserves its structural genre/label value
without making a rate-limited public query service a six-hour build dependency.

Strict unified shadow run `47539220535` then passed in 3 minutes 19 seconds:
63 qualified sources completed, 75 were correctly gated, and none was partial
or failed. The artifact contained 197 candidates and 43 source research items;
Numero Group contributed its three direct catalogue records. A complete local
schema-version-4 backend build produced 197 persistent releases and 51 open
research items, and explicit recovery inspection found the generation
available. Diagnostics report verified label metadata on 80 releases (40.61%),
catalogue numbers on 19, artwork on 89 (45.18%), eight records with typed date
evidence, and all 197 observations seen in their latest run. Current confirmed
genre coverage is zero because the only live structured-genre provider was
operationally deferred; the typed JSON-LD/Wikidata machinery and exact taxonomy
remain tested, and unsupported source-level hints are intentionally not promoted.

## Blockers and deferred work

- 54 providers still need official endpoint, terms/feed, date-semantics and
  access qualification. Reachability and robots permission are not sufficient.
- Matador and 4AD have rich direct catalogues but are blocked by an AWS WAF
  challenge for bounded machine access. They require documented permission or
  an official API/feed, not an access-control workaround.
- `SmoothJazz` has a parseable new-music feed but no established dated yield;
  its structurally unusable press feed remains documented under
  `deferred_feeds` and must not be reactivated without an identity-safe parser.
- Stax, Rise Above, ACT and Smoke Sessions are valid but unexpectedly empty;
  none is production-ready.
- Ace's reviewed historical empty-title item has an exact URL exclusion; the
  live shadow reports it explicitly and does not suppress other malformed rows.
- MusicAvis transports successfully but the generic headline adapter has not
  produced release candidates; it needs a dedicated semantics review.
- Announcement feeds often contain no explicit release date in their headline.
  Article-body collection must not be assumed; investigate publisher-provided
  structured metadata or catalogue endpoints under separate access review.
- Expected-yield health baselines still need broader source-specific calibration;
  persistent reconciliation, reviewed research decisions, integrity-checked
  checkpoints, recovery and complete export are connected end to end.
- Main-branch protection, action SHA pinning and longer artifact retention are
  production-hardening tasks, not evidence that a source is integrated.

## Next actions

1. Qualify the next publisher-advertised feed batch using official evidence,
   then reuse the RSS adapter without provider-specific orchestration.
2. Give calendar/catalogue sources dedicated adapters where generic headline
   triage yields zero candidates, starting with MusicAvis.
3. Keep the MusicBrainz JSON dump route resource-blocked unless a documented
   storage/runtime budget outside the 12-minute runner is approved; continue
   using the bounded ListenBrainz adapter for operational open metadata.
4. Expand source-specific expected-yield baselines as additional qualified
   sources establish reviewed nonempty evidence, without converting empty
   feeds or disappearances into release-state claims.
