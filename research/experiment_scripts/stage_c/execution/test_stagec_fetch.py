import base64, hashlib, io, json, os, sys, unittest
os.environ.update(BUCKET="b", PINS_B64=base64.b64encode(b'{"models":{}}').decode())
sys.path.insert(0, sys.argv.pop(1))
import stagec_fetch as F

class Fake(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False

class T(unittest.TestCase):
    def run_size(self, size, lfs=True):
        data = bytes((i * 7) % 251 for i in range(size))
        puts = []
        F.start_upload = lambda obj, size: "S"
        def put(session, part, start, total):
            puts.append((start, len(part), total))
            return {"generation": "5"} if total != "*" else None
        F.put_chunk = put
        F.urllib.request.urlopen = lambda req, timeout=0: Fake(data)
        pin = {"bytes": size, "verified_by": "LFS_SHA256" if lfs else "GIT_BLOB_OID",
               "sha256": hashlib.sha256(data).hexdigest() if lfs else None,
               "git_blob_oid": None if lfs else hashlib.sha1(f"blob {size}\0".encode() + data).hexdigest()}
        name, res = F.fetch_file("X", "m/m", "r", "f", pin)
        self.assertTrue(res["hub_match"]); self.assertEqual(res["generation"], 5)
        self.assertEqual(sum(p[1] for p in puts), size)
        self.assertNotEqual(puts[-1][2], "*")
        for s, n, t in puts[:-1]:
            self.assertEqual(n % (256 * 1024), 0)
        return puts

    def test_sizes(self):
        for size in (0, 1, 1000, F.CHUNK, F.CHUNK + 1, 2 * F.CHUNK + 12345, 8 * 1024 * 1024 * 9):
            self.run_size(size)
    def test_blob(self):
        self.run_size(5000, lfs=False)
    def test_mismatch(self):
        F.start_upload = lambda obj, size: "S"; F.put_chunk = lambda *a: {"generation": "1"}
        F.urllib.request.urlopen = lambda req, timeout=0: Fake(b"abc")
        _, res = F.fetch_file("X", "m", "r", "f", {"bytes": 3, "verified_by": "LFS_SHA256", "sha256": "0" * 64, "git_blob_oid": None})
        self.assertFalse(res["hub_match"])
unittest.main(verbosity=1)
