# 模型能力测试 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking. 用户已授权连续实施；不提交、不使用 worktree。

**Goal:** 将糖果测试升级为统一模型能力测试，以题目工厂和题目自判题接入糖果及 Countdown。

**Architecture:** 工厂创建不可变题目，题目持有答案和判分方法，模块执行器只调用模型及题目判分。Portal/Common 边界不变。

**Tech Stack:** Python 3.10+、Flask/Jinja、JavaScript ES Modules、unittest、node:test；不增加运行时依赖。

**Spec:** `docs/superpowers/specs/2026-12-20-model-abilities-design.md`

## Global Constraints

- 工作目录仅使用 `D:/develop/ModelTest`。禁止 Git worktree；未经用户明确授权，禁止提交代码。
- 用户配置仍在 `~/.ModelTest/`，虚拟环境仍在项目根目录 `.venv/`。
- Portal 只负责注册与呈现；Common 提供工具；各模块高度自治。
- 首版支持单测试项、单模型、同一题目多次独立请求。
- 页面只保留与用户操作和判断相关的文案，不展示工厂、接口、开发约束等内部说明。
- 使用现有鸿蒙样式、PNG 资源和单行模型选择控件；不生成 SVG 图标。
- 模型调用测试替换外部传输，不使用真实凭据或消耗真实模型额度。

## Task 1: 题目工厂、糖果题和 Countdown 自判题

**Files:** 创建 `modules/abilities/contracts.py`、`modules/abilities/factories/{__init__,registry,candy,countdown}.py`、`tests/test_ability_questions.py`。本任务不改变应用注册或旧糖果代码。

**Interfaces:**
- `GradeResult(status: str, final_answer: object, grading_reason: str)`。
- `Question` 协议提供 `question_id/factory_id/version/title/prompt`、`public() -> dict`、`grade(answer: str) -> GradeResult`。
- `QuestionFactory` 提供 `id/name/version/parameters`、`create(params: dict) -> Question`、`public() -> dict`。
- 登记表 `FactoryRegistry(factories)` 提供 `list() -> list[dict]`、`get(factory_id) -> QuestionFactory`；`default_registry()` 提供两个内置工厂。

- [x] 写失败测试：合法式 `(100+3)*(6*75/50)+25` 正确；`50*(25-6)+6/3` 错误；任意函数调用不执行；糖果 21 正确、20 错误，严格标签回归；相同 seed 题面相同且实例 ID 不同；公开数据不含答案或见证。生产变更若忽略数字多重集或公开内部见证，测试必须失败。

```python
question = CountdownFactory().create({'source': 'fixed'})
assert question.grade('<final-answer>(100+3)*(6*75/50)+25</final-answer>').status == 'correct'
assert question.grade('<final-answer>50*(25-6)+6/3</final-answer>').status == 'incorrect'
```

- [x] 运行 `.venv/Scripts/python.exe -m unittest discover -s tests -p test_ability_questions.py -v`，记录预期失败。
- [x] 实现协议与冻结数据类、工厂验证、显式登记、糖果判题迁移、受限 AST 解析及有界确定性生成。生成验证使用独立安全算术检查或已知固定种子手工核验样本，不只让生成器自证。

```python
class FactoryRegistry:
    def get(self, factory_id):
        if not isinstance(factory_id, str) or factory_id not in self._factories:
            raise ValueError('测试项不存在')
        return self._factories[factory_id]
```

- [x] 重跑题目测试及已有糖果判分回归，提交任务报告（不 Git 提交），再做独立任务审查。

## Task 2: 通用执行服务、路由、配置迁移及模块接入

**Files:** 创建 `modules/abilities/{__init__,routes,questions,contexts,service,preferences,results}.py`（可合并小文件）；修改 `modules/catalog.py`、`app.py`、Portal 模板；迁移旧糖果模板/静态文件到 abilities 并先做命名替换；修改 `tests/test_candy_routes.py` 及引用旧路径的测试；新增 `tests/test_abilities.py`。完成后移除旧 `modules/candy` 业务实现，避免重复维护。

**Interfaces:** 消费 Task 1 的 `default_registry()/Question/GradeResult`。模块服务 `Abilities(store, connections, registry=None)` 提供 `create_question(payload)`、`prepare(payload)`、`probe(payload)`、`questions.release(id)`、`contexts.release(id)`。API 和偏好字段严格遵循设计文档第 5、6 节。页面初始迁移允许暂时缺少新选题控件，由 Task 3 完成。

- [x] 写失败测试覆盖预览 → 固定批次 → 独立轮次的完整 API；注入第三种工厂得到自定义合法判分，证明执行器无题型分支；释放预览后批次可继续；题目错配/过期/轮次重放不得调用传输。

```python
question = client.post('/modules/abilities/api/questions', json={'factory_id':'countdown','params':{'source':'fixed'}}).json
batch = client.post('/modules/abilities/api/contexts', json={'question_id':question['question_id'],'mode':'api','connection_id':connection_id}).json
result = client.post('/modules/abilities/api/probe', json={'context_id':batch['context_id'],'question_id':question['question_id'],'round':1})
assert result.json['execution_status'] == 'completed'
```

- [x] 运行新的服务测试确认失败；迁移已有测试的入口/实例 ID，保留原有快照、损坏配置、密钥脱敏、CLI 参数、部分输出和停止行为断言。
- [x] 实现有界题目预览仓库与通用批次服务、异常分层及递归脱敏。既有 API 协议范围保持 Chat Completions/Messages；Codex/DSH 模式按现有行为保留。

```python
response = connections.complete(snapshot, question.prompt, **call_options)
grading = question.grade(response['text'])
# 输出前由结果构造器脱敏；传输异常和判题异常使用不同结果状态。
```

- [x] 将现有糖果设置只读迁移到新配置；新文件损坏不可回退覆盖。只注册 abilities 入口，旧糖果页重定向；应用使用新模板、静态路径和 PNG 图标，Dubias 不改行为。
- [x] 运行 Python 全量回归，修复兼容问题；报告本任务未完成的 UI 工作边界，独立审查服务代码。

## Task 3: 统一页面、选题生命周期与完整交付

**Files:** `modules/abilities/templates/abilities/index.html`、`modules/abilities/static/{abilities.js,abilities-core.mjs,abilities.css}`、`tests/js/abilities-*.test.mjs`（迁移原 candy 文件测试）、`README.md`、`docs/superpowers/README.md`、平台/糖果设计文档的迁移说明。新增模块开发说明描述登记工厂接口及实际文件。

**Interfaces:** 使用 Task 2 API；模板元素统一 `abilities-` 前缀。核心导出 `validateAbilitySettings`、`runAbilityBatch`、`summarizeAbilityResults`，模型选择和 Common runtime 控件继续复用。参数来自工厂描述，不写 `factory_id == countdown` 的页面分支。

- [x] 为换题竞态、选题失败禁用开始、重复测试固定题目、切换测试项保留模型、超时/判题失败统计、页面离开后不再发请求写失败测试。已有 BFCache、运行设置锁定、停止、模型刷新与偏好保存测试继续保留。

```javascript
const summary = summarizeAbilityResults([
  {status:'correct'}, {status:'timeout'}, {status:'grading_error'}
], 3);
assert.equal(summary.counts.timeout, 1);
assert.equal(summary.counts.grading_error, 1);
assert.equal(summary.gradedRounds, 1);
```

- [x] 执行 `node --test tests/js/*.test.mjs tests/test_common_ui.mjs`，记录失败；接入工厂列表及参数渲染，使用请求序号拒绝过时响应，替换/离开释放预览；运行时锁定全部相关控件。
- [x] 修改结果展示并固定本批题面与元信息；逐次回答使用 textContent，语义状态和耗时单独展示；保留单行模型选择器。
- [x] 更新 README、开发接入说明及旧架构文档覆盖关系，记录配置迁移和旧页面重定向；不在产品页面展示开发文案。
- [x] 执行全量 Python/Node 回归，真实浏览器验证默认糖果、Countdown 固定/生成、模型模式切换和布局；使用临时配置根验证启动，不改用户实际配置；记录验证证据。
- [x] 独立任务审查和最终整体审查后修复问题，交付设计、实现与验证结果，不提交或推送。
