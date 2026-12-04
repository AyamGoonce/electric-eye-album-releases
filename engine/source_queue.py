"""Plan integration for every registered source without bypassing access gates."""
from collections import defaultdict, deque

def plan(sources):
    groups=defaultdict(deque)
    seen=set()
    manual=[]
    ready=[]
    for source in sources:
        name=source["name"]
        if name in seen:
            raise ValueError("Duplicate source: "+name)
        seen.add(name)
        status=source.get("status")
        if status in {"manual_only","blocked"}:
            manual.append({"name":name,"status":status})
            continue
        if status in {"shadow_validated","enabled"}:
            ready.append(name)
            continue
        action="locate_endpoint" if not source.get("url") else "audit_access"
        if status in {"permitted","adapter_tested"}:
            action="implement_adapter" if status=="permitted" else "shadow_test"
        groups[source.get("genre","general")].append({"name":name,"url":source.get("url"),"genre":source.get("genre","general"),"action":action})
    queue=[]
    # Interleave families so additional genres cannot be starved.
    while any(groups.values()):
        for group in sorted(groups):
            if groups[group]:
                queue.append(groups[group].popleft())
    return {"total":len(seen),"queue":queue,"manual":manual,"ready":ready}

def batches(queue,size=12):
    if not isinstance(size,int) or size<1:
        raise ValueError("Invalid batch size")
    return [queue[i:i+size] for i in range(0,len(queue),size)]
