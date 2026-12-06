# Source qualification

MusicAvis's own homepage identifies its metal calendar as a downstream view of
Wikipedia. On 2026-12-06 its advertised RSS feed returned twelve dated daily
items, all containing empty lists, for today and the prior eleven days; it did
not provide a forthcoming release list in that sample. Treat this as a
low-yield subscription rather than an independent confirmation source. Its
homepage: https://metal.musicavis.ca/. Public reuse of any nonempty derived
content and applicable attribution/share-alike requirements remain unreviewed.

CDCat's documented keyless API permits catalogue metadata reuse under CC BY-SA
4.0 with attribution, but excludes artwork and lyrics. One five-record album
response on 2026-12-06 reported 153 total records; the sample was dated before
the audit and all five were tagged `doujin`, with some bylines representing
publishers rather than performing artists. It remains manual-only pending
demonstrated upcoming in-scope yield, identity handling and a reviewed
share-alike/attribution plan. The sample does not prove that the entire
catalogue is out of scope.

Alligator Records was reviewed on 2026-12-06. Its official news page carries
an upcoming blues release and its robots file allows that path, but the review
did not locate a publisher-advertised subscription or automated collection and
redistribution permission. It is manual-only pending a documented permitted
feed, licensed catalogue or permission; this is not a claim that the site
expressly prohibits automated access. No adapter was enabled.

HeavyMusicGuide's advertised upcoming calendar explicitly supplies a genre in
each release event's `CATEGORIES` field. On 2026-12-05 a single bounded live
subscription returned 59 records and all 59 categories mapped to the genre
taxonomy. This qualifies the field as source-supplied release evidence for
shadow research; it does not extend the existing subscription permission to
public redistribution or other site pages.

All registry entries start disabled. Discovery, verification, and editorial evidence are distinct roles.

## Qualification gate
Record canonical endpoint, access terms and robots review (dated, with evidence URLs), permitted extraction method, attribution requirements, role, genres, pagination, rate limit, date semantics, expected record fields, and fixture-based adapter tests. A reachable page or robots allowance alone is not authorization. Unknown or prohibited access stays disabled. AllMusic remains manual-only without permission.

Prefer documented APIs and explicit feeds. Do not circumvent authentication, bot controls, or rate limits. Never store copied articles or full source HTML in the public repository. Use synthetic/minimal permissible fixtures.

## Adapter contract
Return candidate artist, title, release type, date and precision, territory, source URL, observed timestamp, source identifier, genre hints and evidence type. Do not invent missing fields. Distinguish radio adds, shipping dates, preorder dates and official release dates. Return explicit complete/partial/failed status. Pagination failure is partial, not empty success.

## Audit metrics
Track candidates, valid release records, verified records, duplicates, unique contributions, selected releases, errors, latency and stale inventory per source and genre. Measure discovery independently from editorial acceptance. Zero results from a normally productive source require investigation. No cross-genre quotas or truncation by popularity.

## Resource limits
One runner, sequential source requests, bounded timeouts and retry counts, cached metadata, explicit per-host request limits. No paid services. No scheduled execution until manual shadow validation. No writes to other Electric Eye systems.

## Source state
audit_pending -> permitted -> adapter_tested -> shadow_validated -> enabled
manual_only and blocked cannot be enabled. Document evidence and reviewer decision for each transition.

## Direct catalogue decisions — 2026-12-05

- ECM: adapter-tested against the official public shop. The bounded adapter
  retains catalogue metadata and follows at most 40 eligible current/future
  product links for exact dates, one request per second. Dates remain German
  territorial claims. A valid empty current/future result is not a failure.
- Matador and 4AD: blocked. Their official shops contain valuable structured
  release metadata in an interactive browser, but bounded non-browser access
  receives an AWS WAF challenge. No challenge bypass or browser scraping is
  implemented; revisit only with documented permission or an official feed/API.
- Numero Group: adapter-tested against one identified read-only request to its
  official homepage, as permitted by the store's published agent guidance. The
  dated preorder carousel yields exact US dates, artist, title, catalogue
  number, format, product URL and link-only artwork. Undated and 45-only items
  are excluded without product-detail requests.
- Light in the Attic: manual-only. Its store mixes label and third-party
  distributed inventory, while its FAQ describes mutable preorder fulfillment
  dates rather than authoritative international release dates.
- Cherry Red: manual-only. Its 2026 terms explicitly prohibit automated
  scraping, crawling and extraction without advance authorization.
- Wikidata: manual/cached research only. Access is permitted, but four strict
  full-registry runs produced partial timeout coverage even after bounded
  seven-day slicing and subdivision. Existing observations are retained; the
  public query service is not an operational checkpoint dependency.
