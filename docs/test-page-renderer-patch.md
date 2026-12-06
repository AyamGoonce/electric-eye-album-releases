# Isolated test-page renderer patch

This is a handoff for the owner; it has **not** been applied to Blogger. The
test page's `normalizeRow` drops `artwork_url`, `album_url`, `artist_url`, and
each label's `url`. Consequently its existing `cover(r)` always receives no
`r.cover`, and `render()` writes the artist and album as plain text. The
payload itself contains those fields. Preserve the existing checksum-verified
loader, filters, CSS, `cover`, `text`, `reviewURL`, and pagination.

In the existing upcoming-calendar script, replace `normalizeRow` with the
following two functions:

```js
function safePreviewURL(value, kind) {
  try {
    var u = new URL(value);
    if (u.protocol !== 'https:' || u.username || u.password || (u.port && u.port !== '443')) return '';
    if (kind === 'art' && !(u.hostname.endsWith('.mzstatic.com') || u.hostname === 'mzstatic.com')) return '';
    if (kind === 'album' && !(u.hostname === 'music.apple.com' && /^\/fr\/album\//.test(u.pathname))) return '';
    if (kind === 'artist' && !(u.hostname === 'archive.electriceyerock.com' && /^\/artist\//.test(u.pathname)) &&
        !(u.hostname === 'music.apple.com' && /^\/fr\/artist\//.test(u.pathname))) return '';
    return u.href;
  } catch (e) { return ''; }
}
function normalizeRow(r) {
  if (!r || typeof r.id !== 'string' || typeof r.artist !== 'string' || !r.artist.trim() ||
      typeof r.title !== 'string' || !r.title.trim() || !validDate(r.date) ||
      !Array.isArray(r.genres) || !Array.isArray(r.labels)) throw new Error('Invalid release record');
  var genres = r.genres.map(function (g) {
    if (typeof g !== 'string') throw new Error('Invalid genre');
    return decodeDisplay(g);
  });
  var labels = r.labels.map(function (l) {
    if (!l || typeof l.name !== 'string' || !l.name.trim()) throw new Error('Invalid label');
    return {name: decodeDisplay(l.name), url: safePreviewURL(l.url, 'label')};
  });
  return {id: r.id, artist: decodeDisplay(r.artist), title: decodeDisplay(r.title),
    date: r.date, genres: genres, labels: labels,
    cover: safePreviewURL(r.artwork_url, 'art'),
    album_url: safePreviewURL(r.album_url, 'album'),
    artist_url: safePreviewURL(r.artist_url, 'artist')};
}
```

Inside `render()`, replace the existing `rows.slice(0,limit).forEach(...)`
block through its closing `});` with:

```js
rows.slice(0,limit).forEach(function(r){
 if(byDate && r.date!==last){frag.appendChild(text('h3',formatDate(r.date,false),'ee-upcoming-day'));last=r.date;}
 var row=text('div','','ee-upcoming-row'), image=cover(r);
 if(r.album_url){var coverLink=text('a','','ee-upcoming-cover-link');coverLink.href=r.album_url;coverLink.target='_blank';coverLink.rel='noopener noreferrer';coverLink.setAttribute('aria-label','Open '+r.title+' on Apple Music');coverLink.appendChild(image);row.appendChild(coverLink);}else row.appendChild(image);
 var artist=text(r.artist_url?'a':'span',r.artist,'ee-upcoming-artist');
 if(r.artist_url){artist.href=r.artist_url;artist.target='_blank';artist.rel='noopener noreferrer';}row.appendChild(artist);
 var titleBox=text('div','','ee-upcoming-title'), review=reviewURL(r,reviewIndex), destination=r.album_url||review;
 if(destination){var titleLink=text('a',r.title,'ee-upcoming-review-title');titleLink.href=destination;if(r.album_url){titleLink.target='_blank';titleLink.rel='noopener noreferrer';}titleBox.appendChild(titleLink);}else titleBox.textContent=r.title;
 if(review){var reviewLink=text('a','Read review','ee-upcoming-review-link');reviewLink.href=review;titleBox.appendChild(reviewLink);}row.appendChild(titleBox);
 var meta=text('div','','ee-upcoming-meta');if(!byDate)meta.appendChild(text('span',formatDate(r.date,false)));
 meta.appendChild(text('span',r.genres.length?r.genres.map(genreName).join(', '):'Uncategorized'));
 r.labels.forEach(function(s){if(s.url){var a=text('a',s.name);a.href=s.url;a.target='_blank';a.rel='noopener noreferrer';meta.appendChild(a);}else meta.appendChild(text('span',s.name));});
 row.appendChild(meta);frag.appendChild(row);
});
```

This patch deliberately does not display discovery-provider names or links.
It links the verified Apple album from both title and artwork, and uses the
backend-selected artist URL, which prefers verified Electric Eye pages. The
owner handles Apple-compliant presentation separately.

Add this small CSS rule alongside the existing cover rules to keep the linked
cover in the first column on narrow screens:

```css
#ee-album-app .ee-upcoming-cover-link { display:block; width:max-content; }
@media(max-width:560px) {
  #ee-album-app .ee-upcoming-cover-link { grid-row:span 3; }
}
```
