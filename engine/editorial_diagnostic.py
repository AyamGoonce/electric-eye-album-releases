"""Read-only editorial and exact-collision audit; never filters or merges releases."""
import argparse
from collections import Counter, defaultdict
import json

from engine.checkpoint import load_current
from engine.identity import normalize


def summarize(export, today):
    groups = defaultdict(list)
    candidates = [r for r in export["releases"] if r["status"] == "candidate" and
                  any(day >= today for day in r["candidate_dates"])]
    for row in candidates:
        for day in row["candidate_dates"]:
            if day >= today:
                groups[(normalize(row["artist"]), normalize(row["title"]), day)].append(row)
    collisions = []
    for (_, _, day), rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        collisions.append({"artist": rows[0]["artist"], "title": rows[0]["title"], "date": day,
                           "records": [{"id": row["id"], "release_group_id": row["release_group_id"],
                                        "edition": row["edition"]} for row in rows]})
    return {"upcoming_records": len(candidates),
            "assessment_status": dict(sorted(Counter(r["assessment"]["status"] for r in candidates).items())),
            "release_types": dict(sorted(Counter(r["release_type"] for r in candidates).items())),
            "editions": dict(sorted(Counter(r["edition"] for r in candidates).items())),
            "exact_identity_date_collisions_for_review": collisions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--today", required=True)
    args = parser.parse_args()
    checkpoint = load_current(args.checkpoint_root)
    if checkpoint is None:
        raise ValueError("Missing checkpoint")
    from datetime import date
    if date.fromisoformat(args.today).isoformat() != args.today:
        raise ValueError("Invalid date")
    print(json.dumps(summarize(checkpoint["export"], args.today), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
