"""Bounded sequential shadow runner for explicitly qualified adapters."""
from engine.source_gate import can_collect
from engine.adapters import validate_candidate, validate_research_item

MAX_SOURCES = 200

def run_batch(sources, adapters, *, max_sources=12, should_defer=lambda: False):
    if not isinstance(max_sources,int) or not 1<=max_sources<=MAX_SOURCES:
        raise ValueError("Invalid source budget")
    results={}
    attempted=0
    for source in sources:
        name=source["name"]
        if name in results:
            raise ValueError("Duplicate source: "+name)
        if not can_collect(source):
            results[name]={"status":"not_qualified","rows":[]}
            continue
        adapter=adapters.get(source.get("adapter"))
        if adapter is None:
            results[name]={"status":"adapter_missing","rows":[]}
            continue
        if attempted>=max_sources or should_defer():
            results[name]={"status":"deferred","rows":[]}
            continue
        attempted+=1
        try:
            result=adapter(source)
            if result.get("status") not in {"complete","partial","failed"} or not isinstance(result.get("rows"),list):
                raise ValueError("Invalid adapter response")
            if result["status"]=="failed" and result["rows"]:
                raise ValueError("Failed adapter returned candidates")
            research=result.get("research",[])
            if not isinstance(research,list):
                raise ValueError("Invalid adapter research output")
            if result["status"]=="failed" and research:
                raise ValueError("Failed adapter returned research items")
            for row in result["rows"]:
                validate_candidate(row)
            for item in research:
                validate_research_item(item)
            results[name]=result
        except Exception as exc:
            results[name]={"status":"failed","rows":[],"error":type(exc).__name__+": "+str(exc)}
    return {"attempted":attempted,"sources":results}
