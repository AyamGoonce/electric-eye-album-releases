# Launch frontend contract: proposed, not activated

No production endpoint or production publisher currently exists. The following
is a proposed separate branch and path, not a claim that the URL resolves:

* Manifest: `https://raw.githubusercontent.com/AyamGoonce/electric-eye-album-releases/production/preview/public/current.json`
* Asset: resolve the manifest's `asset` filename relative to that manifest URL;
  accept only `releases-<64 lowercase hex characters>.json` and require both
  that embedded digest and `sha256` to equal the SHA-256 of the response bytes.

The existing isolated preview uses the same path on branch `test-publication`
and the current public projection has schema 1 and mode `public-test`. A
`public-production` mode is proposed but is **not implemented or checked
against the separately managed Blogger frontend**. The production branch must
not be created or advanced by this document. The legacy production workflow
template is inert and uses obsolete artifact recovery; it is not launch-ready.

Manifest example, with the digest abbreviated only for readability:

```json
{"schema_version":1,"asset":"releases-<sha256>.json","sha256":"<sha256>","count":1,"generated_at":"2026-12-08T01:00:00+01:00"}
```

The current public-test asset has `schema_version`, `mode`, `generated_at`,
`count`, `backend_count`, `attribution` (currently an empty string),
`presentation_aliases` and `releases`. A representative record is:

```json
{"id":"stable-id","artist":"Artist","title":"Album","date":"2027-01-29",
 "genres":[],"labels":[],"artist_url":null,"album_url":null,
 "artwork_url":null,"artwork_provenance":null,"artwork_usage":null,
 "source":"","source_url":"","date_verified":false,
 "genre_scope":null,"genre_status":null}
```

`id`, `artist`, `title`, ISO day-precision `date`, and arrays `genres` and
`labels` are required for the existing projector. A label is `{ "name":
"Label", "url": "https://label.example/" }`, with `url` optional. Links,
artwork and genre detail may be null or empty. Internal source evidence remains
in the private backend; the current public projection intentionally emits
empty `source` and `source_url`.

An expandable structured attribution contract is **not implemented**. Before
using any source that requires public attribution, agree on a schema with the
owner-managed renderer and validate it end to end; do not infer compatibility
from an illustrative JSON object. Wikidata CC0 structured facts and MusicBrainz
core CC0 facts do not require attribution under their respective published
licenses, although provenance remains in the backend.

Apple album and artist links, when independently verified, use the French
storefront with exactly one `at=1010lScn` and `l=en`; verified Electric Eye
artist links take precedence and never receive Apple parameters. Apple artwork
is optional and carries `artwork_provenance` and `artwork_usage`; display must
satisfy Apple's applicable promotional presentation requirements. Do not copy
artwork or infer rights from an image URL.

Daily scheduling is an intended operating cadence, not an active production
schedule. On failed collection, verification or promotion the pointer must
remain unchanged; the frontend should keep its last checksum-verified payload,
expire past releases by local calendar date and show a stale-data warning. A
failed or missing new asset must never replace a verified in-session inventory.
Rollback must verify the immutable prior asset and use a guarded pointer update.
