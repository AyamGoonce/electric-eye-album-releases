import unittest,json,io,tarfile,tempfile
from pathlib import Path
from engine.mb_dump import scan,import_archive
class DumpTests(unittest.TestCase):
    def group(self,day):
        return {"id":"12345678-1234-1234-1234-123456789012","title":"Album","primary-type":"Album","secondary-types":[],"first-release-date":day,"artist-credit":[{"name":"Artist"}],"tags":[{"name":"test"}]}
    def test_stream(self):
        r=scan(iter([json.dumps(self.group("2027-01-15")),json.dumps(self.group("2025-01-01")),"bad"]),"2026-12-04","2027-06-01")
        self.assertEqual(len(r["rows"]),1)
        self.assertEqual(r["errors"],1)
        self.assertNotIn("tags",r["rows"][0])
    def test_archive(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"dump.tar.xz"
            raw=json.dumps(self.group("2027-01-15")).encode()+b"\n"
            with tarfile.open(path,"w:xz") as t:
                info=tarfile.TarInfo("mbdump/release-group")
                info.size=len(raw)
                t.addfile(info,io.BytesIO(raw))
            self.assertEqual(len(import_archive(path,"2026-12-04","2027-06-01")["rows"]),1)
