# 本机 CLI 使用流程实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement and independently review this cohesive cross-layer task.

**Goal:** API 保留连接管理，Codex/DSH 在模块使用页直接检测和运行，交互对齐旧版。

**Architecture:** Common 提供无状态本机运行工具及复用 UI；两个模块各自编排、保存覆盖和结果。CLI 不依赖已保存连接。

**Tech Stack:** Flask/Jinja、ES Modules、unittest、Node tests。

**Spec:** ../specs/2026-12-20-local-cli-usage-design.md（本轮批准的覆盖规格）。

## Global Constraints

- Portal 只注册与呈现；Common 被动提供工具，模块高度自治。
- 配置 ~/.ModelTest/，虚拟环境 ModelTest/.venv；不改变正常启动权限修复。
- 保持鸿蒙风格、简约文案、生图 PNG；不展示实现说明。
- 只修改 ModelTest 产品，父项目只作为行为参考。禁止 worktree；未授权提交和推送。
- 不访问真实密钥或付费模型；验证使用临时配置和模拟响应。旧 API 数据保留，旧 CLI 数据不静默删除，损坏配置不覆盖。
- 不递归扫描整个 ModelTest 根目录；排除 modeltest-independent-snp_0ra8 残留，禁止尝试清理它。

## Task 1: 收敛连接管理并恢复本机自动检测

**Files:** common/connections/{service,routes}.py、新增 common/connections/local.py（或清晰等价的 Common 本机工具）、app.py；连接管理模板和 JS；新增公共本机运行 UI/模型选择 JS/CSS；modules/{dubias,candy} 的 service/routes/preferences、模板、脚本、必要 core；tests/test_local_runtime.py、现有 Common/模块 Python 和 JS 测试；README 与三份上位设计。

**Consumes:** 覆盖规格全文；当前 ConnectionSnapshot/complete；旧 static/app.js 中 loadCodexModels/detectCodex/initializeCodex/detectDsh、static/dubias.js 的本机流程；旧 templates/index.html 相应参数。

**Produces:** resolve_local(kind,path='')、POST /common/runtime/<kind>/status 与 /common/runtime/codex/models；API-only CRUD/UI；两个模块全模式正常，自动本机 CLI 无连接 ID。

- [x] 先新增真实行为回归，确认 RED：API CRUD 拒绝新 CLI 记录；无连接时两模块 CLI prepare 成功；CLI 状态/模型请求不依赖数据库；快照冻结实际程序路径/DSH 模型。

```python
assert client.post('/common/connections/api', json={'name':'x','type':'codex','config':{},'defaults':{}}).status_code == 400
assert client.post('/common/runtime/codex/status', json={'path':''}).status_code == 200  # mock get_codex_status
assert client.post('/modules/candy/api/contexts', json={'mode':'codex','path':'','model':'fixture-model','question_id':'candy-v1'}).status_code == 200  # mock discovery/status
```

- [x] 实现 Common 本机解析、明确类型/路径校验、状态/模型接口，复用现有适配器；API 公共 CRUD 不公开 CLI，不持久化 fake connection。增加受限旧记录迁移读取并测试不破坏 API/密钥。
- [x] 两模块参数按 mode 分流 API connection_id 与 CLI path；兼容旧 CLI 偏好，不保留旧 ID 在新公开偏好中。原上下文生命周期、秘密脱敏、Dubias 后端原文评分、糖果顺序/停止保持。
- [x] 写前端 RED：进入 CLI 自动检测/拉模型、API 才显示连接、人工改路径检查、自动检测清除 override、快切模式/路径忽略旧回包、保存不固定自动发现路径、模型目录完整、用户配置开关独立。

```javascript
// 实际页面脚本或 Common 控件的行为测试，使用最小 DOM/模拟边界。
assert.equal(saved.modes.codex.path, ''); // 自动发现路径仅显示
assert.equal(requests.some(x => x.url.includes('/connections/api/') && x.kind === 'codex'), false);
```

- [x] 共享路径/状态/模型组件，接入两个模式页面；保持默认值、用户配置选项、批次冻结和模式归属，旧版等效的开始/停止/错误反馈，移除所有 CLI 连接选择/新建入口。
- [x] 更新旧测试夹具使用本机解析，不因测试兼容保留新 CLI 创建能力；新增迁移/非法字段/无连接/异步覆盖回归。保留原采样及判分测试。
- [x] 更新三份架构/模块设计和 README 指向新流程。跑覆盖改动的 Python 和 Node 测试及语法检查，报告 RED/GREEN/限制；不提交。

Run: `.venv/Scripts/python.exe -m unittest discover -s tests -v`；`node --test tests/test_common_ui.mjs tests/js/*.test.mjs`。新增前端测试若放其他路径需列入最终完整命令。

## 验收

- [x] 独立规格与代码审查及修复复核。
- [x] 浏览器：API-only 管理；两个模块自动发现、模型完整选择、手动路径与重试、状态/错误、API 流程、切换时参数与结果归属。
- [x] 最终完整测试、独立启动检查，使用临时配置，不调用模型。
- [x] 无提交、父项目无跟踪文件变化；记录结果。
