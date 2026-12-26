import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import v3 as v


class Recovery(unittest.TestCase):
    def test_limits(self):
        self.assertLess(v.guard(27000), 5.5)
        for args in [(28000,), (27000, .3), (100, 0, False)]:
            with self.assertRaises(RuntimeError):
                v.guard(*args)

    def test_manifest(self):
        data = b'{"item_key":"x"}\n'*2
        for digest in [v.DEV,v.g.sha_bytes(data)]:
            with self.assertRaises(ValueError):
                v.check_inputs(data,digest,2)

    def test_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items = {k:dict(context_sha256=k) for k in 'ab'}
            cfg = dict(config_id='A',experiment='A',revision='rev')
            def store(name, fp='good'):
                return v.g.Store(root/name,'main',fp,list(items),dict(a='1',b='2'))
            old = store('durable')
            row = dict(item_key='a',prompt_sha256='1',run_fingerprint='good',experiment='A',
                       raw_text='bad json', **{'pass':'main'}, **v.extra(items['a'],cfg,'bad json'))
            old.write(row)
            with self.assertRaises(RuntimeError):
                v.restore(store('bad','other'),old.dir,items,cfg,'main')
            (old.dir/'b.json').write_bytes(b'{')
            fresh = store('fresh')
            for _ in range(2):
                self.assertEqual(v.restore(fresh,old.dir,items,cfg,'main'),{'a'})
            self.assertTrue(fresh.events)
            self.assertEqual(fresh.assemble()[1],['b'])
            with self.assertRaises(SystemExit):
                fresh.write(row)
            fresh.write(dict(row,item_key='b',prompt_sha256='2'))
            self.assertEqual(len(fresh.assemble()[0]),2)

    def test_timeout(self):
        with patch.object(v,'original_upload',side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                v.strict_upload()
        with patch.object(v,'original_upload',return_value="EXISTS"):
            with self.assertRaises(RuntimeError):
                v.strict_upload()


if __name__ == '__main__':
    unittest.main()

