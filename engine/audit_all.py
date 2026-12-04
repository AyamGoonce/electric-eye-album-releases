"""Registry-wide technical preflight. Never infer permission from HTTP success or robots."""
import json
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError

AGENT="ElectricEyeAlbumReleases"
UA=AGENT+"/0.1 (https://github.com/AyamGoonce/electric-eye-album-releases)"

def read_robots(url):
    with urlopen(Request(url,headers={"User-Agent":UA}),timeout=8) as response:
        payload=response.read(262145)
        if len(payload)>262144: raise ValueError("robots size limit")
        return payload.decode("utf-8","replace")

def audit(sources, *, fetch=read_robots, pause=time.sleep):
    results=[]
    hosts={}
    for source in sources:
        name=source["name"]
        url=source.get("url") or ""
        row={"name":name,"genre":source.get("genre"),"url":url,"registry_status":source.get("status"),"permission_confirmed":False}
        if source.get("status") in {"manual_only","blocked"}:
            row["result"]="restricted"
        elif source.get("audit",{}).get("permission_confirmed") is True:
            row["result"]="existing_access_review"
        elif urlsplit(url).scheme!="https" or not urlsplit(url).hostname:
            row["result"]="endpoint_missing"
        else:
            origin="https://"+urlsplit(url).netloc
            if origin not in hosts:
                try:
                    robots=RobotFileParser()
                    robots.parse(fetch(origin+"/robots.txt").splitlines())
                    hosts[origin]=("available",robots)
                except HTTPError as exc:
                    hosts[origin]=("http_"+str(exc.code),None)
                except Exception as exc:
                    hosts[origin]=(type(exc).__name__,None)
                pause(1)
            status,robots=hosts[origin]
            row["robots_status"]=status
            row["robots_url"]=origin+"/robots.txt"
            row["robots_allows_candidate"]=robots.can_fetch(AGENT,url) if robots else None
            row["result"]="access_review_required" if row["robots_allows_candidate"] is not False else "robots_disallowed"
            row["next_action"]="Review official terms, canonical release endpoint and explicitly offered feeds or APIs. Do not fetch album pages until qualified."
        results.append(row)
    return results

if __name__=="__main__":
    sources=json.loads(Path("data/source_registry.json").read_text())["sources"]
    rows=audit(sources)
    Path("source-preflight.json").write_text(json.dumps(rows,indent=2))
    print(json.dumps({status:sum(r["result"]==status for r in rows) for status in sorted({r["result"] for r in rows})}))
    print("Registry entries assessed:",len(rows))
