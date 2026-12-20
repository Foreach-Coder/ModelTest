"""Short-lived module contexts; release never claims to cancel an active call."""
from contextlib import contextmanager
from threading import RLock
from time import monotonic
from uuid import uuid4

class Expired(ValueError):
    pass

class Contexts:
    def __init__(self):
        self.items = {}
        self.lock = RLock()

    def clean(self):
        with self.lock:
            now = monotonic()
            for key, item in list(self.items.items()):
                if not item['active'] and now - item['touched'] >= 35 * 60:
                    del self.items[key]

    def create(self, snapshot, options, challenges):
        with self.lock:
            self.clean()
            key = uuid4().hex
            self.items[key] = dict(snapshot=snapshot, options=options, challenges={str(c['id']):c for c in challenges}, samples={}, touched=monotonic(), active=0)
            return key

    @contextmanager
    def use(self, key):
        with self.lock:
            self.clean()
            if not isinstance(key,str) or key not in self.items:
                raise Expired('测试上下文已过期，请重新开始')
            item = self.items[key]
            item['active'] += 1
        try:
            yield item
        finally:
            with self.lock:
                item['active'] -= 1
                item['touched'] = monotonic()

    def release(self, key):
        with self.lock:
            self.items.pop(key, None)
