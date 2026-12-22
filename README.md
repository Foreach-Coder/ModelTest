# ModelTest · 一站式模型测试

面向 Windows 的本地模型测试工具，将模型指纹测试、模型能力测试和公共调用能力整合到一个界面。可独立运行，无需安装或启动原 ModelTrace 项目。

## 功能

| 模块 | 能力 | 调用方式 |
| --- | --- | --- |
| 模型指纹测试（Dubias） | 挑战采样、指纹匹配、候选排名、指纹库查看与手动更新 | 手动粘贴回答、API、Codex、DeepSeek Harness |
| 模型能力测试 | 糖果、Countdown 固定题与生成题；逐轮判分、正确率、用量、耗时、端到端 TPS | API、Codex、DeepSeek Harness |
| API 连接管理 | 保存地址、协议、密钥和默认参数，检查连接、刷新模型 | 多个测试模块共用 |

Codex 和 DeepSeek Harness 在使用页面自动检测，不需要预先创建连接。模型选择支持手动输入、下拉列表和刷新；DSH 使用桌面版当前提供方，模型可在测试页选择。

## 快速开始

### 1. 准备 Python

安装 **Python 3.10 或更新版本**，推荐 **Python 3.13**（已验证）。Windows 安装时勾选 **Add python.exe to PATH**，或保留 Python Launcher（`py`）。下载地址：[Python for Windows](https://www.python.org/downloads/windows/)。

正常使用不需要管理员权限，也不需要 Node.js。首次安装依赖需要网络；Dubias 随项目附带离线指纹库，联网更新失败时自动使用内置包。

### 2. 获取代码

```powershell
git clone https://github.com/Foreach-Coder/ModelTest.git
cd ModelTest
```

也可在 GitHub 点击 **Code → Download ZIP**，解压到自己有写入权限的目录。

### 3. 启动

双击项目根目录的 **`start.bat`**，或在普通 PowerShell 中运行：

```powershell
.\start.bat
```

启动器会自动完成以下步骤：

1. 在项目根目录创建 `.venv` 虚拟环境。
2. 安装 `requirements.txt` 中的依赖；后续依赖清单变化或环境缺少依赖时自动重新准备。
3. 启动本地服务。

环境准备完成后，浏览器打开 **http://127.0.0.1:5000**。保留启动终端；按 **Ctrl+C** 停止服务。依赖安装失败后可以直接重新运行，无需先删除配置。

其他启动方式：

```powershell
# 端口被占用时
.\start.bat --port 5001

# 只安装/检查环境
.\start.bat --setup-only

# 也可以直接用 Python 启动，具有相同的环境准备能力
python start.py
```

## 开始测试

### API

进入“连接管理”新建 API 连接，填写 Base URL、协议、API Key 和默认模型。保存后，在测试模块的 API 页签选择连接即可。

- Dubias 支持 Responses、Chat Completions、Anthropic Messages、Gemini。
- 模型能力测试支持 Chat Completions 和 Anthropic Messages。
- Base URL 应填写上游或本地代理提供的接口地址；模型列表和调用能力取决于上游服务。

### Codex

先安装并登录 Codex 桌面版或 CLI，然后进入任意测试模块的 Codex 页签。页面会自动检查程序、版本和登录状态，并获取模型目录；可手动指定 `codex.exe` 路径，或点击“自动检测”重新查找。

模型刷新不依赖“读取用户配置”开关。模型能力测试提供该开关；Dubias 按自身采样规则执行。自动检测到的版本路径不会保存成手动覆盖，避免升级后仍固定到旧程序。

### DeepSeek Harness

先安装 DeepSeek Harness 桌面版，完成相应账号或服务配置，并在桌面版选择模型。进入测试模块的 DeepSeek Harness 页签即可检测；必要时可手动指定 `dsh.cmd` 路径。

测试页列出当前提供方在桌面配置中声明的模型，默认选中桌面当前模型；可选择、手动输入或刷新，并记住模块内上次选择。刷新会重新读取本机配置，不向上游查询完整模型目录；没有显式模型清单时至少保留桌面当前模型。未发现已保存凭据不等于认证失败，实际调用结果以上游反馈为准。

Dubias 和模型能力测试均复用桌面版当前选中的自定义 provider，包括接口地址、协议、模型参数和凭据引用，无需在 ModelTest 重建 API 连接。页面选择仅对本模块测试生效，不修改桌面版默认模型；选择桌面当前模型时沿用其推理设置，选择其他模型时使用该模型自身默认设置。批次开始后固定本批次模型与 provider 配置，修改后需重新开始测试。凭据仍由 DSH 管理。

### 选择能力测试题目

在“模型能力测试”选择糖果或 Countdown。Countdown 可选经典题或生成题；生成题的种子留空时每次“换一道”重新生成，填写种子可复现同一版本的题面。当前实际种子显示在题目信息中。

每一批的所有轮次使用当前同一道题目，各轮独立调用模型。重复点击“开始测试”会复用当前题目；修改测试项、出题参数或点击“换一道”才会换题。切换测试项保留连接及模型设置。

### 测试结果

- Dubias 每批采集三份挑战回答；失败重试与并发数按页面设置执行。优先使用有效缓存，无缓存时尝试在线下载，失败则安装项目内置离线包；“指纹库查看”可搜索支持的模型并手动更新。指纹匹配属于统计判断，不是模型身份的保证。
- 模型能力测试默认 5 轮，每轮超时 600 秒，可设置 1–50 轮。点击“停止后续测试”后等待当前轮结束，其余轮次标为未执行。
- 能力测试将超时、调用失败、判题失败和无法判分分别统计；正确率仅以已判定正确或错误的轮次为分母。本批题面、版本及实际种子保留在结果中。
- 批次开始时固定调用参数。结果保留在当前页面，刷新或离开页面后不会作为历史记录保存。

## 文件与配置

```text
ModelTest/
├─ start.bat              Windows 启动入口
├─ start.py               环境准备与服务启动
├─ app.py                 应用装配
├─ common/                Portal、模块注册、配置及公共调用能力
├─ modules/
│  ├─ dubias/             模型指纹测试
│  └─ abilities/          模型能力测试与题目工厂
├─ tests/                 自动化测试
├─ docs/superpowers/      架构、模块设计与验证记录
└─ .venv/                 自动创建，不提交 Git
```

用户配置默认保存在 **`~/.ModelTest/`**，Windows 下通常为 `%USERPROFILE%\.ModelTest\`：

```text
~/.ModelTest/
├─ config.json
├─ connections.json
└─ modules/
   ├─ dubias/config.json
   ├─ dubias/cache/       下载的指纹库
   └─ abilities/config.json
```

旧 `/modules/candy/` 页面会重定向到 `/modules/abilities/`。首次读取且新配置不存在时，从旧 `modules/candy/config.json` 验证并迁移到新配置，保留旧文件；新配置已存在时优先使用新配置。损坏配置报错并保留，不会静默覆盖。

API 密钥保存在本地连接配置中，接口列表不返回密钥。不要把自己的配置目录上传到仓库。备份或迁移配置时，可复制整个 `~/.ModelTest/`；项目 `.venv` 可重新生成，无需备份。

开发或验证时可使用独立配置目录：

```powershell
python start.py --config-root C:\Temp\ModelTest-config --port 5001
```

## 更新与常见问题

- **更新代码**：`git pull` 后重新运行 `start.bat`；启动器会检查依赖清单。已有用户配置保留。
- **找不到 Python**：重新安装 Python 并启用 PATH 或 Launcher，然后打开新的终端。
- **下载依赖失败**：检查终端中的 pip 错误与网络/代理设置，恢复网络后重新运行。已准备好的环境再次启动时不会重复下载依赖。
- **企业内无法下载指纹库**：保留项目中的 `modules/dubias/data/` 目录。点击“更新指纹库”时先尝试联网，失败后使用内置包；当前缓存版本不旧于内置包时保留当前版本。页面显示实际使用结果。此功能不关闭 HTTPS 校验，也不替代首次安装 Python 依赖或模型接口所需的网络。
- **端口已占用**：使用 `start.bat --port 5001`，并访问对应端口。
- **未检测到 Codex/DSH**：确认桌面版已安装，或在测试页填写有效程序路径；程序升级后点击自动检测。
- **配置文件损坏**：程序会报错并保留原文件；先备份报错文件，再修复 JSON 或从自己的备份恢复。
- **更新后界面仍旧**：重启服务，再在浏览器按 `Ctrl+F5` 强制刷新。

## 开发与扩展

内置指纹库的版本、来源与校验值见 `modules/dubias/data/manifest.json`，授权说明随目录保存。维护者可在联网环境执行 `.venv/Scripts/python.exe scripts/update_dubias_bundle.py` 刷新项目内置包，随下一次代码发布分发；用户运行时只更新 `~/.ModelTest/` 缓存，不修改项目文件。

Portal 仅负责模块注册和页面呈现；Common 提供工具；各模块自行管理参数、执行流程和结果。新增模块在 `modules/catalog.py` 注册 `ModuleSpec`，路由挂载到 `/modules/<id>/`，页面继承 `portal/base.html`。

设计说明：[平台架构](docs/superpowers/specs/2026-12-20-platform-architecture-design.md)、[本机 CLI 流程](docs/superpowers/specs/2026-12-20-local-cli-usage-design.md)、[Dubias 模块](docs/superpowers/specs/2026-12-20-dubias-module-design.md)、[模型能力测试](docs/superpowers/specs/2026-12-20-model-abilities-design.md)、[题目工厂接入](docs/abilities-development.md)。本机 CLI 流程文档覆盖早期设计中“CLI 必须保存连接”的条款。

```powershell
.\start.bat --setup-only
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 前端测试额外需要 Node.js 20 或更新版本
node --test tests/test_common_ui.mjs tests/js/*.test.mjs
```

测试使用临时配置和模拟响应，不需要真实模型账户。生产服务部署、多人共享与远程访问不属于当前版本的目标；默认仅监听本机。

## 来源与许可

本项目在 ModelTrace 的相关调用与测试实现基础上重构，Dubias 指纹能力使用 [`lmfpd`](https://github.com/Ikaleio/dubias) SDK。原项目版权与依赖说明见 [NOTICE.md](NOTICE.md)，项目代码遵循 [MIT License](LICENSE)。
