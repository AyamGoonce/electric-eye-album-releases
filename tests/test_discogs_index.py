import gzip
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from engine.discogs_index import build
from engine.discogs_index_refresh import refresh

class DiscogsIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'dump.gz'
        with gzip.open(self.path,'wb') as f:f.write(b'<masters><master id="4"><artists><artist><id>9</id><name>Alpha</name></artist></artists><title>One</title><year>2021</year><genres><genre>Rock</genre></genres></master></masters>')
        self.digest=sha256(self.path.read_bytes()).hexdigest();self.rows=[{'artist':'Alpha'}]
    def test_checksum_and_selective_build(self):
        idx=build(self.path,self.digest,'20261201',self.rows);self.assertEqual(len(idx['candidates']['alpha']),1)
        with self.assertRaises(ValueError):build(self.path,'f'*64,'20261201',self.rows)
    def test_monthly_update_checks_digest_and_preserves_input(self):
        old=build(self.path,self.digest,'20261201',self.rows);now=datetime(2027,1,3,tzinfo=timezone.utc)
        def get(url,limit):
            if 'prefix=' in url:return b'<a>discogs_20270101_masters.xml.gz</a>'
            return (self.digest+' discogs_20270101_masters.xml.gz\n').encode()
        def download(url,path):path.write_bytes(self.path.read_bytes())
        new,report=refresh(old,self.rows,now=now,get=get,download=download)
        self.assertEqual(report['status'],'updated');self.assertEqual(new['dataset_date'],'20270101');self.assertEqual(old['dataset_date'],'20261201')
        no,report=refresh(new,self.rows,now=now,get=lambda *_:self.fail('repeated download check'))
        self.assertEqual(report['status'],'current')
        def wrong(url,limit):return b'discogs_20270101_masters.xml.gz' if 'prefix=' in url else ('f'*64+' discogs_20270101_masters.xml.gz\n').encode()
        with self.assertRaises(ValueError):refresh(old,self.rows,now=now,get=wrong,download=download)

    def test_monthly_publication_failure_does_not_replace_current_index(self):
        old=build(self.path,self.digest,'20261201',self.rows);now=datetime(2027,1,3,tzinfo=timezone.utc)
        def get(url,limit):
            return b'discogs_20270101_masters.xml.gz' if 'prefix=' in url else (self.digest+' discogs_20270101_masters.xml.gz\n').encode()
        def download(url,path):path.write_bytes(self.path.read_bytes())
        def fail(*_):raise OSError('upload failed')
        with self.assertRaises(OSError):refresh(old,self.rows,now=now,get=get,download=download,on_dump=fail)
        self.assertEqual(old['dataset_date'],'20261201')
