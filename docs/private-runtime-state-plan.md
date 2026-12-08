# Private runtime-state transport and deployment

## Current launch-sprint state (2026-12-08)

The dedicated private repository and `EE_PRIVATE_STATE_TOKEN` now exist and
hosted run 47950706570 verified a core-only promotion and fresh-runner recovery.
Run 47951093946 demonstrated retention during partial provider failure, and
47951349267 verified rollback and restoration of the original pointer. This
does not validate the historical mixed-source archive or its retention rights.
The private-only daily refresh is configured for 04:17 UTC; an actual scheduled
execution and the public preview transition remain unverified.

The configured policy applies only to newly built MusicBrainz core release
events and owner-authored Electric Eye editorial observations. Its approved
auxiliary caches are empty in the current core workflow; adding provider data
to any cache requires a separate rights review and an explicit
`cache/<name>#nonempty` approval before retention. Research-specific approvals
remain independently required. It does not
authorize wholesale upload of the old encrypted mixed-source archive:

```json
{"schema_version":1,"approved_sources":["MusicBrainz core release events","Electric Eye Editorial"],"approved_caches":["cache/apple-cache.json","cache/electric-eye-cache.json","cache/genre-cache.json","cache/genre-queue.json","cache/release-metadata-cache.json","cache/wikidata-genre-cache.json"],"derived_state_reviewed":true,"source_run_metadata_reviewed":true}
```

Older sections below record the prior state and original setup plan; where they
say that the repository or secret is absent, this current section supersedes
them. Public launch, useful inventory, owner authorization and historical
exposure remediation are still outstanding.

The album repository is public. Do not copy its complete runtime bundle into a
public branch: the bundle contains retained source evidence whose redistribution
is not cleared. A private repository protects access but does not itself grant
rights to store source data with GitHub; audit each source's retention terms
before uploading it. Keep excluded research data separate if permission is not
established.

## Implemented transport

`engine.github_state` and `engine.remote_state` implement private GitHub
release-asset transport, read-back and inner bundle verification, a guarded
contents-API pointer with a unique revision, three referenced generations,
rollback and fresh-directory recovery. Successful promotions attempt to delete
the displaced draft release. Partial uploads, ambiguous API failures and
failed deletion can leave unreferenced drafts: automatic orphan cleanup is
deliberately absent because an upload may still belong to a concurrent writer.
Inspect and clean orphan drafts only after confirming no writers are active.
`python -m engine.github_state orphan-report --repository owner/name` produces
a bounded read-only list of old candidate drafts, skipping pointer-referenced
releases and failing if the pointer changes during the scan. The report never
deletes anything and is not by itself proof that no concurrent writer exists.
No live private repository has been configured or tested; a passing simulation
does not establish GitHub permission, retention rights, network behavior or
hosted independent recovery. GitHub does not atomically couple repository
visibility to asset upload: keep the dedicated repository private and restrict
who can change its settings throughout every run.

**Existing artifact exposure:** the album repository is public and prior shadow
workflows uploaded plaintext runtime/discovery artifacts to it. GitHub states
that [signed-in users with repository read access can download workflow
artifacts](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts).
Those historical artifacts may contain material not cleared for public
redistribution. The shadow workflows now fail closed before any future raw
artifact upload unless the repository is currently verified private. This
means their raw artifacts cannot be produced in the public album repository.
The owner authorized deletion, and all identified raw Actions artifacts were
deleted on 2026-12-07. The former remote seed is no longer available. A locally
encrypted, integrity-tested temporary copy exists but its contents are not
cleared for private GitHub retention. See the incident report; do not create
another public plaintext copy.

Before granting retention permission, run `python -m engine.retention_audit
--bundle-root <runtime-state> --generation <generation>`. It verifies the
bundle and reports aggregate source coverage, sole-source records and cache
collection sizes without printing release records. All permissions are
explicitly marked unestablished; adapter qualification is not storage
permission. The 2026-12-06 seed contained 511 records, including 59 sourced
only from HeavyMusicGuide and 430 only from ListenBrainz, plus 64 artist and
66 release-group entries in the MusicBrainz supplementary genre cache. The
other source observations, all 138 source-run records, research queue and
the Apple, Electric Eye, Wikidata and release-metadata caches also require
separate review. No source-specific sanitization has been implemented: removing
sole-source records would make a replacement recovery checkpoint incomplete,
and merely clearing an observation does not remove its derived metadata.

Rights evidence is field-specific: [MusicBrainz core data is CC0, while its
supplementary tags are CC BY-NC-SA](https://musicbrainz.org/doc/MusicBrainz_Database).
[ListenBrainz documents CC0 for user listen data and text](https://listenbrainz.org/terms-of-service/),
but its fresh-release response can include MusicBrainz release tags. In this
seed, 31 ListenBrainz observations contain genre hints; the entire provider
cannot therefore be approved as unrestricted simply from the core-data
license. Artwork, Apple promotional metadata and other source-derived content
also require their own rights review. This evidence is not legal advice or
an automated determination of permitted retention.

- Use a dedicated **private** GitHub repository owned by the project owner;
  check repository visibility through GitHub's authenticated API before every
  upload and download, and fail closed if it is public or cannot be verified.
- Store each verified runtime bundle as an immutable, checksum-named draft
  release asset. A small pointer in the private repository's default branch
  records its digest and previous generations. Contents-API blob-SHA
  compare-and-swap and a fresh pointer revision reject stale writers, including
  a pointer that changes away and back.
- Upload and independently download/verify the candidate bundle before
  advancing the pointer. Serialize workflows using a single concurrency group.
  Retain the current and at least two previous verified generations. Prune
  older release assets only after successful promotion and verification;
  never prune rollback candidates after a failed or interrupted update.
- Restore in a fresh runner using only the private repository and verify both
  the remote asset hash and `engine.runtime_bundle.verify` before installing
  it. Test corrupted assets, missing assets, stale writers and rollback.
  A Git branch containing successive full bundles is unsuitable for bounded
  retention because deleting files does not remove blobs from Git history.

## Minimal owner setup

1. Create and initialize the proposed dedicated **private** GitHub repository
   `AyamGoonce/electric-eye-album-releases-state`. Do not change its visibility.
   No private upload or real recovery has been tested; repository creation
   alone does not grant retention rights.
2. Create a fine-grained token scoped only to that repository, with repository
   **Contents: read and write** and mandatory **Metadata: read**. Store it as
   `EE_PRIVATE_STATE_TOKEN` in the album repository's Actions secrets. Never
   paste it in chat, a file, command line, log or public repository. Restrict
   who can run workflows and change secrets/settings.
3. Confirm that every retained source permits private storage with GitHub, or
   remove non-permitted evidence before capture. The private repo alone does
   not grant those rights. After reviewing the audit, set the album repository
   Actions variable `EE_PRIVATE_STATE_RETENTION_POLICY` to a JSON object with
   `schema_version: 1`, `approved_sources` (exact names for every source with
   observations), `approved_caches` (every exact `cache/...` path in the
   audit), `derived_state_reviewed: true`, and
   `source_run_metadata_reviewed: true`. Do not approve unknown permissions.
   An unapproved new source or cache stops upload before any release is created.
   This is an attestation, not automatic license verification. The existing
   rehearsal expects a deleted public artifact and is not currently runnable.
   First implement a permission-cleared private bootstrap and sanitization;
   do not recreate a public seed. A fresh-runner recovery must then be proven
   before scheduling or production activation.

Secret configuration, source-retention permission and actual fresh-runner
recovery are still unverified. Production remains inactive. The rehearsal is
manual; it is not yet a scheduled durable-runtime maintenance pipeline.

The separate manual isolated-preview workflow is prepared to recover from the
private repository using the same scoped secret, per-run retention confirmation
and reviewed policy. It no longer downloads a public runtime artifact. This
path is untested against a real private repository, and automatic preview
triggers are paused until safe bootstrap and independent recovery are proven.
