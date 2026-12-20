from common.modules.registry import ModuleSpec
from modules.dubias import blueprint as dubias_blueprint
from modules.candy import blueprint as candy_blueprint

MODULES = [
    ModuleSpec("dubias", "模型指纹测试(Dubias)", dubias_blueprint, "index", 10),
    ModuleSpec("candy", "糖果测试", candy_blueprint, "index", 20),
]
