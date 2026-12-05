"""Strict validation for the source registry and shadow completeness."""
from urllib.parse import urlsplit


STATUSES = frozenset({
    "audit_pending", "permitted", "adapter_tested", "shadow_validated",
    "enabled", "manual_only", "blocked",
})
AUTOMATED_STATUSES = frozenset({"adapter_tested", "shadow_validated", "enabled"})


def _url(value, label):
    parsed = urlsplit(value) if isinstance(value, str) else None
    if not parsed or parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Invalid " + label)


def validate_registry(sources):
    if not isinstance(sources, list) or not sources:
        raise ValueError("Source registry must be a non-empty list")
    names = set()
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("Invalid source registry entry")
        name = source.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("Missing or duplicate source name")
        names.add(name)
        _url(source.get("url"), "source URL for " + name)
        status = source.get("status")
        if status not in STATUSES:
            raise ValueError("Invalid registry status for " + name)
        if source.get("enabled") is not False and status != "enabled":
            raise ValueError("Non-production source is enabled: " + name)
        if status == "enabled" and source.get("enabled") is not True:
            raise ValueError("Enabled status/flag mismatch: " + name)
        if status in {"manual_only", "blocked"} and source.get("adapter"):
            raise ValueError("Restricted source has an adapter: " + name)
        if status in AUTOMATED_STATUSES:
            adapter = source.get("adapter")
            audit = source.get("audit") or {}
            if not isinstance(adapter, str) or not adapter:
                raise ValueError("Qualified source lacks adapter: " + name)
            if audit.get("permission_confirmed") is not True:
                raise ValueError("Qualified source lacks permission evidence: " + name)
            _url(audit.get("endpoint"), "qualified endpoint for " + name)
            references = audit.get("references")
            if not isinstance(references, list) or not references:
                raise ValueError("Qualified source lacks references: " + name)
            for reference in references:
                _url(reference, "audit reference for " + name)
            if adapter == "rss":
                feeds = source.get("feeds")
                if not isinstance(feeds, list) or not feeds:
                    raise ValueError("RSS source lacks feeds: " + name)
                for feed in feeds:
                    _url(feed.get("url") if isinstance(feed, dict) else None,
                         "feed URL for " + name)
        if source.get("calendar_categories") is not None and (source.get("adapter") != "ical" or source.get("calendar_categories") != "album_genre" or (source.get("audit") or {}).get("permission_confirmed") is not True):
            raise ValueError("Invalid calendar genre qualification for " + name)
        label = source.get("label_identity")
        if label is not None:
            if (source.get("kind") != "label" or not isinstance(label, dict)
                    or set(label) - {"name", "imprint", "official_label_url",
                                     "catalogue_url"}
                    or not isinstance(label.get("name"), str)
                    or not label["name"].strip()):
                raise ValueError("Invalid label identity for " + name)
            _url(label.get("official_label_url"), "official label URL for " + name)
            if label.get("catalogue_url"):
                _url(label["catalogue_url"], "label catalogue URL for " + name)
        date_evidence = source.get("date_evidence")
        if date_evidence is not None:
            if (not isinstance(date_evidence, dict) or
                    set(date_evidence) - {"kind", "authority", "territory",
                                          "origin_id"} or
                    date_evidence.get("kind") != "official_release" or
                    date_evidence.get("authority") not in {"primary", "editorial"}):
                raise ValueError("Invalid date evidence configuration for " + name)
            for field in ("territory", "origin_id"):
                if field in date_evidence and (not isinstance(date_evidence[field], str)
                                               or not date_evidence[field].strip()):
                    raise ValueError("Invalid date evidence configuration for " + name)
    return sources


def validate_shadow_coverage(sources, results):
    validate_registry(sources)
    if not isinstance(results, dict):
        raise ValueError("Shadow result must be an object")
    expected = {source["name"] for source in sources}
    actual = set(results)
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if missing or unexpected:
        raise ValueError("Shadow/registry source mismatch: missing=" +
                         repr(missing) + ", unexpected=" + repr(unexpected))
    qualification_mismatch = []
    for source in sources:
        result = results[source["name"]]
        status = result.get("status") if isinstance(result, dict) else None
        automated = source["status"] in AUTOMATED_STATUSES
        if automated == (status == "not_qualified"):
            qualification_mismatch.append(source["name"])
    if qualification_mismatch:
        raise ValueError("Shadow/registry qualification mismatch: " +
                         repr(sorted(qualification_mismatch)))
    return results
