"""Bounded, opt-in MusicBrainz shadow discovery. Never publishes."""
import json
import time
from datetime import date
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from engine.musicbrainz import parse_page

def discover(start, end, *, user_agent, authorized=False, max_pages=10, fetch=None, sleep=time.sleep):
    if not authorized:
        raise PermissionError("Live access requires documented API authorization")
    if not user_agent.strip() or max_pages < 1:
        raise ValueError("Invalid client configuration")
    if date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError("Invalid date range")
    def network(url):
        with urlopen(Request(url, headers={"User-Agent":user_agent,"Accept":"application/json"}), timeout=20) as response:
            return json.load(response)
    fetch = fetch or network
    rows = {}
    offset = 0
    try:
        for page in range(max_pages):
            if page:
                sleep(1.1)
            query = urlencode({"query":f"primarytype:album AND firstreleasedate:[{start} TO {end}]","fmt":"json","limit":100,"offset":offset})
            payload = fetch("https://musicbrainz.org/ws/2/release-group?" + query)
            count = payload["count"]
            groups = payload["release-groups"]
            if not isinstance(count, int) or count < 0 or not isinstance(groups, list):
                raise ValueError("Malformed pagination metadata")
            if not groups and offset < count:
                raise ValueError("Unexpected empty page")
            for row in parse_page(payload):
                if start <= row["date"] <= end:
                    rows[row["source_id"]] = row
            offset += len(groups)
            if offset >= count:
                return {"status":"complete","rows":list(rows.values()),"error":None}
        return {"status":"partial","rows":list(rows.values()),"error":"Page budget exhausted"}
    except Exception as exc:
        return {"status":"partial" if offset else "failed","rows":list(rows.values()),"error":type(exc).__name__ + ": " + str(exc)}
