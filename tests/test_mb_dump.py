import unittest,json,io,tarfile,tempfile
from pathlib import Path
from engine.mb_dump import scan,import_archive,main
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
    def test_explicit_bounds_and_oversized_lines_fail_visible(self):
        rows=[json.dumps(self.group("2027-01-15")) for _ in range(3)]
        result=scan(iter(rows),"2026-12-04","2027-06-01",max_scanned=2)
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["limit_reason"],"scan_limit")
        self.assertEqual(len(result["rows"]),1)
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"dump.tar.xz"
            raw=b"x"*1000+b"\n"+json.dumps(self.group("2027-01-15")).encode()+b"\n"
            with tarfile.open(path,"w:xz") as archive:
                info=tarfile.TarInfo("mbdump/release-group")
                info.size=len(raw)
                archive.addfile(info,io.BytesIO(raw))
            result=import_archive(path,"2026-12-04","2027-06-01",max_line_bytes=512)
            self.assertEqual(result["errors"],1)
            self.assertEqual(len(result["rows"]),1)
            self.assertEqual(result["status"],"partial")
            output=Path(root)/"output.json"
            output.write_text("last known good")
            code=main([str(path),"2026-12-04","2027-06-01",str(output),"--max-line-bytes","512"])
            self.assertEqual(code,1)
            self.assertEqual(output.read_text(),"last known good")
