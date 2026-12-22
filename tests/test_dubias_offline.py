import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import httpx
import lmfpd

from app import create_app
from modules.dubias.bank import Bank, catalog


BUNDLE = Path(__file__).resolve().parents[1] / 'modules/dubias/data/data.bin'


def dated_cache(raw, date):
    """Change only the two matching version dates in a valid SDK cache fixture."""
    length = struct.unpack_from('<I', raw)[0]
    bundle = json.loads(raw[4:4 + length])
    detector = raw[4 + length:]
    header_length = struct.unpack_from('<I', detector)[0]
    header = json.loads(detector[4:4 + header_length])
    header['bank_built_at'] = bundle['built_at'] = date
    header_bytes = json.dumps(header).encode()
    data_start = (4 + header_length + 3) // 4 * 4
    rebuilt = struct.pack('<I', len(header_bytes)) + header_bytes
    rebuilt += b'\0' * (-len(rebuilt) % 4) + detector[data_start:]
    bundle['files']['shared_detector.bin']['sha256'] = hashlib.sha256(rebuilt).hexdigest()
    bundle_bytes = json.dumps(bundle).encode()
    return struct.pack('<I', len(bundle_bytes)) + bundle_bytes + rebuilt


class OfflineBankTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = create_app(self.tmp.name)
        self.bank = Bank(self.app.extensions['config_store'])
        self.app.test_client().get('/modules/dubias/api/preferences')
        self.raw = BUNDLE.read_bytes()
        self.offline = lmfpd.load(cache=str(BUNDLE), source=(), ttl=float('inf'))
        real_client = httpx.Client
        def unavailable(request):
            raise httpx.ConnectError('[SSL: CERTIFICATE_VERIFY_FAILED] self signed certificate in certificate chain', request=request)
        self.network = patch('httpx.Client', side_effect=lambda **kwargs: real_client(
            transport=httpx.MockTransport(unavailable), **kwargs))
        self.network.start()
        self.addCleanup(self.network.stop)

    def save_cache(self, data):
        self.bank.cache.parent.mkdir(parents=True, exist_ok=True)
        self.bank.cache.write_bytes(data)

    def test_first_load_uses_bundled_data_when_tls_fails(self):
        detector = self.bank.load()
        self.assertEqual(detector.built_at, self.offline.built_at)
        self.assertGreater(catalog(detector)['model_count'], 0)
        self.assertEqual(self.bank.cache.read_bytes(), self.raw)

    def test_update_installs_offline_package_when_no_cache(self):
        result = self.bank.update()
        self.assertEqual(result['update_source'], 'offline')
        self.assertEqual(result['bank_built_at'], self.offline.built_at)
        self.assertEqual(self.bank.cache.read_bytes(), self.raw)

    def test_offline_update_replaces_older_cache(self):
        self.save_cache(dated_cache(self.raw, '2000-01-01T00:00:00.000Z'))
        self.assertEqual(self.bank.update()['update_source'], 'offline')
        self.assertEqual(self.bank.cache.read_bytes(), self.raw)

    def test_offline_update_preserves_equal_or_newer_cache(self):
        for data in (self.raw, dated_cache(self.raw, '2099-01-01T00:00:00.000Z')):
            with self.subTest(newer=data != self.raw):
                self.save_cache(data)
                before = lmfpd.load(cache=self.bank.cache, source=(), ttl=float('inf'))
                result = self.bank.update()
                self.assertEqual(result['update_source'], 'cache')
                self.assertEqual(result['bank_built_at'], before.built_at)
                self.assertEqual(self.bank.cache.read_bytes(), data)

    def test_corrupt_cache_is_repaired_from_package(self):
        self.save_cache(b'broken')
        self.assertEqual(self.bank.load().built_at, self.offline.built_at)
        self.assertEqual(self.bank.cache.read_bytes(), self.raw)

    def test_damaged_offline_package_never_replaces_cache(self):
        self.save_cache(self.raw)
        damaged = Path(self.tmp.name) / 'damaged.bin'
        damaged.write_bytes(self.raw[:-1] + bytes([self.raw[-1] ^ 1]))
        damaged.with_name('manifest.json').write_bytes(BUNDLE.with_name('manifest.json').read_bytes())
        with patch('modules.dubias.bank.BUNDLE_PATH', damaged, create=True):
            with self.assertRaisesRegex(RuntimeError, '离线'):
                self.bank.update()
        self.assertEqual(self.bank.cache.read_bytes(), self.raw)

    def test_failed_replace_preserves_cache(self):
        old = dated_cache(self.raw, '2000-01-01T00:00:00.000Z')
        self.save_cache(old)
        with patch('modules.dubias.bank.os.replace', side_effect=OSError('access denied')):
            with self.assertRaises(RuntimeError):
                self.bank.update()
        self.assertEqual(self.bank.cache.read_bytes(), old)

    def test_explicit_local_source_errors_do_not_fall_back(self):
        self.app.extensions['config_store'].write_json('modules/dubias/config.json', {
            'schema_version': 1, 'selected_mode': 'manual', 'modes': {},
            'source': str(Path(self.tmp.name) / 'missing-directory'),
        })
        with self.assertRaises(RuntimeError):
            self.bank.load()
        self.assertFalse(self.bank.cache.exists())
        with self.assertRaises(ValueError):
            self.bank.update()

    def test_update_route_returns_offline_feedback(self):
        response = self.app.test_client().post('/modules/dubias/api/bank/update', json={})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['update_source'], 'offline')
        self.assertIn('离线', response.json['update_message'])


if __name__ == '__main__':
    unittest.main()
