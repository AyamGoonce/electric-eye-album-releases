# Electric Eye — Upcoming Album Releases

Independent editorial release calendar for https://www.electriceyerock.com/p/album-reviews.html.

## Hard constraints
- Zero incremental spend: standard public GitHub runners only; no paid APIs, cloud billing or AI inference.
- Never write to the concert calendar, newsletter repositories, existing Apps Scripts or Google Cloud projects. Optional integrations read public snapshots only, with local caches.
- No scheduled jobs or live publication until shadow runs, access audit and editorial calibration pass.
- No credentials, private editorial notes, copyrighted source dumps or unlicensed artwork in the public repository.
- Respect source terms, robots instructions, rate limits and data reuse permissions. Do not circumvent access controls. AllMusic is manual-only absent authorization.

## Pipeline
Discover -> normalize -> reconcile persistent observations -> resolve identity -> verify dates -> classify genre -> assess editorial relevance -> validate -> checkpoint -> export JSON/JSONL.
Preserve existing verified future records on source failure; expire by date independently; require affirmative evidence for cancellation or changed dates. Stable release IDs must survive postponements. Unknown identities and conflicting evidence go to a persistent research queue.

The backend export is inventory-first and includes every record. Assessment
bands are configurable metadata, not final publication choices. Blogger design,
final editorial calibration and production activation are separate work and are
not performed by this repository's backend build.

Run `python -m engine.backend --shadow shadow-all.json --checkpoint-root
backend-checkpoints` to reconcile a healthy full-registry shadow into an
immutable checkpoint. The documented schema-version-3 integration contract and
explicit recovery procedure are in `docs/backend.md`.
 
## Editorial scope
Rock, punk, metal and pop coverage must not be reduced to expand jazz, blues, folk, country, soul, funk and roots. No global selection quota. Multi-genre classification; genre-specific evidence; no mandatory popularity threshold. Build the inventory independently from documented source evidence. Existing Electric Eye coverage is optional positive evidence, never a prerequisite.
Separate discovery inventory from public selection. Prefer albums; selectively include EPs, live albums, archival releases and substantial reissues. Exclude singles and cosmetic variants by default. Keep verified TBA records separate. Use official digital/international date with territory exceptions recorded.

## Build gates
1. Source registry: candidate list, endpoint, access policy, adapter, test fixtures, unique yield and health.
2. Independent baseline inventory and cross-genre discovery benchmark; no spreadsheet import required.
3. Reusable adapters, persistent identity and evidence schemas.
4. Editorial calibration against cross-genre positive and negative samples.
5. Retention, overrides, deduplication, verification and regression tests.
6. Manual shadow runs; no public publication.
7. Independent static feed and collapsible Blogger UI, preserving review archive.
8. Daily scheduling after checking existing schedules and resource constraints.

Current state: all sources remain disabled for production and no publication or
scheduled workflow is active. Manual shadow workflows exercise explicitly
qualified sources only. See `docs/project-status.md` for current integration
counts, validation evidence, blockers and next tasks.
