"""Offline streaming release-group JSONL import, with no network or publication."""
import json
import tarfile
from datetime import date
from engine.musicbrainz import parse_page

def scan(lines, start, end):
    rows=[]
    errors=0
    count=0
    for line in lines:
        count+=1
        try:
            group=json.loads(line)
            raw=group.get("first-release-date") or ""
            if not isinstance(raw,str) or not start<=raw<=end or len(raw)!=10:
                continue
            # Export factual core fields only; never tags, ratings or annotations.
            records=parse_page({"release-groups":[group]})
            for row in records:
                row["source"]="MusicBrainz core data dumps"
                rows.append(row)
        except (ValueError,TypeError,KeyError,AttributeError):
            errors+=1
    return {"status":"partial" if errors else "complete","rows":rows,"errors":errors,"scanned":count}

def import_archive(path,start,end):
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start>end:raise ValueError("Invalid window")
    with tarfile.open(path,mode="r|*") as archive:
        for member in archive:
            if member.isfile() and member.name.rsplit("/",1)[-1]=="release-group":
                with archive.extractfile(member) as stream:
                    return scan(stream,start,end)
    raise ValueError("Release group data member missing")

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("start")
    parser.add_argument("end")
    parser.add_argument("output")
    args=parser.parse_args()
    result=import_archive(args.archive,args.start,args.end)
    with open(args.output,"w") as f:json.dump(result,f)
