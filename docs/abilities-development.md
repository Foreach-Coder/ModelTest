# 模型能力测试：题目工厂接入

能力测试是自治模块 `modules/abilities/`。新题型只登记到内部工厂表，不新建 Portal 模块，不修改 Common 调用工具或通用执行器。

## 实际文件

| 文件 | 职责 |
| --- | --- |
| `contracts.py` | `QuestionFactory`、`Question` Protocol 与不可变 `GradeResult` |
| `factories/registry.py` | `FactoryRegistry` 显式登记，`default_registry()` 加载内置工厂 |
| `factories/candy.py`、`factories/countdown.py` | 创建题目、公开参数、题目自己的判题规则 |
| `questions.py` | 有界预览仓库、过期和幂等释放 |
| `contexts.py` | 批次快照、轮次顺序、互斥和释放 |
| `service.py`、`results.py` | 单次调用、执行和判题状态分离、脱敏结果 |
| `preferences.py`、`routes.py` | 描述驱动参数验证、五字段偏好迁移与模块 API |
| `templates/abilities/index.html`、`static/abilities*` | 描述驱动控件、预览生命周期、批次和统计 |

## 工厂和题目契约

实现稳定的 `id/name/version/parameters` 属性、`public()` 和 `create(params)`。`public()` 返回工厂公开描述。把实例加入 `default_registry()` 的列表；测试可向 `Abilities(store, connections, registry=...)` 注入登记表。禁止动态加载用户代码。

`parameters` 是字段描述列表，控件支持 `select` 和 `integer`：

```python
parameters = [
    {'name': 'source', 'label': '出题方式', 'type': 'select', 'default': 'fixed',
     'options': [{'value': 'fixed', 'label': '经典题'},
                 {'value': 'generated', 'label': '生成题'}]},
    {'name': 'seed', 'label': '种子', 'type': 'integer', 'required': False,
     'default': None, 'min': 0, 'max': 4294967295,
     'visible_when': {'source': 'generated'}},
]
```

`visible_when` 是字段值相等条件映射，所有条件满足才显示。可选整数空值为 `null`。偏好校验只读取描述，不调用 `create()`；工厂还应验证参数业务约束。前端不按工厂 ID 分支。隐藏参数可保留用户原设置，工厂决定哪些参数对本次题目有效。

`create()` 返回完整、不可变的题目对象，包含 `question_id/factory_id/version/title/prompt`、`public()` 和 `grade(answer)`。每次创建分配新的唯一实例 ID；规则版本独立。`public()` 仅返回 `question_id/factory_id/version/title/prompt/parameters` 六字段，不能包含标准答案、生成见证或内部约束。`grade()` 必须无作答状态副作用，返回 `GradeResult`，状态为 `correct/incorrect/ungraded`，原因是字符串或 `None`。

`final_answer` 可是 JSON 值或结构；执行器在判题边界归一化 JSON 对象键，拒绝 NaN/Infinity 和不可序列化对象，将异常归为 `grading_error`。前端以文本呈现 JSON；零和缺失值有区别。模型调用失败或超时不对部分回答判分，判题异常仍保留已完成调用的回答、用量与 TPS。

## 页面和 API 生命周期

接口前缀 `/modules/abilities/api/`：GET `factories`、GET/PUT `preferences`、POST `questions`（`{factory_id, params}`）、DELETE `questions/<id>`；POST `contexts` 绑定预览 ID 和调用参数，POST `probe` 使用 `{context_id, question_id, round}`，DELETE `contexts/<id>` 清理批次。

浏览器初始化恢复偏好后创建一次预览。更改测试项、参数或换题立即使旧预览失效；异步响应按序号接纳，过时响应释放。失败禁止开始。开始及重复批次绑定当前预览，不再次出题。批次内同一题面多次独立模型请求，固定连接快照。运行期间锁定题目、模式和调用参数；停止只影响尚未发起的轮次。离开释放预览及上下文，不再启动新轮；BFCache 恢复重新加载页面。

种子输入留空表示每次出题自动生成。公开实际种子只显示在预览与批次元信息，不回填表单、不隐式写入偏好。显式输入种子才持久保存供复现。结果区保留本批题面、版本及参数，不随之后的预览改变。

## 配置和验证

`~/.ModelTest/modules/abilities/config.json` 严格包含 `schema_version/selected_factory/factory_options/selected_mode/modes`；`factory_options` 按工厂 ID 分组。新文件不存在时读取并验证旧糖果配置，只写新路径；新文件损坏时保留并报错。偏好不保存密钥、标准答案、模型回答或题目实例 ID。

新增工厂应验证参数边界、独立实例、公开信息无答案泄露、判题正误与非法格式、生成种子复现和有界生成失败。通过注入登记表测试通用执行器无题型分支。生命周期回归覆盖换题竞态、失败禁用开始、固定题目、状态分层、停止和离开。

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -q
node --test tests/js/*.test.mjs tests/test_common_ui.mjs
```

使用临时配置根和模拟模型传输，避免真实凭据或额度。布局另用真实浏览器验证默认糖果、Countdown 固定/生成、三种调用模式、窄屏及单行模型选择器。
