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
