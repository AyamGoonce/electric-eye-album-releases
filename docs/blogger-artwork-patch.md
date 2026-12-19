# Owner-managed calendar renderer patch

This patch may be applied now for independently licensed artwork. The backend
does not yet supply independently verified Apple `availability` values, so
unknown remains unknown and Apple artwork remains hidden until an eligible
badge can be selected. Apple artwork retains its promotional badge condition.
Before enabling Apple artwork, verify the specific badge and linking conditions
that apply to the Search API artwork: its published terms specify proximity to
an approved Download on iTunes or Download on App Store badge. Do not assume a
Pre-add or Listen badge alone satisfies those terms. The following changes are
for the existing shared `EEAppleBadges` helper and require no changes to it.

1. In `normalizeRow`, immediately before its `return`, add:

```js
var independentArt = (r.artwork_usage === 'licensed' || r.artwork_usage === 'public_domain') &&
                     typeof r.artwork_provenance === 'string' && !!r.artwork_provenance.trim();
var appleArt = r.artwork_usage === 'apple_promotional_badge_required' && !!album;
var cover = independentArt ? safePreviewURL(r.artwork_url, 'independent-art') :
            appleArt ? safePreviewURL(r.artwork_url, 'art') : '';
```

Replace its existing `cover:` and `availability:` properties with:

```js
cover: cover,
artwork_usage: independentArt ? r.artwork_usage : appleArt ? r.artwork_usage : '',
availability: r.availability === 'pre-add' || r.availability === 'listen' ? r.availability : '',
```

`safePreviewURL` already requires HTTPS and rejects credentials and unusual
ports before checking kinds. The `independent-art` kind intentionally does
not use the Apple-only hostname check; the backend must supply verified rights
and trusted URLs. Keep the existing Apple `art` hostname restriction.

2. In `render`, replace `image=cover({})` with:

```js
image=cover(r.artwork_usage === 'licensed' || r.artwork_usage === 'public_domain' ? r : {})
```

Replace the `var api=...` line with:

```js
var api=window.EEAppleBadges,
    known=r.availability==='pre-add'||r.availability==='listen',
    key=api&&known&&api.select({url:r.album_url,category:'LISTEN',mediaType:'album',date:r.date,availability:r.availability});
```

Inside the badge `load` listener, change the artwork condition to:

```js
if(r.artwork_usage==='apple_promotional_badge_required' && r.cover && !missingCovers.has(r.cover))
```

The existing listener body remains unchanged. This shows independent artwork
without an Apple badge and shows Apple artwork only after an eligible badge has
loaded. It never treats a future release date as proof of pre-add availability.
Unknown availability yields no badge; the existing text album link remains.
