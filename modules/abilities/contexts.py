"""Abilities-owned ephemeral contexts, with no background execution."""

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
            for key, item in list(self.items.items()):
                if not item["active"] and monotonic() - item["touched"] >= 2100:
                    del self.items[key]

    def create(self, snapshot, options, question):
        with self.lock:
            self.clean()
            key = uuid4().hex
            self.items[key] = dict(
                snapshot=snapshot,
                options=options,
                question=question,
                active=False,
                touched=monotonic(),
                next_round=1,
            )
            return key

    @contextmanager
    def use(self, key):
        with self.lock:
            self.clean()
            if not isinstance(key, str) or key not in self.items:
                raise Expired("测试上下文已过期，请重新开始")
            item = self.items[key]
            if item["active"]:
                raise ValueError("当前轮尚未结束")
            item["active"] = True
        try:
            yield item
        finally:
            with self.lock:
                item["active"] = False
                item["touched"] = monotonic()

    def release(self, key):
        with self.lock:
            self.items.pop(key, None)
