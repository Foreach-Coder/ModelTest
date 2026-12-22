# API 连接与本机 CLI 使用流程调整

用户已明确授权实施。本文件覆盖此前三份架构/模块设计中“所有模式都必须选择已保存连接”的条款，其余自治、采样、判分、配置和安全要求保持。

## 用户流程

- 连接管理只提供 API 地址、协议、密钥、默认模型及推理参数的保存/编辑/启停/删除/检查/刷新。移除类型选择与 Codex/DSH 筛选、表单和条目；保留 API 在多个模块间复用。
- Dubias 的手动/API/Codex/DSH 模式和糖果的 API/Codex/DSH 模式保留。仅 API 模式显示连接选择、新建和刷新连接。
- 进入 Codex/DSH 模式时直接检查本机环境；无需预建连接、名称或连接 ID。显示可执行路径、来源、版本和实际状态。路径可选，自动检测后显示完整路径；用户手动修改后重新检查，“自动检测”清除手动覆盖重新发现程序。
- 自动发现的路径仅作显示和本批次快照，不保存成用户手动指定路径，避免应用升级后固定到旧版本。显式手动路径可保存为模块偏好。
- Codex 检测后自动获取模型目录。模型允许选择或输入，列表完整可见且不因输入过滤；刷新与糖果的“读取用户配置”开关无关。优先恢复显式模型偏好，未设置时使用目录默认项/首个可用项；不得硬编码旧模型。推理强度默认 low，适用选项沿用旧功能。
- DSH 默认选择桌面当前模型，允许在当前 provider 内选择或输入其他模型，并保存模块偏好。下拉来自本机配置中声明的模型及桌面当前模型，刷新重新读取配置，不声称是上游完整目录。保持桌面模型时沿用桌面推理设置，换模型时使用该模型自身默认设置，不携带原模型推理强度。发现凭据仅表示保存过凭据，不伪称远端已认证，也不因没有凭据文件阻断环境变量认证。
- 检测/模型刷新期间有简短反馈，重复操作受控。快速切换模式、改路径时旧响应不能覆盖新状态；开始后冻结本批次配置。错误不清除已完成结果或损坏原配置。
- 对齐旧项目 static/app.js、static/dubias.js、templates/index.html 的交互行为，不迁移旧的说明文案、SVG、全局互斥或硬编码模型。

## 边界与后端

Portal 仍仅注册和呈现。Common 提供本机发现、状态、模型目录、不可变运行时快照与单次调用，以及可复用的路径/状态/模型 UI 工具。模块拥有参数、准备/执行、上下文和结果。

Common 新增无状态本机接口：POST `/common/runtime/<kind>/status`，POST `/common/runtime/<kind>/models`，JSON 参数 `{path: ""}`；kind 只允许 codex/dsh。前者返回既有状态结构，后者返回 `{models:[{id,label,...}]}`。DSH 只公开模型标识、名称和默认标志，不公开 provider 私有配置。不创建或保存虚拟 CLI 连接。

`ConnectionService.resolve_local(kind, path='', *, model=None) -> ConnectionSnapshot` 用既有 discover 函数解析并冻结实际程序路径；DSH 同时冻结本次所选模型（缺省为桌面模型）及当前 provider。两模块的 DSH 参数允许 `model`，模型覆盖由 Common 处理，汇总记录实际所选模型。后续 inspect/list_models/complete 复用通用调用契约，保持 cancellation/严格完成/用量/超时清理语义。API 仍通过 resolve(connection_id)。

### DSH 自定义 provider

Common 从 `$DSH_HOME/profiles/desktop/cordis.patch.yml`（默认 `~/.dsh`）一次读取桌面模型及所选 provider 定义，分别保存在私有快照的 `desktop_model`、`desktop_provider_patch`。Dubias 与模型能力测试通过相同的 `complete` 接口调用，无模块专用的配置解析逻辑。

- 支持桌面 `llm-pi-ai.config.providers` 字典，以及插入的 `@deepseek-ai/dsh-llm-pi-ai/provider` 条目；只带入当前 provider 的配置，保留协议、地址、凭据引用、模型、兼容参数、请求头等字段。
- 当前 provider 使用原生 DeepSeek 适配器时，同步其桌面 `llm-deepseek` 或 `llm-deepseek-account` 配置，使模型清单与 `modelOverrides` 同样用于测试执行。
- YAML 按安全数据解析，`off` 等推理级别按文本处理。无关桌面配置中的 `!!js` 不执行也不传递；所选 provider 包含动态表达式、循环引用或不支持的类型时明确报错，错误不包含源文件片段。
- 每次请求写入短期 headless patch；保留临时工作目录、工具禁用、超时清理。既有桌面配置、headless 配置和凭据文件不修改，不整份加载桌面插件或 MCP。
- 批次内使用冻结的桌面模型和 provider 配置；状态、准备和结果接口不返回 provider 私有字段。DSH 原生的全局 home 配置继续由 headless 继承，凭据仍由 DSH 在调用时解析，不复制到 ModelTest 配置。
- 全局 home 配置或凭据在 DSH 自身的读取时机生效；它们不属于本次桌面 provider 快照。桌面 provider 修改在重新开始测试后生效。

回归覆盖 Dubias、糖果、Countdown 的实际请求路径和批次快照。可在 PowerShell 设置 `$env:MODELTEST_RUN_DSH_INTEGRATION='1'` 后运行 `.venv\Scripts\python.exe -m unittest discover -s tests -p test_dsh_integration.py -v`，使用已安装 DSH、临时 DSH_HOME 和本机模拟网关验证两种 provider 配置的请求及凭据引用；测试关闭临时环境内的遥测，不访问外部模型，不读取用户凭据。常规测试默认跳过此安装环境检查。

配置来源：[DSH provider 文档](https://github.com/DeepSeek-ai/DeepSeek-Harness/blob/master/docs/user/guide/providers.md)、[llm-pi-ai 配置参考](https://github.com/DeepSeek-ai/DeepSeek-Harness/blob/master/packages/llm/llm-pi-ai/README.md)。

自动测试请求显式 mode；API 使用 connection_id，CLI 使用 path，不把 CLI connection_id 当作运行入口。批次内路径和桌面模型不得再次随发现结果变化。

## 兼容与验证

已有 API 记录和密钥原样保留。旧 CLI 连接不再公开管理，但不静默删除其数据；提供仅供迁移读取的边界。模块旧 CLI 偏好里的 connection_id 可按原类型映射到路径/缺省模型/推理覆盖，再移除公开偏好里的旧 ID；不匹配或缺失时回到自动检测，不任意选择其他 CLI 记录。无旧数据时直接使用新流程。损坏配置必须保留并报错。

测试覆盖无任何连接即可使用两个 CLI 模式、API 仅管理、旧偏好兼容、自动路径不持久化为覆盖、明确手动路径检查、完整模型目录、模式/路径异步竞态、运行时快照及原业务回归。使用模拟 CLI/HTTP，不发起真实模型请求；浏览器检查实际页面操作链路。

虚拟环境仍在 ModelTest/.venv，配置仍在 ~/.ModelTest，鸿蒙风格、简约文案和生图 PNG 保持。不创建 worktree，不提交或推送，不改父应用。
