"""Bounded, idle-expiring preview storage; batches retain their own reference."""
from threading import RLock
from time import monotonic
from .contexts import Expired

class Questions:
    def __init__(self):
        self.items = {}
        self.lock = RLock()
    def clean(self):
        with self.lock:
            for key, item in list(self.items.items()):
                if monotonic() - item['touched'] >= 2100: del self.items[key]
    def add(self, question):
        with self.lock:
            self.clean()
            if len(self.items) >= 128:
                del self.items[min(self.items, key=lambda key: self.items[key]['touched'])]
            self.items[question.question_id] = {'question':question,'touched':monotonic()}
    def get(self, key):
        with self.lock:
            self.clean()
            if not isinstance(key, str) or key not in self.items:
                raise Expired('题目已过期，请重新出题')
            self.items[key]['touched'] = monotonic()
            return self.items[key]['question']
    def release(self, key):
        with self.lock: self.items.pop(key, None)
