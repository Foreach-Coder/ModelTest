"""Built-in factory registration; no dynamic code loading."""

from .candy import CandyFactory
from .countdown import CountdownFactory


class FactoryRegistry:
    def __init__(self, factories):
        self._factories = {}
        for factory in factories:
            if not isinstance(factory.id, str) or not factory.id or factory.id in self._factories:
                raise ValueError("测试项标识无效或重复")
            self._factories[factory.id] = factory

    def list(self) -> list[dict]:
        return [factory.public() for factory in self._factories.values()]

    def get(self, factory_id):
        if not isinstance(factory_id, str) or factory_id not in self._factories:
            raise ValueError("测试项不存在")
        return self._factories[factory_id]


def default_registry():
    return FactoryRegistry([CandyFactory(), CountdownFactory()])
