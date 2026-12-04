"""Offline candidate assessment; no publication side effects."""
from engine.verification import verify_date
from engine.genres import classify
from engine.editorial import assess

def evaluate(candidate, *, dates=(), styles=(), editorial=(), policy=None):
    record=dict(candidate)
    verification=verify_date(dates)
    genre=classify(styles)
    record.update({"verification":verification["status"],"verified_date":verification["date"],"genres":genre["genres"],"genre_hints":genre["hints"],"unknown_styles":genre["unknown_styles"]})
    decision=assess(record,editorial,policy=policy)
    record["assessment"]=decision["status"]
    record["editorial_assessment"]=decision
    return record

def research_reasons(record):
    reasons=[]
    if record.get("verification")!="verified":
        reasons.append("date_"+record.get("verification","missing"))
    if not record.get("genres"):
        reasons.append("genre_unresolved")
    if record.get("assessment") in {"research", "review", "low"}:
        reasons.append("editorial_"+record["assessment"])
    return reasons
