"""Corroborate indexed artist identities with independently recorded members."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

from engine.identity import normalize
from engine.metadata_refresh import USER_AGENT, _atomic_json


class ArticleText(HTMLParser):
    """Extract only the article body, excluding site navigation and scripts."""
    def __init__(self):
        super().__init__(); self.depth = 0; self.hidden = 0; self.parts = []
    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get("class", "").split()
        if not self.depth and "post-body" in classes:
            self.depth = 1
        elif self.depth and tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.depth += 1
        if self.depth and tag in {"script", "style"}: self.hidden += 1
    def handle_endtag(self, tag):
        if tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}: return
        if self.depth:
            if tag in {"script", "style"} and self.hidden: self.hidden -= 1
            self.depth -= 1
    def handle_startendtag(self, tag, attrs):
        pass
    def handle_data(self, data):
        if self.depth and not self.hidden: self.parts.append(data)


def corroborate(row, identity, provider, articles=()):
    """Return evidence only for a unique, exact and independently supported identity."""
    ids = identity.get("artist_ids") or []
    if len(ids) != 1 or row.get("ambiguity") != "distinctive" or not row.get("slug") or not row.get("has_direct_articles"):
        return None
    if row.get("musicbrainz_id") not in (None, ids[0]) or provider.get("id") != ids[0]:
        return None
    names = [row["name"], *row.get("aliases", []), *row.get("alternate_spellings", [])]
    if normalize(identity["artist"]) not in {normalize(x) for x in names} or normalize(provider.get("name", "")) not in {normalize(x) for x in names}:
        return None
    members = {normalize(r["artist"]["name"]): r["artist"]["name"] for r in provider.get("relations", [])
               if isinstance(r, dict) and r.get("type") == "member of band" and r.get("direction") == "backward"
               and isinstance(r.get("artist"), dict) and isinstance(r["artist"].get("name"), str)
               and len(r["artist"]["name"].split()) >= 2}
    common = sorted({normalize(x) for x in row.get("members", []) if isinstance(x, str)} & set(members))
    source = None
    if len(common) >= 2:
        source = "indexed_members"
    else:
        if not row.get("all_articles_direct"):
            return None
        for article in articles:
            if article.get("id") not in row.get("article_ids", []) or article.get("url") not in row.get("article_urls", []):
                continue
            text = normalize(article.get("text", ""))
            common = sorted(n for n in members if re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", text))
            if common:
                source = article["url"]
                break
    if not source:
        return None
    return {"musicbrainz_id": ids[0], "method": "member_corroboration", "source": source,
            "members": [members[n] for n in common], "provider": "https://musicbrainz.org/artist/" + ids[0]}


def refresh(releases, cache, *, max_artists=5, fetch=None, pause=sleep):
    if not 1 <= max_artists <= 25: raise ValueError("Invalid artist budget")
    result = deepcopy(cache)
    rows = result["artists"]
    attempts = result.setdefault("identity_attempts", {})
    now = datetime.now(timezone.utc)
    names = {}
    for row in rows:
        for name in {normalize(n) for n in [row["name"], *row.get("aliases", []), *row.get("alternate_spellings", [])]}:
            names.setdefault(name, []).append(row)
    candidates = {}
    for release in releases:
        ids = release.get("artist_ids") or []
        matches = names.get(normalize(release["artist"]), [])
        if len(ids) != 1 or len(matches) != 1: continue
        row = matches[0]
        if row.get("musicbrainz_id") or row.get("ambiguity") != "distinctive" or not row.get("slug") or not row.get("has_direct_articles"): continue
        try:
            if str(UUID(ids[0])) != ids[0]: continue
        except (ValueError, TypeError): continue
        old = attempts.get(ids[0], {})
        try:
            age = now - datetime.fromisoformat(old["checked_at"])
            retry = timedelta(minutes=10) if old["status"] == "error" else timedelta(days=30)
            if timedelta(0) <= age < retry: continue
        except (KeyError, ValueError, TypeError): pass
        candidates.setdefault(ids[0], (release, row))
    ordered = sorted(candidates.values(), key=lambda item: (min(item[0].get("candidate_dates") or ["9999"]), item[0]["id"]))[:max_artists]
    calls = 0; failures = []; resolved = []
    def network(url):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=20) as response:
            body = response.read(2_000_001)
            if len(body) > 2_000_000: raise ValueError("Response too large")
            return json.loads(body) if url.startswith("https://musicbrainz.org/") else body.decode("utf-8", errors="replace")
    def get(url):
        nonlocal calls
        if calls: pause(1.1)
        calls += 1
        return (fetch or network)(url)
    processed = 0
    for release, row in ordered:
        processed += 1
        try:
            mbid = release["artist_ids"][0]
            provider = get("https://musicbrainz.org/ws/2/artist/" + mbid + "?inc=artist-rels&fmt=json")
            proof = corroborate(row, release, provider)
            if not proof:
                for article_id, article_url in list(zip(row.get("article_ids", []), row.get("article_urls", [])))[:2]:
                    parsed_url = urlsplit(article_url)
                    if not re.fullmatch(r"[0-9]{1,30}", article_id) or parsed_url.scheme != "https" or parsed_url.hostname != "www.electriceyerock.com" or not re.fullmatch(r"/\d{4}/\d{2}/[^/]+\.html", parsed_url.path): continue
                    parsed = ArticleText(); parsed.feed(get(article_url))
                    proof = corroborate(row, release, provider, [{"id": article_id, "url": article_url, "text": " ".join(parsed.parts)}])
                    if proof: break
            if proof:
                row["musicbrainz_id"] = mbid
                row["identity_bridge"] = {**proof, "checked_at": datetime.now(timezone.utc).isoformat()}
                resolved.append(row["name"])
            attempts[mbid] = {"status": "verified" if proof else "insufficient_evidence", "checked_at": now.isoformat()}
        except Exception as exc:
            failures.append({"artist": row["name"], "error": type(exc).__name__})
            attempts[release["artist_ids"][0]] = {"status": "error", "checked_at": now.isoformat()}
            if getattr(exc, "code", None) in {429, 503}:
                break
    return result, {"candidates": len(candidates), "processed": processed, "requests": calls, "resolved": resolved, "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True); parser.add_argument("--cache", required=True)
    parser.add_argument("--max-artists", type=int, default=5)
    args = parser.parse_args()
    export = json.loads(Path(args.export).read_text()); cache = json.loads(Path(args.cache).read_text())
    result, report = refresh(export["releases"], cache, max_artists=args.max_artists)
    _atomic_json(args.cache, result)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__": main()
