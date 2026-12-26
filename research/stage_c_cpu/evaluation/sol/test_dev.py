"""Offline checks. Never synthesize a judgment or contact a provider."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import dev as d


class TestDev(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_publish(self):
        path=self.root/"sample"
        d.persist(path,b"test")
        d.persist(path,b"test")
        with self.assertRaises(ValueError):
            d.persist(path,b"replacement")
        self.assertEqual(path.read_bytes(),b"test")

    def test_ambiguous(self):
        self.assertTrue(d.reserve(self.root,b"job"))
        with self.assertRaises(FileExistsError):
            d.reserve(self.root,b"job")

    def test_recovery(self):
        d.reserve(self.root,b"job")
        d.persist(self.root/"worker.stdout",b"synthetic canary")
        self.assertFalse(d.reserve(self.root,b"job"))
        with self.assertRaises(ValueError):
            d.reserve(self.root,b"different")

    def test_closed(self):
        with patch.object(d,"STATUS",self.root/"missing"):
            with self.assertRaises(SystemExit):
                d.claude()
            d.persist(d.STATUS,b'{"status":"PARTIAL"}')
            with self.assertRaises(SystemExit):
                d.claude()

    def test_fake_seal(self):
        with patch.object(d,"STATUS",self.root/"fake"),patch.object(d,"ROOT",self.root):
            d.persist(d.STATUS,b'{"status":"SEALED","seal_directory":"claude","seal_sha256":"invalid"}')
            d.persist(self.root/"claude/SEALED_SHA256SUMS.txt",b"bad")
            with self.assertRaises((AssertionError,KeyError)):
                d.claude()

    def test_package(self):
        with patch.object(d,"PKG",self.root/"wrong"):
            d.persist(d.PKG,b"wrong")
            with self.assertRaises(AssertionError):
                d.queue()
        jobs=d.queue()
        self.assertEqual(len(jobs),395)
        self.assertEqual(jobs[365][0],"repeat_packet_01")
        self.assertEqual(len({(x[0],x[-1]) for x in jobs}),395)

    def test_canary(self):
        self.assertEqual(d.fingerprint(),d.read(d.HERE/"dev_canary.json")["dev_fingerprint"])


if __name__=="__main__":
    unittest.main(verbosity=2)
