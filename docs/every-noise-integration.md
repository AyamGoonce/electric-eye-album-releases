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
