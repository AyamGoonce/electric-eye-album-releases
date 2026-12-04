"""Run every qualified source sequentially, without editorial filtering or publication."""
import json
import time
from datetime import date,timedelta
from pathlib import Path
from urllib.request import Request,urlopen
from engine.source_gate import can_collect
from engine.feeds import parse_feed
from engine.calendar_feed import parse_calendar
from engine.wikidata import discover
from engine.announcements import summarize_announcements

AGENT="ElectricEyeAlbumReleases/0.1 (https://github.com/AyamGoonce/electric-eye-album-releases)"

def fetch(url):
    with urlopen(Request(url,headers={"User-Agent":AGENT}),timeout=20) as response:
        payload=response.read(5_000_001)
    if len(payload)>5_000_000: raise ValueError("response too large")
    return payload.decode("utf-8")

def run(sources, *, read=fetch, pause=time.sleep, deadline=600):
    results={}
    started=time.monotonic()
    for source in sources:
        name=source["name"]
        if not can_collect(source):
            results[name]={"status":"not_qualified"}
            continue
        if time.monotonic()-started>=deadline:
            results[name]={"status":"deferred"}
            continue
        try:
            if source.get("feeds"):
                feeds=[]
                candidates=[]
                for feed in source["feeds"]:
                    if time.monotonic()-started>=deadline:
                        feeds.append({"group":feed["group"],"status":"deferred"})
                        continue
                    try:
                        parsed=parse_feed(read(feed["url"]),feed["url"])
                        summary=summarize_announcements(parsed["rows"])
                        candidates.extend(summary["candidates"])
                        feeds.append({"group":feed["group"],"status":parsed["status"],"announcements":len(parsed["rows"]),"errors":len(parsed["errors"]),"triage":summary["counts"]})
                    except Exception as exc:
                        feeds.append({"group":feed["group"],"status":"failed","error":str(exc)})
                    pause(2)
                status="complete" if all(f["status"]=="parsed" for f in feeds) else ("failed" if all(f["status"]=="failed" for f in feeds) else "partial")
                results[name]={"status":status,"feeds":feeds,"rows":candidates}
            elif source.get("adapter")=="ical":
                endpoint=source["audit"]["endpoint"]
                results[name]=parse_calendar(read(endpoint),endpoint)
                pause(2)
            elif name=="Wikidata":
                today=date.today()
                try:
                    results[name]=discover(today.isoformat(),(today+timedelta(days=30)).isoformat(),user_agent=AGENT)
                except (TimeoutError,OSError) as exc:
                    pause(3)
                    rows=[]
                    failures=[]
                    for offset in (0,10,20):
                        try:
                            part=discover((today+timedelta(days=offset)).isoformat(),(today+timedelta(days=offset+10)).isoformat(),user_agent=AGENT)
                            rows.extend(part.get("rows",[]))
                            if part.get("status")!="complete": failures.append(str(offset))
                        except Exception as error:
                            failures.append(str(offset)+": "+str(error))
                        pause(2)
                    results[name]={"status":("partial" if failures else "complete") if rows else ("failed" if failures else "complete"),"rows":rows,"fallback":"10-day slices","errors":failures}
            else:
                results[name]={"status":"adapter_missing"}
        except Exception as exc:
            results[name]={"status":"failed","error":type(exc).__name__+": "+str(exc)}
    return results

if __name__=="__main__":
    sources=json.loads(Path("data/source_registry.json").read_text())["sources"]
    result=run(sources)
    Path("shadow-all.json").write_text(json.dumps(result,indent=2))
    print(json.dumps({name:{**{k:v for k,v in row.items() if k!="rows"},"candidates":len(row.get("rows",[]))} for name,row in result.items() if row["status"]!="not_qualified"}))
    print("Source status counts:",json.dumps({status:sum(r["status"]==status for r in result.values()) for status in sorted({r["status"] for r in result.values()})}))
