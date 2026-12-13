# Runtime field retention evidence (2026-12-07)

This matrix is evidence for review, not legal advice or a blanket authorization.
The sanitizer requires source/field-specific attestations; unknown or mixed
provenance must be excluded. Public redistribution and private retention are
separate decisions. A verified identity does not establish a genre's license.

| Data | Evidence | Current handling |
| --- | --- | --- |
| MusicBrainz core artist, release and release-group facts | [MusicBrainz core data is CC0](https://musicbrainz.org/doc/About/Data_License); the [JSON dump licence](https://musicbrainz.org/doc/Development/JSON_Data_Dumps) specifically excludes annotations, genres, ratings and tags from CC0. | The verified JSON dump path independently imports core identity, types and full first-release dates, discarding the excluded fields. The hosted [API has a separate commercial-use condition](https://musicbrainz.org/doc/MusicBrainz_API); the daily refresh no longer invokes it. This approval does not extend to historical mixed-source bundles. |
| MusicBrainz artist/release genre associations and tags | [Genre associations use supplementary user tags](https://musicbrainz.org/doc/MusicBrainz_Database/Download); [supplementary data is CC BY-NC-SA](https://musicbrainz.org/doc/About/Data_License). | Exclude for this commercially oriented project; do not treat identifiers or the CC0 genre vocabulary as permission for associations. |
| ListenBrainz fresh-release observations | Its [sitewide query](https://github.com/metabrainz/listenbrainz-server/blob/master/listenbrainz/db/fresh_releases.py) selects artist, release and group fields from MusicBrainz tables but takes the date from `release_group_meta` and tags from `release_tag`. MusicBrainz lists `release_group_meta` in its [derived dump](https://musicbrainz.org/doc/Replication). [ListenBrainz terms](https://listenbrainz.org/terms-of-service/) do not independently clear every response field. | Core-table identity fields are candidates for separate review, not blanket provider approval. Exclude tags and treat the derived date as uncleared until independently corroborated from permitted core release-date evidence. |
| HeavyMusicGuide structured evidence, headlines and source fields | No verified retention or redistribution grant identified in the project evidence. | Exclude unless a field-specific permission is established; its 59 sole-source snapshot records may therefore be lost. |
| Wikidata entity statements | [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) states that its structured data is CC0; [data access](https://www.wikidata.org/wiki/Wikidata:Data_access) describes rate limits and reuse. This does not clear unrelated page text or data impermissibly imported from a third party. | Retain and reuse Wikidata's structured statements with verified identities; do not import unrelated descriptions or prohibited MusicBrainz tag data. Do not equate different Wikidata and Wikipedia assertions with independent corroboration without source review. |
| Apple search results, artwork and genre | [iTunes Search API terms](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/index.html) provide conditional promotional-use rules; they do not establish unrestricted independent genre-dataset reuse. | Keep established link/artwork presentation constraints; do not introduce independent persistent Apple genre classification without applicable permission. Review cache fields separately. |
| Electric Eye owner-authored records and reviewed overrides | Owner controls original editorial work; cached third-party evidence may have other rights. | Retain only demonstrably owner-authored fields and independent overrides. Exclude MusicBrainz-tag-derived notes and classifications. |
| Research queue, source-run logs, derived evidence and prior checkpoints | May incorporate any of the above, including errors and excerpts. | Rebuild from permitted inputs; current sanitizer drops these and all historical checkpoints. Review any future preservation field by field. |

The December 8 core-only bundle was rebuilt from MusicBrainz core release events
and empty caches and was independently recovered from the private repository.
This does not certify the previous encrypted mixed-source seed, which remains
unapproved for upload, or any populated provider cache. See the current
project status for verified preview publication and remaining launch gates.
