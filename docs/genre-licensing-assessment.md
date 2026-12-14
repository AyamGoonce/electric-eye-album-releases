# Genre data: permissions and yield

MusicBrainz core data is CC0. Its supplementary annotations, genres, ratings
and tags are CC BY-NC-SA 3.0 in the official JSON dump and are not cleared
for this commercial publication. MetaBrainz may offer separate commercial
licensing; terms and pricing require a direct agreement, and no purchase or
permission is implied. See https://musicbrainz.org/doc/About/Data_License,
https://musicbrainz.org/doc/Development/JSON_Data_Dumps and
https://metabrainz.org/contact. MusicBrainz does not license music or artwork.

At the 474-release baseline, 305 releases lack a public genre: that is an
absolute ceiling on the number a newly licensed source could add, not an
estimate of its actual coverage or accuracy. The licensed value cannot be
quantified reliably without a permitted, identity-matched coverage evaluation;
no restricted dump or tags were retained or published for this assessment.
Current cached Wikidata maintenance contains 327 unresolved artist entries,
including 269 not found and 50 matched entities with no genre labels; these
are artist-cache counts across the queue, not counts of current releases.

The official artist JSON dump is approximately 2 GB compressed and contains
most relationships but also restricted fields. Existing cached MusicBrainz
artist URL-relation lookups contain 67 negative crosswalks, a selected and
nonrepresentative sample rather than a reliable yield estimate. Do not incur
that download merely on an assumption that relationships will produce high
Apple coverage. A permission-cleared field-level stream would need official
checksum verification and must discard annotations, tags, ratings and genres
before persistence. Existing identifier-bound Wikidata-to-Apple joins and the
Apple Search API can operate independently of that dump.
