# Project status

Updated: 2026-12-04 (Europe/Paris)

This document is the persistent hand-off for source integration and production
readiness. Source-state counts come from `data/source_registry.json`; a live
HTTP response alone never advances a source through the qualification ladder.

## Source integration

The current integration batch retains all 138 registered providers and adds a
registry-driven adapter layer. Eleven publisher-advertised RSS feeds have been
qualified across general/rock, metal, punk, jazz, blues, folk, country and
archival coverage. Each was advertised in official homepage metadata, allowed
by the publisher's robots policy, parsed with bounded requests, and returned
10--40 valid announcement records with no parser errors. They are recorded as
`adapter_tested`, not production-ready or editorially verified.

Expected registry state after this batch:

- Total registered: 138
- Access-qualified: 19 (18 feed/API/calendar sources plus the MusicBrainz core dataset)
- Adapter assigned and tested against live transport: 18
- Additional importer implemented, awaiting resource-bounded live validation: 1
- Successfully shadow-validated: 6
- Adapter-tested: 12 (11 complete transport probes, 1 partially operational)
- Partially operational: 1 (`SmoothJazz`)
- Permitted but awaiting live validation: 1 (`MusicBrainz core data dumps`)
- Production-ready/enabled: 0
- Manual-only: 2 (`Bandcamp Daily`, `AllMusic`)
- Audit/qualification pending: 117
- Remaining before every registry entry is integrated or justified: 118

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

## Implementation state

- RSS/Atom, iCalendar, JSON-LD, MusicRow HTML and Wikidata discovery now use a
  registry-selected adapter layer and one normalized candidate contract.
- Source failures remain isolated, collection is source-budgeted and
  deadline-bounded, and malformed candidate rows fail only their source.
- iCalendar rows retain provider attribution and deduplicate repeated UIDs.
- Candidate IDs are date-independent so a postponement does not create a new
  source identity.
- The MusicBrainz CC0 core-dump importer is streaming and bounded-memory, but a
  safe download/storage/runtime envelope has not yet been validated.
- No source is enabled, no scheduled discovery is active, and no publication
  feed or Blogger component is deployed.

## Workflow evidence

Before this batch, GitHub Actions had 53 runs: 28 successful, 24 superseded
validation runs cancelled by concurrency, and one historical Wikidata timeout.
The latest validation run, `47387407472`, passed all 60 then-current tests. The
latest unified shadow, `47385239397`, reported six complete sources, one partial
source and 131 not qualified. The historical Wikidata failure was corrected by
a 30-day window with a 10-day sliced fallback.

The current batch must not be described as GitHub shadow-validated until its
post-push validation and unified-shadow artifacts have been inspected. Record
those run IDs and outcomes here after completion.

## Blockers and deferred work

- 117 providers still need official endpoint, terms/feed, date-semantics and
  access qualification. Reachability and robots permission are not sufficient.
- `SmoothJazz` has a useful new-music feed but its press feed produces identity
  errors; keep the source partial until that feed is repaired or deliberately
  removed with evidence.
- MusicAvis transports successfully but the generic headline adapter has not
  produced release candidates; it needs a dedicated semantics review.
- Announcement feeds often contain no explicit release date in their headline.
  Article-body collection must not be assumed; investigate publisher-provided
  structured metadata or catalogue endpoints under separate access review.
- Persistent reconciliation, a durable research queue, expected-yield health
  baselines, last-known-good publication state, and recovery validation are not
  yet connected end to end.
- Main-branch protection, action SHA pinning and longer artifact retention are
  production-hardening tasks, not evidence that a source is integrated.

## Next actions

1. Run and inspect the unified shadow for all 18 qualified adapters; advance
   only sources with accurate, useful release discovery.
2. Qualify the next publisher-advertised feed batch using official evidence,
   then reuse the RSS adapter without provider-specific orchestration.
3. Give calendar/catalogue sources dedicated adapters where generic headline
   triage yields zero candidates, starting with MusicAvis.
4. Validate the MusicBrainz core importer with a documented, bounded sample or
   table subset before permitting any full dump on GitHub runners.
5. Connect normalized candidates to persistent inventory and the research queue,
   then add source-health and unexpected-empty regression reporting.
