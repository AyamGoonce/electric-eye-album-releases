"""Parse MusicRow monthly album/EP section from supplied HTML, never fetch here."""
import re
from datetime import datetime
from html.parser import HTMLParser
class Lines(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines=[]
        self.buf=[]
    def flush(self):
        value=" ".join("".join(self.buf).split())
        if value:self.lines.append(value)
        self.buf=[]
    def handle_starttag(self,tag,attrs):
        if tag in {"p","br","h1","h2","h3","h4","li"}:self.flush()
    def handle_endtag(self,tag):
        if tag in {"p","h1","h2","h3","h4","li"}:self.flush()
    def handle_data(self,data):self.buf.append(data)

def parse_monthly(html,source_url,year):
    parser=Lines()
    parser.feed(html)
    parser.flush()
    active=False
    found=False
    day=None
    rows=[]
    errors=[]
    for line in parser.lines:
        if re.fullmatch(r"Album\s*/\s*EP Releases(?:\s*& Radio Add Dates)?\s*:?",line,re.I):
            active=found=True
            continue
        if not active:continue
        if re.search(r"Upcoming Nashville Concerts|Industry Events|Single/Track Releases",line,re.I):break
        try:
            day=datetime.strptime(line+" "+str(year),"%B %d %Y").date().isoformat()
            continue
        except ValueError:pass
        if "/" not in line:continue
        parts=[p.strip() for p in line.split("/")]
        if not day or len(parts)<2 or not all(parts[:2]):
            errors.append("unresolved_release")
            continue
        rows.append({"artist":parts[0],"title":parts[1],"label_hint":"/".join(parts[2:]),"date":day,"release_type":"album_or_ep","source_url":source_url,"verification":"candidate"})
    if not found:errors.append("album_section_missing")
    return {"status":"partial" if errors else "complete","rows":rows,"errors":errors}
