# Genre provider evidence and access review

Findings as of 2026-12-07; access terms are not legal advice. No unsupported
provider was scraped or enabled.

| Source | Access and reuse | Measured result / decision |
| --- | --- | --- |
| Wikipedia | [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) allow commercial reuse under applicable attribution and share-alike terms; they also say contributors waive applicable sui generis database rights and give facts as an example of reuse without attribution. A factual genre is not the same thing as copied article text, but that example is not a blanket legal ruling on every classification or database extraction. [API policy](https://www.mediawiki.org/wiki/Wikimedia_APIs/Access_policy) requires identification and rate limits. | Original eight unresolved identities yielded two mapped genres. A further 20 yielded 11 mapped artist genres in two grouped requests; neither sample is representative. The 28 results, including negative outcomes, are in the protected local research cache. Revision-pinned, research-only evidence remains excluded from the public projection pending the applicable attribution/share-alike determination and presentation support. |
| Wikidata | Existing matched-entity cache provides the identity crosswalk; it is not counted as independent corroboration of Wikipedia's genre assertion. | No repeat genre query was needed for the eight-artist sample. |
| iTunes Search | [Search API](https://performance-partners.apple.com/search-api) is distinct from the authenticated Apple Music API and provides `primaryGenreName`. Its promotional-content terms list media such as previews and artwork; they do not expressly identify a genre string as promotional content, nor do they clearly grant independent persistent genre reuse. Do not equate these two questions. | Ten unresolved artists with independently verified Apple IDs, ten bounded FR artist lookup calls, seven mapped genres and three unmapped/unavailable; no forthcoming-album match required. Small nonrepresentative live benchmark; data was processed in memory and not retained. The implemented cache-first research provider is disabled by default and requires an explicit retention attestation; evidence is provisional, never automatically public. |
| Apple Music API | [Apple requires a developer token and Developer Program membership](https://developer.apple.com/documentation/AppleMusicAPI/generating-developer-tokens). | Not activated or purchased; separate from keyless iTunes Search. |
| Discogs | [API terms](https://support.discogs.com/hc/en-us/articles/360009334593-API-Terms-of-Use) list selected CC0 fields, not explicit genre/style fields, and impose display attribution, freshness and use restrictions. | No genre reuse assumed and no API queries made; the current hidden-provenance public contract conflicts with required nearby attribution. |
| Bandcamp | [API registration](https://bandcamp.com/developer) requires contact and approval. Artist tags do not establish permission for automated harvesting. | Deferred; no unapproved scraping. |
| Last.fm | [API terms](https://www.last.fm/api/tos) direct commercial users to request permission. | Deferred; no commercial API access assumed. |
| Electric Eye | Owner-authored reviewed overrides are distinct from third-party tags. | Existing identifier-confirmed snapshot sample contained ten matches but no independently reviewed override genres; previous MusicBrainz-tag-derived items were excluded. |
| Discovery registry | Static review of all 138 configurations: 59 RSS adapters, one each for ECM, Numero Group, ListenBrainz and HeavyMusicGuide, and 75 without adapters. See `source-audit.md` and the [retention matrix](retention-permission-matrix.md). | ECM's adapter preserves explicit catalogue `jazz` categories as album evidence; HeavyMusicGuide's calendar preserves explicit categories; ListenBrainz retains tag hints; Numero and RSS currently have no source-native genre extractor. The snapshot contained 59 HeavyMusicGuide structured-genre observations and 31 ListenBrainz tag hints, neither cleared for public reuse. Source-level registry genres remain provisional hints, not precise classifications. Artist-page and full source-specific rights audits remain incomplete. |

Official artist/label structured genre descriptions, album-specific evidence,
broader identity resolution, source corroboration and public attribution remain
open. This benchmark does not establish accuracy beyond its small sample.

## Owner permission and setup

For iTunes, request clarification from Apple Services Performance Partners:
"May our free, advertising-supported album release calendar retain and
redistribute artist and album `primaryGenreName` values returned by the Search
and Lookup APIs, including for artists without a matching forthcoming album?
Please specify retention, attribution, display and caching conditions."
Only after a favorable determination, enable `EE_ITUNES_RESEARCH_BUDGET`
(1–20) and `EE_ITUNES_RESEARCH_RETENTION_APPROVED=true` in the private
runtime context and separately approve `cache/apple-cache.json#genre-research`
in the retention policy. These settings permit private research retention, not
public display. The CLI equivalent requires `--apple-cache`, `--itunes-budget`
and `--allow-itunes-research-retention`.

For Bandcamp, [contact API support](https://bandcamp.com/developer) describing
the proposed catalogue and request explicit commercial metadata rights. Their
documented API is for labels and merchandise fulfillment partners interacting
with their accounts, not an advertised unrestricted public genre-search API;
registration alone does not establish access to a general database. Draft:
"We operate an advertising-supported forthcoming album calendar. Is there a
zero-cost authorized API for public artist/label genre tags and release data,
and may we cache and publicly display derived labels? Please specify access,
attribution and retention terms."

For Last.fm, contact partners@last.fm before commercial use: "May our
advertising-supported release calendar use artist tags for attributed genre
classification, cache derived classifications, and display them commercially?
Please advise rate limits and conditions." A key alone is not permission.
For Discogs, ask whether genres/styles are reusable in this precise workflow,
whether a public Apple-linked calendar is allowed, and whether an exception to
nearby attribution and six-hour freshness is available; otherwise do not
integrate. No owner credentials or permissions are stored in this repository.
