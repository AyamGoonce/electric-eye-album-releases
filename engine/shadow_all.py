"""Run every qualified source sequentially, without editorial filtering or publication."""
import json
import time
from pathlib import Path
from urllib.request import Request,urlopen
from engine.adapters import build_adapters
from engine.source_batch import MAX_SOURCES, run_batch
from engine.registry import validate_registry

AGENT="ElectricEyeAlbumReleases/0.1 (https://github.com/AyamGoonce/electric-eye-album-releases)"

def fetch(url):
    with urlopen(Request(url,headers={"User-Agent":AGENT}),timeout=20) as response:
        payload=response.read(5_000_001)
    if len(payload)>5_000_000: raise ValueError("response too large")
    return payload.decode("utf-8")

def run(sources, *, read=fetch, pause=time.sleep, deadline=600):
    validate_registry(sources)
    started=time.monotonic()
    expired=lambda: time.monotonic()-started>=deadline
    # Compatibility for older registry fixtures that declared feeds before the
    # adapter field became mandatory.  Real registry entries are explicit.
    prepared=[dict(source,adapter="rss") if source.get("feeds") and not source.get("adapter") else source
              for source in sources]
    adapters=build_adapters(read=read,pause=pause,expired=expired)
    return run_batch(prepared, adapters,
                     max_sources=min(len(prepared), MAX_SOURCES),
                     should_defer=expired)["sources"]

if __name__=="__main__":
    sources=json.loads(Path("data/source_registry.json").read_text())["sources"]
    result=run(sources)
    Path("shadow-all.json").write_text(json.dumps(result,indent=2))
    print(json.dumps({name:{**{k:v for k,v in row.items() if k not in {"rows","research"}},
                                 "candidates":len(row.get("rows",[])),
                                 "research":len(row.get("research",[]))}
                      for name,row in result.items() if row["status"]!="not_qualified"}))
    print("Source status counts:",json.dumps({status:sum(r["status"]==status for r in result.values()) for status in sorted({r["status"] for r in result.values()})}))
