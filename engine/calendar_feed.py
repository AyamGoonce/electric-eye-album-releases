"""Read explicit all-day release subscriptions without copying descriptions."""
from datetime import datetime
import re

def parse_calendar(text, source_url):
    if len(text)>5_000_000 or "BEGIN:VCALENDAR" not in text or "END:VCALENDAR" not in text:
        raise ValueError("Invalid calendar")
    lines=re.sub(r"\r?\n[ \t]","",text).splitlines()
    rows=[]
    event=None
    errors=0
    for line in lines:
        if line=="BEGIN:VEVENT":
            event={}
        elif line=="END:VEVENT" and event is not None:
            try:
                raw=event["DTSTART"]
                if not re.fullmatch(r"\d{8}",raw):
                    raise ValueError("Not all-day")
                day=datetime.strptime(raw,"%Y%m%d").date().isoformat()
                title=event["SUMMARY"].replace(r"\,",",").replace(r"\;",";")
                parts=re.split(r"\s+[–—-]\s+",title,maxsplit=1)
                if len(parts)!=2 or not all(p.strip() for p in parts):
                    raise ValueError("Unresolved artist/title")
                rows.append({"source":"HeavyMusicGuide","source_id":event["UID"],"artist":parts[0].strip(),"title":parts[1].strip(),"date":day,"source_url":source_url,"verification":"candidate","genre_hints":["metal"]})
            except (KeyError,ValueError):
                errors+=1
            event=None
        elif event is not None and ":" in line:
            key,value=line.split(":",1)
            event[key.split(";",1)[0]]=value
    return {"status":"partial" if errors else "complete","rows":rows,"errors":errors}
