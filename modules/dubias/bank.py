"""Dubias SDK bridge. Migrated from ModelTrace (MIT, xqy2006)."""
import importlib
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from common.connections.redaction import _redacted_upstream_text

BUNDLE_PATH = Path(__file__).resolve().parent / 'data' / 'data.bin'


def _version(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed

def sdk():
    try:
        return importlib.import_module('lmfpd')
    except ImportError as error:
        raise RuntimeError('Dubias 组件未安装') from error

def catalog(detector):
    rows = getattr(getattr(detector, '_scorer', None), 'models', None)
    if not isinstance(rows, (list, tuple)) or any(
        not isinstance(row, (list, tuple)) or len(row) != 4
        or not isinstance(row[0], str) or not row[0]
        or any(value is not None and not isinstance(value, str) for value in row)
        for row in rows
    ):
        raise RuntimeError('无法读取 Dubias 模型目录，请检查组件版本和指纹库')
    models = [dict(id=i, name=n or i, family=f or '', family_name=fn or f or '未分类') for i,n,f,fn in rows]
    return dict(models=models, model_count=len(models), bank_built_at=detector.built_at)

class Bank:
    def __init__(self, store):
        self.store = store
        self.cache = store.path('modules/dubias/cache/data.bin')
        self.lock = RLock()

    def options(self):
        from .service import preferences
        source = preferences(self.store).get('source', '')
        return {'source': source} if source else {}

    def load(self):
        with self.lock:
            options = self.options()
            try:
                try:
                    return sdk().load(cache=str(self.cache), **options)
                except Exception:
                    if self._local_source(options):
                        raise
                    detector, _ = self._restore_offline()
                    return detector
            except Exception as error:
                raise RuntimeError('Dubias 指纹库加载失败：' + _redacted_upstream_text(str(error), '')[:500]) from error

    @staticmethod
    def _local_source(options):
        return bool(options.get('source') and not options['source'].lower().startswith(('http://', 'https://')))

    def _restore_offline(self):
        """Validate in staging, keep newer data, and atomically install the bundled cache."""
        try:
            raw = BUNDLE_PATH.read_bytes()
            manifest = json.loads(BUNDLE_PATH.with_name('manifest.json').read_text(encoding='utf-8'))
            if len(raw) != manifest['bytes'] or hashlib.sha256(raw).hexdigest() != manifest['sha256']:
                raise ValueError('离线包校验失败')
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.dubias-offline-', dir=self.cache.parent) as directory:
                staged = Path(directory) / 'data.bin'
                staged.write_bytes(raw)
                # Empty URL sources and infinite TTL prohibit SDK network refreshes here.
                detector = sdk().load(cache=str(staged), source=(), ttl=float('inf'))
                catalog(detector)
                if detector.built_at != manifest['built_at']:
                    raise ValueError('离线包版本不一致')
                bundled_version = _version(detector.built_at)
                current = None
                if self.cache.exists():
                    try:
                        current = sdk().load(cache=str(self.cache), source=(), ttl=float('inf'))
                        catalog(current)
                    except Exception:
                        current = None
                if current is not None and _version(current.built_at) >= bundled_version:
                    return current, False
                os.replace(staged, self.cache)
                return detector, True
        except Exception as error:
            raise RuntimeError('内置离线包不可用：' + _redacted_upstream_text(str(error), '')[:300]) from error

    def update(self):
        options = self.options()
        if self._local_source(options):
            raise ValueError('当前使用本地指纹库，请更新源数据后刷新列表')
        try:
            with self.lock:
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='.dubias-update-', dir=self.cache.parent) as directory:
                    staged = Path(directory) / 'data.bin'
                    try:
                        detector = sdk().load(cache=str(staged), **options)
                    except Exception:
                        detector, installed = self._restore_offline()
                        return {**catalog(detector),
                                'update_source': 'offline' if installed else 'cache',
                                'update_message': '已使用内置离线包' if installed else '联网更新失败，已保留当前版本（离线包无更新）'}
                    result = catalog(detector)
                    if not staged.is_file() or not staged.stat().st_size:
                        raise OSError('无法保存指纹库')
                    os.replace(staged, self.cache)
                    return {**result, 'update_source': 'online', 'update_message': '已更新在线指纹库'}
        except Exception as error:
            raise RuntimeError('更新失败，原有指纹库未替换：' + _redacted_upstream_text(str(error), '')[:500]) from error
