from common.modules.registry import ModuleSpec
from modules.dubias import blueprint as dubias_blueprint
from modules.abilities import blueprint as abilities_blueprint

MODULES = [
    ModuleSpec("dubias", "模型指纹测试(Dubias)", dubias_blueprint, "index", 10),
    ModuleSpec("abilities", "模型能力测试", abilities_blueprint, "index", 20),
]
