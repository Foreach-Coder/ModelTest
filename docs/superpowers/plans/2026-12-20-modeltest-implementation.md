# ModelTest 独立应用实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** 在 ModelTest 内交付可独立运行的 Portal、连接管理、Dubias 与糖果测试，保持现有业务行为。

**Architecture:** Flask/Jinja/ES Modules 单进程应用。Portal 只注册与呈现，Common 提供被动工具；两个模块拥有自己的编排、短期上下文和结果。

**Tech Stack:** Python 3.10+、Flask 3.x、JavaScript ES Modules、lmfpd 0.4.0、unittest、Node 内置测试。

**Spec:** `../specs/2026-12-20-platform-architecture-design.md`、`../specs/2026-12-20-dubias-module-design.md`、`../specs/2026-12-20-candy-module-design.md`。

## Global Constraints

- 禁止使用 Git worktree；未经用户明确授权，禁止提交代码。当前授权是实施，不包含提交和推送。
- Portal 只负责注册与呈现；Common 提供工具；各模块高度自治。
- 所有运行时代码、资源和依赖均在 ModelTest 内；不得通过父目录导入、链接父资源或复用父虚拟环境作为产品运行要求。
- 用户配置存放在 `~/.ModelTest/`。API Key 仅保存在公共连接文件和后端快照中，不在列表接口回传。
- Windows、本机单用户、默认回环地址；首版没有后台测试任务或历史。
- 全部界面采用已确认的鸿蒙风格，文字简约；不得展示开发说明、内部规则或堆叠帮助文案。
- 用户新增要求：主 Logo 和模块图标使用 imagegen 生成的 PNG，不使用 SVG Logo。品牌文字仍为普通文本。
- 测试使用临时配置目录、模拟 HTTP/CLI/SDK，不发起付费模型调用，不读取或修改用户真实配置。
- 保留父项目移植代码的许可和来源。SDK 专用采样、宽松评分、CLI 完整结束、糖果判分规则按规格执行。

## 统一接口（任务间契约）

```python
create_app(config_root=None, module_specs=None)  # Flask；None 时装配 modules.catalog
ModuleSpec(id, name, blueprint, entry_endpoint, order=None)
# current_app.extensions['connections'] -> ConnectionService
# current_app.extensions['config_store'] -> ConfigStore
ConfigStore.read_json(relative_path, default) -> dict
ConfigStore.write_json(relative_path, value) -> None
ConnectionService.list() -> list[dict]  # 脱敏记录，has_key
ConnectionService.get(connection_id) -> dict  # 脱敏记录
ConnectionService.create(payload) -> dict
ConnectionService.update(connection_id, payload) -> dict
ConnectionService.delete(connection_id) -> None
ConnectionService.resolve(connection_id) -> ConnectionSnapshot
# snapshot.id/name/type/config/defaults；frozen，嵌套配置不可变
ConnectionService.inspect(snapshot) -> dict
ConnectionService.capabilities(snapshot) -> dict
ConnectionService.list_models(snapshot) -> list[dict]  # id、label
ConnectionService.complete(snapshot, prompt, *, model=None,
    reasoning_effort=None, timeout=600, temperature=None, options=None,
    cancel_event=None) -> dict
# 返回 text、usage（可空）、elapsed_seconds、可选 transport_session_id
# options 仅使用通用命名：strict_completion、reject_tool_events、
# ignore_user_config、ephemeral、isolated_workspace、disable_tools
```

连接 public shape 为 `id,name,type,enabled,config,defaults,has_key`。API config 为 `base_url,protocol,api_key`（最后一项仅后端），CLI config 为 `path`。协议标识 `responses,chat_completions,messages,gemini`。defaults 为 `model,reasoning_effort`，DSH 不支持覆盖。

Common HTTP 前缀 `/common/connections/api`：GET/POST 根路径，GET/PUT/DELETE `/<id>`，POST `/<id>/inspect`、`/<id>/models`；models 返回 `{models:[...]}`，列表返回 `{connections:[...]}`，保存返回 `{connection:...}`，错误返回 `{error:...}`。模块脚本复用公共的请求/连接选择 UI 工具，不复制密钥表单。

公共页面脚本只绑定自身元素。共享布局 Jinja 区块为 title/content/styles/scripts；模块资源用 Blueprint 自己的静态 endpoint。通用资源由 `portal.static` 提供。Logo PNG 由主代理生成并放到 `common/portal/static/images/`，实现者使用 `modeltest.png,dubias.png,candy.png,connections.png`，不生成 SVG 替代品。

## Task 1: 平台、公共配置与连接工具

**Files:** `app.py,start.py,start.bat,requirements.txt,.gitignore,README.md,LICENSE,NOTICE.md`；`common/config/{__init__,store}.py`；`common/modules/{__init__,registry}.py`；`common/portal/{__init__,routes}.py`、模板及 static；`common/connections/{__init__,service,store,routes,errors,redaction,api,codex,dsh}.py`、模板和 JS；`modules/{__init__,catalog}.py`；`tests/test_platform.py,test_config.py,test_connections.py,test_transports.py`，迁移 CLI 相关回归测试。

**Consumes:** 平台规格、原型视觉、父项目 CLI 和 API 单次调用实现（只作为移植源）。
**Produces:** 上述统一接口、可运行的 Portal 和真实连接管理；空模块目录也能启动。

- [x] 先写配置原子保存/损坏保留、注册冲突、秘密不回传及快照不变性的失败测试；运行记录 RED。

```python
with TemporaryDirectory() as directory:
    app = create_app(config_root=directory, module_specs=[])
    service = app.extensions['connections']
    public = service.create({'name':'代理','type':'api','enabled':True,
        'config':{'base_url':'http://127.0.0.1:8080/v1',
                  'protocol':'chat_completions','api_key':'test-only'},
        'defaults':{'model':'test-model'}})
    assert 'api_key' not in public['config'] and public['has_key']
    snapshot = service.resolve(public['id'])
    service.update(public['id'], {'name':'新名称'})
    assert snapshot.name == '代理'
```

- [x] 实现应用工厂和注册校验，重复 ID、无效 endpoint、越界路由和路由方法冲突拒绝启动。给配置服务传递根目录，不通过模块全局变量绑定测试/真实数据。
- [x] 实现连接持久化、有效 schema 验证、并发读改写锁、API Key 保留/替换/明确清除、不可变快照；不支持参数明确报错。
- [x] 移植 Codex/DSH 路径发现、登录/模型检查、事件解析、进程树清理。将原 Dubias 专用函数重命名/归并为通用严格执行选项，Common 内不出现 Dubias/Candy 业务策略。保留原测试样本和来源声明。
- [x] 可选 cancel_event 提供调用前及执行中取消，CLI 回收进程树，API 释放本地调用资源；不保证上游已停止生成或计费。该工具能力不改变糖果“停止后续”语义。
- [x] 提取原 API 网络与错误解析，不带入 fingerprint/bank_builder 等算法依赖。Common 单次调用至少为糖果完整保留 Chat/Messages，同时支持声明的四种协议；SDK 专用采样留在 Dubias 模块。上游异常包含真实 HTTP 状态、Content-Type、脱敏片段。
- [x] 完成真实连接管理列表、筛选、搜索、编辑抽屉、密钥、启停、删除、检查和模型刷新，参考鸿蒙预览但移除预览标记/示例数据。错误真实，工具不存在不伪造登录成功。
- [x] 建立新项目自身 .venv、依赖及 Windows 启动脚本（不提交环境文件）；默认 127.0.0.1，允许通过明确参数选端口，提供无需安装 SDK 即能导入 Portal 的延迟加载边界。
- [x] 运行聚焦测试及迁移 CLI 回归，记录 GREEN；运行独立复制目录启动检查，交付报告及确切接口。

Run: `.venv/Scripts/python.exe -m unittest discover -s tests -v`（工作目录 ModelTest）。前端语法 `node --check`。不提交。

## Task 2: Dubias 模块

**Files:** `modules/dubias/{__init__,routes,service,sampling,bank,contexts}.py`、`templates/dubias/index.html`、`static/{dubias.js,dubias-core.mjs,dubias.css}`、`modules/catalog.py`、`tests/test_dubias*.py`、`tests/js/dubias*.test.mjs`。

**Consumes:** Task 1 的公共接口；Dubias 设计全文；父项目 SDK 集成和测试。
**Produces:** `/modules/dubias/` 的完整四方式测试、库查看/更新、模块配置及后端快照。

- [x] 先写手动评分边界、库准备失败不调用模型、三题并发/重试和库更新失败保留原文件测试，运行 RED。

```javascript
// 将旧版 runDubiasAutomatic 的请求地址和连接参数替换为模块前缀与 context_id。
// 失败题用原 challenge_id 重试，重试间隔 1000ms。
assert.equal(calls.filter(x => x.kind === 'challenge').length, 3);
assert.equal(calls.filter(x => x.kind === 'failed-cli-challenge').length, 2);
assert.equal(result.analysis.decision, 'partial');
```

- [x] 实现延迟 SDK 加载、generate_challenges(3)、strict=False 分析和错误脱敏；版本保持 lmfpd==0.4.0。
- [x] API 用 Common 快照构造 SDK 配置，经 build_request 后 request_sample，不重复调用 detect；CLI 经 Common.complete 的严格选项，数字阈值 `max(80,ceil(expected*.55))`，完成回合后截取。
- [x] 模块私有 contexts 固定连接和题目，DELETE 不假装取消在途请求，空闲 35 分钟清理；业务并发/重试由前端拥有；服务端验证 ID/挑战和字段边界，浏览器不带密钥。
- [x] 迁移 bank 目录/家族/搜索、刷新与原子手动下载替换，失败保留列表和缓存；模块缓存改为配置根的 modules/dubias/cache/data.bin，不读取 MODELTRACE 环境变量。
- [x] 编写完整鸿蒙页面：四模式、公共连接选择、适用参数、手动复制/粘贴、进度、排名/置信度、错误详情、库页签；省略旧解释长段落；选项保存进模块 config。
- [x] 注册 catalog；单独导入或启动不加载 SDK/缓存、不检查 CLI；完成 Python+Node 聚焦验证和报告。不提交。

Run: `.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_dubias*.py' -v`；`node --test tests/js/dubias*.test.mjs`。

## Task 3: 糖果测试模块

**Files:** `modules/candy/{__init__,routes,question,grading,service,contexts}.py`、`templates/candy/index.html`、`static/{candy.js,candy-core.mjs,candy.css}`、`modules/catalog.py`、`tests/test_candy*.py`、`tests/js/candy*.test.mjs`。

**Consumes:** Task 1 的公共接口；糖果规格全文；原纯函数判分/顺序编排及测试。
**Produces:** `/modules/candy/` 三模式评测、顺序执行、停止后续、指标和回答、模块配置及快照。

- [x] 迁移现有判分与顺序编排测试，补上下文、连接选择、题目版本冲突，运行 RED。

```python
assert grade_candy_answer('<final-answer>21</final-answer>')['status'] == 'correct'
assert grade_candy_answer('<final-answer>21颗</final-answer>')['status'] == 'ungraded'
assert grade_candy_answer('<final-answer>20</final-answer>')['status'] == 'incorrect'
```

- [x] 移植固定 candy-v1 提示词及标签校验，标准答案仅服务端；接口不接受自定义题目；先判原文再脱敏。
- [x] 实现 Common 单次调用的计时、usage/TPS、失败部分回答；默认5轮600秒，轮数1–50、超时30–1800，Chat/Messages协议，不隐藏重试或回退。
- [x] 实现私有快照上下文及配置保存（与 Dubias 自治），Codex 用户配置选项保留、模型刷新独立；DSH只读模型且不以本地凭据存在作为鉴权成功。
- [x] 前端顺序 probe；停止标记在当前轮结束后生效，400/409/410停止后续，普通调用失败继续；正确率分母排除失败/待判定/未执行，缺失不补零。
- [x] 完整鸿蒙页面，三个模式、公共连接选择、题目折叠、进度和停止、精简指标、所有逐轮指标/回答/错误详情；无跨模块状态或互斥。
- [x] 注册 catalog，运行聚焦 Python+Node 测试，报告结果。不提交。

Run: `.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_candy*.py' -v`；`node --test tests/js/candy*.test.mjs`。

## 最终整体验证

- [x] 三任务分别完成规格和代码质量审查，修复重要问题后整体验证。
- [x] 运行完整新项目 Python/Node 测试及独立目录 smoke；不改父应用。
- [x] 浏览器检查 Portal、连接 CRUD、两模块主要 UI、错误/空状态和图标加载，使用临时配置根，不发起真实模型请求。
- [x] 检查资源和许可都在新目录；生成的四枚 PNG 完整落盘，HTML 不使用 SVG Logo。
- [x] 更新设计/实施进度，提供本机可用地址与启动方式；不提交、不推送。


验证结果与环境限制见 [实施与验证记录](../2026-12-20-implementation-validation.md)。
