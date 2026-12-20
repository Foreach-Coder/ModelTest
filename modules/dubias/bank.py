"""Dubias SDK bridge. Migrated from ModelTrace (MIT, xqy2006)."""
import importlib
import os
import tempfile
from threading import RLock
from common.connections.redaction import _redacted_upstream_text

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
            try:
                return sdk().load(cache=str(self.cache), **self.options())
            except Exception as error:
                raise RuntimeError('Dubias 指纹库加载失败：' + _redacted_upstream_text(str(error), '')[:500]) from error

    def update(self):
        options = self.options()
        if options.get('source') and not options['source'].lower().startswith(('http://','https://')):
            raise ValueError('当前使用本地指纹库，请更新源数据后刷新列表')
        try:
            with self.lock:
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='.dubias-update-', dir=self.cache.parent) as directory:
                    from pathlib import Path
                    staged = Path(directory) / 'data.bin'
                    detector = sdk().load(cache=str(staged), **options)
                    result = catalog(detector)
                    if not staged.is_file() or not staged.stat().st_size:
                        raise OSError('无法保存指纹库')
                    os.replace(staged, self.cache)
                    return result
        except Exception as error:
            raise RuntimeError('更新失败，原有指纹库未替换：' + _redacted_upstream_text(str(error), '')[:500]) from error
