"""Date evidence reconciliation; no implicit verification from discovery."""
from datetime import date

def verify_date(evidence):
    # Only independently identified origins count. Syndication is not independent.
    valid = []
    for item in evidence:
        if item.get("kind") != "official_release" or not item.get("source_url") or not item.get("origin_id"):
            continue
        if item.get("territory") not in {"worldwide","international"}:
            continue
        raw = item.get("date","")
        try:
            if len(raw) != 10 or date.fromisoformat(raw).isoformat() != raw:
                continue
        except (ValueError,TypeError):
            continue
        valid.append(item)
    primary = {e["date"] for e in valid if e.get("authority") == "primary"}
    if len(primary)>1:
        return {"status":"conflict","date":None}
    if primary:
        value = next(iter(primary))
        if any(e["date"] != value for e in valid):
            return {"status":"conflict","date":None}
        return {"status":"verified","date":value}
    dates = {e["date"] for e in valid}
    if len(dates)>1:
        return {"status":"conflict","date":None}
    if len({e["origin_id"] for e in valid if e.get("authority")=="editorial"})>=2 and len(dates)==1:
        return {"status":"verified","date":next(iter(dates))}
    return {"status":"unverified","date":None}
