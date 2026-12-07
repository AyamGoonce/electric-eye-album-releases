# Public Actions artifact exposure — 2026-12-07

The public repository previously retained raw runtime and discovery artifacts.
They were potentially downloadable by signed-in readers. This is not evidence
that any third party did or did not access them.

The owner authorized immediate removal. The following artifact IDs were
deleted successfully, including the latest seed (15997599691):

* Runtime: 15997599691, 15988396841, 15987456467, 15986856237,
  15986834541, 15985057681, 15958653646, 15958143926.
* Unified: 15959260295, 15957891945, 15940776854, 15940741752,
  15940501379, 15939274584, 15938874000, 15928351570, 15902900958,
  15900604738, 15900535946, 15879715461, 15878550281, 15877759316,
  15875816057, 15874268499, 15873423559, 15871684119, 15871127662,
  15871080116, 15870424775, 15868835169, 15867620570, 15864024375.
* Other raw discovery: 15865010217, 15864510420, 15863236156,
  15862613982, 15861982063, 15860737399, 15859738864.
* Registry assessment containing shadow discovery: 15865996028.

The API subsequently reported zero Actions artifacts, zero Actions caches,
and no release assets. The two remote branches are main and test-publication.
This inventory does not establish that historical logs or git history contain
no sensitive material; further inspection is required.
The latest seed run's 698-line log was screened for JSON `artist`, `title`,
and `source_url` fields: the sole match was a numeric artist-scope diagnostic,
not a release row. This limited check does not clear other log formats or runs.

The tracked default `data/genre_cache.json` also contained MusicBrainz
supplementary genre data. Its current branch version was replaced with an
empty, schema-valid cache, with a regression test. The previous contents
remain in public Git history; ordinary forward commits cannot remove that
exposure. History rewriting and the downstream consequences require a separate
owner decision. Other tracked caches and historical logs need rights review.

On 2026-12-07 the owner authorized targeted rewriting. An isolated shared-clone
rehearsal rewrote both branches from `920be8e` to
`01f7cc73c256d9945e3d9ec1e79bb737f604841e`: all 269 commits and subjects
were retained, each corresponding historical tree differed only in
`data/genre_cache.json` or `data/electric_eye_cache.json`, the tip trees were
byte-identical, 11 reachable cache blobs had no flagged tag data, `git fsck`
passed, and the 292-test suite passed on the rewritten tip. At the audit the
remote had two branches, no tags and no pull-request refs. This is a local
rehearsal only: no remote refs were rewritten. A durable, rights-permitted
recovery copy of the pre-rewrite history has not been established, and other
historical material remains unreviewed. The local shared clone depends on the
original object store and is not an independent backup. Do not treat it as
recovery or force-push until these gaps are resolved.

History inventory: `data/genre_cache.json` has three reachable Git blobs: the
current empty blob and two earlier blobs with 51 artist/61 release-group and
39 artist/56 release-group entries respectively; each earlier blob has three
nonempty supplementary genre entries. Commits `d7762f6` and `c7ad43c` introduced
the historical versions, and both main and test-publication descend from them.
No tags were present locally. The public Apple, Wikidata, Electric Eye and
release-metadata caches also have historical versions, but appearance alone
does not establish an exposure: their field-level terms and provenance remain
to be reviewed. A filename-oriented object scan is not a complete content audit.

Subsequent review identified another concrete issue in the current Electric Eye
snapshot: some review notes and genre evidence derive from MusicBrainz tags.
The current snapshot removes 227 conservatively identified evidence items and
redacts 116 tag-bearing notes; matching and future snapshots now apply a guard.
Independent explicitly reviewed overrides remain eligible. Previous Git
versions of this snapshot remain accessible and require inclusion in any
owner-authorized history-cleanup review. The live preview was not rebuilt from
this change. Its projection permits genre output only from Wikidata and
owner-authored manual evidence; an offline comparison found no previously
classified records with verified indexed links affected by the removed
Electric Eye evidence. This does not independently audit every historical
preview or all other source provenance.

If the owner separately authorizes history cleanup: freeze writers and preserve
an independently verified private backup only where retention is permitted;
identify the exact offending blob versions and review affected refs; rehearse a
targeted rewrite in an isolated clone; verify surviving code, tests, preview
assets and pointers; coordinate replacement of both branch refs and existing
clones; then follow GitHub's sensitive-data-removal process for server-side
cached references and pull-request refs. Existing commit IDs and downstream
clones change, and normal garbage collection does not immediately purge remote
objects. Do not execute this procedure or force-push without explicit approval.

Before deletion, generation
`6ec83a02a02872ac70c246629436c7bb52d9a8d01f4148d0d7226e6fe6a64807`
was packed, encrypted locally with AES-256-CBC/PBKDF2, decrypted, and
successfully installed using the archive SHA-256 and inner bundle verification.
The encrypted copy and separately stored key were moved to separate owner-only
local Application Support directories outside Git and tested again. Local disk
loss remains possible and retention rights remain unresolved. The plaintext
local working copy remains temporarily for sanitization and rights review.

Future raw artifact uploads require a successful private-repository check,
including the registry-wide assessment. The isolated preview and private
rehearsal workflows previously depended on the now-deleted seed and cannot
rebuild from it until a permission-cleared replacement is configured. Existing
published preview assets were not deleted. No production publication was
activated.
