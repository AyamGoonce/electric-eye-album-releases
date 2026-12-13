"""Offline streaming release-group JSONL import, with no network or publication."""
import json
import tarfile
from datetime import date
from engine.musicbrainz import parse_page

def scan(lines, start, end, *, max_scanned=5_000_000, max_matches=100_000):
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in (max_scanned, max_matches)):
        raise ValueError("Invalid dump import limits")
    rows=[]
    seen=set()
    errors=0
    rejected_malformed=0
    count=0
    limit_reason=None
    for line in lines:
        if count >= max_scanned:
            limit_reason="scan_limit"
            break
        count+=1
        try:
            group=json.loads(line)
            raw=group.get("first-release-date") or ""
            if not isinstance(raw,str) or not start<=raw<=end or len(raw)!=10:
                continue
            # Export factual core fields only; never tags, ratings or annotations.
            records=parse_page({"release-groups":[group]})
            for row in records:
                if row["release_group_id"] in seen:
                    continue
                if len(rows) >= max_matches:
                    limit_reason="match_limit"
                    break
                row["source"]="MusicBrainz core data dumps"
                rows.append(row)
                seen.add(row["release_group_id"])
            if limit_reason:
                break
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
                errors+=1
            else:
                # A structurally valid but incomplete entity is not a corrupt
                # stream; reject that candidate without discarding other facts.
                rejected_malformed+=1
    result={"status":"partial" if errors or limit_reason else "complete","rows":rows,"errors":errors,"rejected_malformed":rejected_malformed,"scanned":count}
    if limit_reason:
        result["limit_reason"] = limit_reason
    return result

def bounded_lines(stream, max_line_bytes):
    """Consume oversized lines in bounded chunks and report each as malformed."""
    while True:
        line = stream.readline(max_line_bytes + 1)
        if not line:
            return
        if len(line) > max_line_bytes:
            while line and not line.endswith(b"\n"):
                line = stream.readline(max_line_bytes + 1)
            yield b""
        else:
            yield line


def import_archive(path,start,end, *, max_scanned=5_000_000, max_matches=100_000, max_line_bytes=1_000_000):
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start>end:raise ValueError("Invalid window")
    if isinstance(max_line_bytes, bool) or not isinstance(max_line_bytes, int) or max_line_bytes < 1:
        raise ValueError("Invalid dump line limit")
    with open(path, "rb") as stream:
        return import_stream(stream, start, end, max_scanned=max_scanned, max_matches=max_matches, max_line_bytes=max_line_bytes)


def import_stream(source, start, end, *, max_scanned=20_000_000, max_matches=100_000, max_line_bytes=16_000_000):
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end or isinstance(max_line_bytes, bool) or not isinstance(max_line_bytes, int) or max_line_bytes < 1:
        raise ValueError("Invalid dump import bounds")
    with tarfile.open(fileobj=source,mode="r|*") as archive:
        for member in archive:
            if member.isfile() and member.name.rsplit("/",1)[-1]=="release-group":
                with archive.extractfile(member) as stream:
                    return scan(bounded_lines(stream,max_line_bytes),start,end,max_scanned=max_scanned,max_matches=max_matches)
    raise ValueError("Release group data member missing")

def main(argv=None):
    import argparse
    from engine.metadata_refresh import _atomic_json
    parser=argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("start")
    parser.add_argument("end")
    parser.add_argument("output")
    parser.add_argument("--max-scanned",type=int,default=5_000_000)
    parser.add_argument("--max-matches",type=int,default=100_000)
    parser.add_argument("--max-line-bytes",type=int,default=1_000_000)
    args=parser.parse_args(argv)
    result=import_archive(args.archive,args.start,args.end,max_scanned=args.max_scanned,max_matches=args.max_matches,max_line_bytes=args.max_line_bytes)
    if result["status"] != "complete":
        print(json.dumps({key:value for key,value in result.items() if key != "rows"},sort_keys=True))
        return 1
    _atomic_json(args.output,result)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
