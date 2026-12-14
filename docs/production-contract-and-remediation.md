# Production contract and exposure response

The production manifest endpoint, once the owner activates and a generation
has actually been published, is:

`https://raw.githubusercontent.com/AyamGoonce/electric-eye-album-releases/production/preview/public/current.json`

This URL is presently prospective; the isolated rehearsal did not create or
publish the production branch. The version-1 manifest has `asset`, `sha256`,
`count`, and `generated_at`; `asset` is `releases-<sha256>.json` relative to
that directory. Fetch the bytes, verify SHA-256 and filename before parsing,
then require schema version 1, mode `public-production`, matching count and
generation time, and unique release IDs. Use a last verified generation when
possible. Production output includes `attributions` as the renderer-compatible
list (currently empty) and `attribution_sources` as structured provenance.
Do not display discovery-provider names under the owner's existing policy.

MusicBrainz core data and Wikidata structured data are CC0 and do not require
attribution. This does not clear MusicBrainz supplementary fields, Wikipedia
text, artwork, trademarks, or third-party metadata. Apple promotional assets
remain subject to Apple's separate terms and owner-managed presentation. Do
not add new mandatory notices or data sources without a rights review.
Sources: https://musicbrainz.org/doc/About/Data_License and
https://www.wikidata.org/wiki/Wikidata:Data_access.

## Historical exposure: narrow, reversible preparation

Historical mixed-license assets remain publicly reachable. Removing files from
branch tips or blocking rollback does not erase Git objects, cached views,
clones or forks. Do not copy restricted historical contents into a new public
branch, issue, artifact, or log. Document the exact affected object IDs and
paths privately, along with rights and retention decisions; distinguish them
from cleared current assets. Preserve a minimal checksum-verified backup of
current cleared source, preview pointers and private runtime generation, with
restricted backup contents stored only where retention is authorized. Test a
restore into an isolated repository before any destructive intervention.

GitHub history rewriting changes commit identities, invalidates signatures,
and can break collaborators and references. No rewrite, force push, branch
replacement, deletion, or backup of restricted data is authorized merely by
this document. Prepare a path/object-scoped cleanup in a disposable private
clone, inspect its complete ref and object impact, test clean checkout, state
recovery and publication rollback, and obtain explicit owner approval of the
specific destructive operation and backup scope before execution. Coordinate
all collaborators and freeze writers to prevent reintroduction. GitHub states
that support may not purge non-sensitive data; cached SHA views, pull requests,
forks and external copies might remain. Request applicable support assistance,
verify every reachable affected ref and object after any approved cleanup,
and retain evidence of residual exposure. See
https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository.

## Activation

The owner must resolve exposure and applicable display/rights conditions,
confirm a healthy actual scheduled bulk refresh and subsequent incremental
retention, configure the separate frontend for the endpoint and mode above,
and explicitly authorize launch. Only then set repository variable
`EE_PRODUCTION_PUBLICATION_ENABLED` to `true` and dispatch the production
workflow with `confirm_activation` or allow its daily schedule. Verify the
published pointer and asset independently; keep the approved rollback list and
private state recovery available. Production is currently disabled.

## Launch-sprint evidence, 2026-12-14

The historical exposure and present projection are separate: the known old
objects are not in the current core-only projection or its approved rollback
set. Their continued availability remains an exposure requiring remediation,
but by itself does not change the license of independently cleared current
facts. The current projection and any display conditions still need their own
review; this is not a legal clearance for old material.

Confirmed historical targets include `data/genre_cache.json` blobs
`d3f4513864917070226faa830c348afdaad8b382` and
`e7ad4a5c0ecd0ff1f2364ae16ee94405fa32fa15`; ten historical versions of
`data/electric_eye_cache.json` with tag-derived evidence or notes; and old
preview asset blobs `94f2363fac97675ced619c0f561fd6c13433ee63`
(`releases-b12385e53ce9d03761ab6a347b12b01b336b83abe3663be042aebff3b49de85c.json`)
and `52fa2d9e6012021b0c77e31479d6c05b622cb412`
(`releases-71d256a4546003d99b01be9f61f7ce84c11ad4707f5c2a35ac3543aa662ad76c.json`).
These are confirmed targets, not a complete audit of every historical asset.
The 2026-12-07 rehearsal addressed the two cache paths, not these later
identified assets or today's subsequent commits. Do not execute it unchanged.
A complete object-scoped mapping, refreshed multi-ref rewrite rehearsal and
verification remain necessary before an owner approves any concrete force-push.

A private, independent code-only snapshot was created at branch
`cleared-code-5558218` of `AyamGoonce/electric-eye-album-releases-state`,
commit `3a4cc4a`. It contains 154 tracked Python source/test and workflow
files, a per-file SHA-256 manifest and the source commit; it excludes all
datasets, caches, Git history and public assets. A separate clone verified
every file and compiled the source. It is not a complete standalone project
or backup of restricted historical data. Current private runtime generations
are separately retained and were recovered on an independent hosted runner in
run `49312942799`; current permitted enrichment caches remain on the isolated
preview branch. A coordinated restoration test covering all three components
and a complete restricted-object inventory are still needed before rewriting.

Apple's Search API documentation permits promotional assets only for promoting
store content and requires assets to be proximate to a store badge. See
https://performance-partners.apple.com/search-api. The owner controls the
renderer and must satisfy Apple's current applicable program terms before
showing artwork. On a first production generation the operator may omit Apple
cache input and the promotional flag to omit that optional Apple metadata;
this also omits Apple links, not just artwork. Later removal is subject to the
existing metadata-loss guard; it must not be bypassed silently.
