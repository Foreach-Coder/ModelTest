import copy
import json
import os
import tempfile
from pathlib import Path
from threading import RLock

class ConfigStore:
    def __init__(self, root=None):
        self.root = Path(root or Path.home() / '.ModelTest').resolve()
        self.lock = RLock()
    def path(self, relative_path):
        path = (self.root / relative_path).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError('配置路径越界')
        return path
    def read_json(self, relative_path, default):
        with self.lock:
            path = self.path(relative_path)
            if not path.exists(): return copy.deepcopy(default)
            try:
                value = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(value, dict): raise ValueError('配置必须为对象')
                return value
            except (UnicodeError, ValueError) as exc:
                raise ValueError(f'配置文件损坏：{relative_path}') from exc
    def write_json(self, relative_path, value):
        with self.lock:
            path = self.path(relative_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
                    temporary = Path(handle.name)
                    json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
                    handle.flush(); os.fsync(handle.fileno())
                os.replace(temporary, path)
            finally:
                if temporary: temporary.unlink(missing_ok=True)
