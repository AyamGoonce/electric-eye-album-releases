# Private runtime-state deployment plan (not yet implemented)

The album repository is public. Do not copy its complete runtime bundle into a
public branch: the bundle contains retained source evidence whose redistribution
is not cleared. A private repository protects access but does not itself grant
rights to store source data with GitHub; audit each source's retention terms
before uploading it. Keep excluded research data separate if permission is not
established.

## Proposed architecture

- Use a dedicated **private** GitHub repository owned by the project owner;
  check repository visibility through GitHub's authenticated API before every
  upload and download, and fail closed if it is public or cannot be verified.
- Store each verified runtime bundle as an immutable, checksum-named release
  asset. A small versioned pointer in a dedicated state branch records its
  digest and previous generations. Commit and push pointer updates as normal
  fast-forward commits; reject a stale writer rather than force-pushing.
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

## Minimal owner setup when implementation is ready

1. Create a private, dedicated state repository and provide its `owner/name`.
2. Provide a fine-grained credential scoped only to that repository, with the
   minimum contents/release permissions needed to read and publish state, as a
   GitHub Actions secret in the album repository. Never paste the credential in
   a chat, file, command line, log or public repository.
3. Confirm that retained source evidence may be stored privately with GitHub,
   or identify sources to exclude from remote snapshots.

The transport, retention automation, secret configuration and independent
fresh-runner recovery have **not** been implemented or demonstrated. This
document is a design and setup handoff, not a production-readiness claim.
