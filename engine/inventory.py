"""Non-destructive discovery inventory, distinct from verified public releases."""
from copy import deepcopy
from datetime import date
from uuid import NAMESPACE_URL, uuid5

def reconcile(previous, result, observed_on):
    date.fromisoformat(observed_on)
    if result["status"] not in {"complete","partial","failed"}:
        raise ValueError("Unknown discovery status")
    records = deepcopy(previous)
    for row in result["rows"]:
        key = str(uuid5(NAMESPACE_URL, row["source"] + ":" + row["source_id"]))
        old = records.get(key, {})
        record = deepcopy(old)
        record.update({"id":key,"candidate":deepcopy(row),"last_seen":observed_on,
                       "first_seen":old.get("first_seen", observed_on)})
        records[key] = record
    return records
