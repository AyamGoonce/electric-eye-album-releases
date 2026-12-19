# Cover Art Archive frontend contract

The public release object may contain a Cover Art Archive front image:

```json
{
  "artwork_url": "https://coverartarchive.org/release/<release-uuid>/<image-id>-500.jpg",
  "artwork_provenance": "Cover Art Archive",
  "artwork_usage": "cover_art_archive_editorial",
  "artwork_release_id": "<release-uuid>",
  "artwork_release_group_id": "<release-group-uuid>",
  "artwork_usage_basis": "owner_directed_editorial_display",
  "artwork_rights_status": "copyright_applies_permission_not_established",
  "artwork_alternatives": []
}
```

The archive's approval marks the image as a community-approved front cover;
it does not grant a licence to the artwork. The selected image represents the
release group and its specific source release is recorded above. A previously
verified Apple image, if present, remains in `artwork_alternatives` with its
own provenance and conditions. An Apple album link or Apple badge is not
required for the archive image. A missing or excluded image leaves the normal
no-image fallback or another eligible artwork source.

For the owner-managed Blogger renderer, allow an HTTPS artwork URL only when
`artwork_provenance === 'Cover Art Archive'`, `artwork_usage ===
'cover_art_archive_editorial'`, and its host and pathname match:

```js
u.hostname === 'coverartarchive.org' &&
/^\/release\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/[1-9][0-9]*-500\.jpg$/.test(u.pathname)
```

Reject credentials, non-HTTPS URLs and nonstandard ports as before. Permit
this validated image independently of `album_url`; keep the Apple-specific
badge check restricted to Apple artwork. Load images lazily and retain the
existing error fallback. The renderer must respect the site's separate
editorial rights decision; this field does not assert permission from the
copyright holder.

Exclusions are made in the private metadata cache using
`python -m engine.core_artwork_refresh --cache PATH --exclude-group UUID` or
`--exclude-image RELEASE-UUID/IMAGE-ID`; use `--restore-group` or
`--restore-image` to reverse an exclusion. Run these operations inside the
existing guarded private-state workflow and republish. An exclusion removes
conflicting generations from rollback approval. Immutable historical assets
and external archive copies can still exist; an exclusion is not erasure.
