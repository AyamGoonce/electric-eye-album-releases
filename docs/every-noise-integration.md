# Every Noise scheduled integration (implementation candidate)

The scheduled private refresh can now maintain a separate, validated
Every Noise cache in a schema-v3 runtime bundle. Existing v1/v2 bundles
remain supported. Only taxonomy-mapped genre labels and identity/retry
proofs are persisted, with a 20-artist request bound. Candidates come from
the checksum-verified upcoming preview and cached artist identities; conflicts
are rejected rather than guessed. The production and preview builders read
this cache only from the verified private bundle. Album-level and editorial
evidence still take precedence.

The new configuration is deliberately absent by default. To enable it,
after reviewing the source terms, configure repository variable
`EE_EVERY_NOISE_POLICY` with these exact fields:

- `source`: `Every Noise at Once`
- `retention_approved`: boolean
- `publication_approved`: boolean
- `immutable_history_approved`: boolean
- `basis_url`: HTTPS URL identifying the documented permission basis

These are owner attestations, not a licence determination; never use an
unrelated third-party site's link as a substitute for source clearance.
For private retention, also approve `cache/every-noise-cache.json` and
`cache/every-noise-cache.json#nonempty` in the existing private state
retention policy. The hosted schedule must use the updated code on both
main and test-publication before any v3 bundle is written. Validate private
refresh and preview first, then production.

Disabling source retention omits the cache from the next private generation.
Disabling publication drops only source-exclusive genres, retains other
evidence, and disallows rollback to source-dependent assets. Historical
public Git objects remain accessible by their immutable URLs or commit
hashes, and older private backups can remain until separately retired.
An actual retroactive deletion of historical Git objects and external caches
is not guaranteed; only enable publication if the reviewed clearance permits
that historical retention. No source-specific permission is asserted here.

## Source review and activation blocker (2026-12-26)

The [source site](https://everynoise.com/) offers an accessible artist-genre
lookup, but the reviewed page does not provide a source-specific licence or
permission for automated extraction, private retention, or public republication.
Access and attribution alone do not establish those permissions. Spotify's
[account of the project](https://artists.spotify.com/pt/blog/how-spotify-discovers-the-genres-of-tomorrow?curator=MusicREDEF)
describes the genre system's origin at The Echo Nest and Spotify; a
[subsequent report](https://techcrunch.com/2024/02/12/every-noise-shut-down-spotify-layoffs/)
describes its use of internal Spotify data. These reports do not establish
who can grant the requested reuse rights. A third party's software licence or
reuse of the site does not by itself license these artist classifications.

Do not set `EE_EVERY_NOISE_POLICY` or add its cache to the retention policy
until the owner has a source-specific documented basis covering the following:

1. Automated, rate-limited retrieval of artist-level genre classifications.
2. Private storage, derived broad-genre mappings and retention in backups.
3. Commercial public display with the proposed attribution.
4. Persistence of past public Git generations and cached copies, and any
   required takedown or deletion conditions.

Obtain permission from the relevant rights holder(s), or an appropriately
documented legal review of the proposed factual use and applicable database
rights. Record the evidence at a stable HTTPS URL suitable for `basis_url`;
do not include private credentials or a third-party site's unrelated terms.
Only then set the policy attestations and append the two cache entries listed
above to the existing retention policy without deleting existing approvals.
Run the private refresh, preview and production workflows in that order.

The currently checked repository has no Every Noise policy variable and its
private retention policy approves neither Every Noise cache entry. The current
checksum-verified production asset has 485 releases, 229 with genres and zero
Every Noise contributions. No source data was collected or deployed in this
review.
