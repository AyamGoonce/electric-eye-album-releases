# Genre provider evidence and access review

Findings as of 2026-12-07; access terms are not legal advice. No unsupported
provider was scraped or enabled.

| Source | Access and reuse | Measured result / decision |
| --- | --- | --- |
| Wikipedia | [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) allow commercial reuse under applicable attribution and share-alike terms; [API policy](https://www.mediawiki.org/wiki/Wikimedia_APIs/Access_policy) requires identification and rate limits. | Eight unresolved identities, three English articles, two mapped artist genres, two grouped requests. Implemented as revision-pinned, research-only evidence; public attribution not yet available. |
| Wikidata | Existing matched-entity cache provides the identity crosswalk; it is not counted as independent corroboration of Wikipedia's genre assertion. | No repeat genre query was needed for the eight-artist sample. |
| iTunes Search | [Search API](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/UnderstandingSearchResults.html) provides `primaryGenreName`; terms examined do not establish unrestricted independent persistent genre reuse. | Existing 112 cached album attempts contain no genre fields. Deferred pending field-specific permission and a verified-artist benchmark. |
| Apple Music API | [Apple requires a developer token and Developer Program membership](https://developer.apple.com/documentation/AppleMusicAPI/generating-developer-tokens). | Not activated or purchased; separate from keyless iTunes Search. |
| Discogs | [API terms](https://support.discogs.com/hc/en-us/articles/360009334593-API-Terms-of-Use) list selected CC0 fields, not explicit genre/style fields, and impose display attribution, freshness and use restrictions. | No genre reuse assumed and no API queries made; the current hidden-provenance public contract conflicts with required nearby attribution. |
| Bandcamp | [API registration](https://bandcamp.com/developer) requires contact and approval. Artist tags do not establish permission for automated harvesting. | Deferred; no unapproved scraping. |
| Last.fm | [API terms](https://www.last.fm/api/tos) direct commercial users to request permission. | Deferred; no commercial API access assumed. |
| Electric Eye | Owner-authored reviewed overrides are distinct from third-party tags. | Existing identifier-confirmed snapshot sample contained ten matches but no independently reviewed override genres; previous MusicBrainz-tag-derived items were excluded. |
| Discovery registry | Static review of all 138 configurations: 59 RSS adapters, one each for ECM, Numero Group, ListenBrainz and HeavyMusicGuide, and 75 without adapters. See `source-audit.md` and the [retention matrix](retention-permission-matrix.md). | ECM's adapter preserves explicit catalogue `jazz` categories as album evidence; HeavyMusicGuide's calendar preserves explicit categories; ListenBrainz retains tag hints; Numero and RSS currently have no source-native genre extractor. The snapshot contained 59 HeavyMusicGuide structured-genre observations and 31 ListenBrainz tag hints, neither cleared for public reuse. Source-level registry genres remain provisional hints, not precise classifications. Artist-page and full source-specific rights audits remain incomplete. |

Official artist/label structured genre descriptions, album-specific evidence,
broader identity resolution, source corroboration and public attribution remain
open. This benchmark does not establish accuracy beyond its small sample.
