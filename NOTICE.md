# 来源与许可

common/connections/codex.py、dsh.py、errors.py 及对应 CLI 回归测试移植自 ModelTrace（Copyright (c) 2026 xqy2006），MIT 许可见 LICENSE。API 错误脱敏和网络处理从 enrollment.py 的独立网络函数提取；未引入算法模块。

modules/candy/question.py、grading.py 的固定题目与标签判分，以及 static/candy-core.mjs 的顺序执行与统计，迁移自 ModelTrace 的 candy_testing.py、static/candy-test-core.mjs（基线 fad6b36ed6fae808fc68c0b5a145a34f0a946a2b）。tests/test_candy_grading.py、tests/js/candy-core.test.mjs 以原 tests/test_candy_testing.py、tests/js/candy-test-core.test.mjs 为迁移测试基线；新增上下文、版本、连接与失败测试。糖果展示文本脱敏沿用 Common/ModelTrace 的规则，保留回答空白。Copyright (c) 2026 xqy2006，MIT，详见 LICENSE。

modules/dubias 的采样、数字有效性与排名行为参照 ModelTrace 的 Dubias 实现及相关 Python/JavaScript 测试迁移；模块自主封装 lmfpd SDK、指纹库与短期上下文。ModelTrace 代码及测试为 Copyright (c) 2026 xqy2006，MIT，详见 LICENSE。lmfpd 为外部依赖，保留其自身发布包中的许可声明。
