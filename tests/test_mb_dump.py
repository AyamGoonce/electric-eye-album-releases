import unittest,json,io,tarfile,tempfile
from hashlib import sha256
from unittest.mock import patch
from contextlib import redirect_stdout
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
        invalid=self.group("2027-01-16"); invalid["id"]="not-a-uuid"
        result=scan([json.dumps(invalid),json.dumps(self.group("2027-01-15"))],"2026-12-04","2027-06-01")
        self.assertEqual((result["status"],result["rejected_malformed"],len(result["rows"])),("complete",1,1))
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

    def test_verified_network_stream_never_writes_mixed_license_data(self):
        from engine.mb_bulk_stream import download
        item = self.group("2027-01-15")
        item.update({"annotation":"restricted", "genres":[{"name":"restricted"}], "rating":{"value":5}})
        body = json.dumps(item).encode() + b"\n"
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer,mode="w:xz") as tar:
            member=tarfile.TarInfo("mbdump/release-group"); member.size=len(body); tar.addfile(member,io.BytesIO(body))
        raw=buffer.getvalue(); digest=sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"cc0.json"
            with patch("engine.mb_bulk_stream._read", side_effect=["20261212-001002\n",digest+" *release-group.tar.xz\n"]), patch("engine.mb_bulk_stream.urlopen",return_value=io.BytesIO(raw)):
                result=download(output,start="2026-12-13",end="2027-06-11")
            self.assertEqual(result["matches"],1)
            document=json.loads(output.read_text())
            self.assertNotIn("restricted",output.read_text())
            self.assertEqual(document["rows"][0]["date"],"2027-01-15")
            with patch("engine.mb_bulk_stream._read", side_effect=["20261212-001002\n","0"*64+" *release-group.tar.xz\n"]), patch("engine.mb_bulk_stream.urlopen",return_value=io.BytesIO(raw)):
                with self.assertRaisesRegex(ValueError,"checksum"):
                    download(output,start="2026-12-13",end="2027-06-11")
            self.assertEqual(json.loads(output.read_text()),document)

    def test_bulk_records_join_persistent_state_and_public_projection(self):
        from engine.core_bootstrap import main as ingest
        from preview.build_preview import build
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            path=Path(temp)
            data=scan([json.dumps(self.group("2099-01-15"))],"2099-01-01","2099-06-01")
            source=path/"cc0.json"; source.write_text(json.dumps(data))
            ingest(["--bulk-import",str(source),"--checkpoint-root",str(path/"checkpoint"),"--bundle-root",str(path/"bundle")])
            build(path/"bundle",path/"public",core_only=True)
            public=path/"public"; pointer=json.loads((public/"current.json").read_text())
            rows=json.loads((public/pointer["asset"]).read_text())["releases"]
            self.assertEqual([(r["artist"],r["title"],r["date"]) for r in rows],[("Artist","Album","2099-01-15")])
            self.assertFalse(rows[0]["date_verified"])
            with patch("engine.core_bootstrap._fetch",side_effect=AssertionError("unexpected API request")):
                ingest(["--bulk-import",str(source),"--checkpoint-root",str(path/"checkpoint"),"--bundle-root",str(path/"bundle")])

    def test_bulk_refresh_preserves_independent_official_release(self):
        from engine.core_bootstrap import main as ingest
        from engine.checkpoint import load_current
        from tests.test_official_announcements import OfficialAnnouncementTests
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            path=Path(temp); fixture=OfficialAnnouncementTests(); row=fixture.row()
            result={"status":"complete","rows":[row],"research":[]}
            with patch("engine.official_announcements.collect",return_value=result):
                ingest(["--official","--checkpoint-root",str(path/"checkpoint")])
            before=load_current(path/"checkpoint")["state"]
            original=next(iter(before["records"]))
            data=scan([json.dumps(self.group("2099-01-15"))],"2099-01-01","2099-06-01")
            source=path/"cc0.json"; source.write_text(json.dumps(data))
            ingest(["--bulk-import",str(source),"--checkpoint-root",str(path/"checkpoint")])
            after=load_current(path/"checkpoint")["state"]
            self.assertIn(original,after["records"])
            self.assertEqual(len(after["records"]),2)

    def test_snapshot_provenance_is_retained_and_incomplete_provenance_rejected(self):
        from engine.core_bootstrap import main as ingest
        from engine.checkpoint import load_current
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            path=Path(temp); source=path/"cc0.json"
            data=scan([json.dumps(self.group("2099-01-15"))],"2099-01-01","2099-06-01")
            data.update(snapshot="20261212-001002",archive_sha256="a"*64)
            source.write_text(json.dumps(data))
            ingest(["--bulk-import",str(source),"--checkpoint-root",str(path/"checkpoint")])
            row=next(iter(next(iter(load_current(path/"checkpoint")["state"]["records"].values()))["observations"].values()))
            self.assertEqual(row["dump_snapshot"],"20261212-001002")
            self.assertEqual(row["dump_sha256"],"a"*64)
            del data["archive_sha256"]; source.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,"provenance"):
                ingest(["--bulk-import",str(source),"--checkpoint-root",str(path/"checkpoint")])
