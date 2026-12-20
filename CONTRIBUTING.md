# 参与开发

使用 Python 3.11+、Git 和 Node.js 20.19+。在仓库根目录创建共用环境：

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e './mars-core[dev]' -e ./mars-app
cd mars-app/web
npm ci
```

## 目录与边界

| 目录 | 职责 |
| --- | --- |
| mars-core | 研究循环、模型、任务、实验库、记忆、CLI |
| mars-app/server | HTTP 服务；通过 mars.api 控制内核，只读研究产物 |
| mars-app/web | 六页工作台、交互图表、中英文文案 |
| mars-deploy | 离线安装、自检、更新、发布审计 |
| bench | 可重复的流程与效果对照协议 |
| docs | 使用与发布手册 |

内核 API 当前为 16。变更公开接口时同步更新应用支持版本、测试和迁移说明。项目声明保持 schema_version 2，新增字段提供缺省值，已有项目与 runs 保持读取兼容。实验记录不可改写。

仓库保持领域中立。项目代码、指标协议、数据和背景资料放在项目文件夹。服务地址、账号、Key、个人路径和内部材料不进入源码、测试、截图或构建产物。测试使用临时项目和回环协议替身。

界面只保留标签、状态、数值、操作和必要错误；沿用可拖动的工作台布局，中英文同步。每项修复增加回归用例，指标由真实评测命令产生，模型不负责判定门槛。

## Python 架构门禁

在仓库根目录用共用环境执行 `python -m pytest -q mars-core/tests/test_architecture_gates.py`。常规内核测试也会运行这组检查。测试直接解析 `mars-core/mars`、`mars-core/mars_memory` 和 `mars-app/server/mars_app` 下的 Python 源码，包含尚未跟踪的文件。

- 业务模块最多 400 行，包含注释和空行。每个新子包都在 `__init__.py` 顶层以字符串列表或元组声明 `__all__`。
- 内核和应用都不能导入 `bench`。跨模块调用使用公开接口，禁止导入私有符号或通过模块别名读取私有成员。
- 子包不能形成循环依赖。相对导入、函数内导入和经包入口重新导出的模块都参与检查。

`mars-core/tests/architecture_c1d9dee.toml` 分项列出上游已有的大文件、包入口、私有依赖与子包环。例外只覆盖列出的文件或依赖关系。重构消除旧问题时同步删除对应项，新增代码不扩充豁免。

### mars_workbench 六边形分层与十项自动门禁

工作台通过 `mars_workbench.bootstrap.create_v1_router` 在 `mars_app` 旁挂载 `/v1`，保留原有 `/api`。遵循 Cosmic Python 的依赖方向，`domain` 定义身份与模型，`ports` 定义三个协议，`application` 的命令只通过 `ExecutionPort` 执行，查询只依赖 `ResearchQueries` 与 `MemoryQueries`。HTTP 层校验输入并映射状态码，适配器封装项目登记、内核和旧产物，只有装配入口负责组合依赖。

运行 `mars-core/tests/test_architecture_gates.py` 和 `mars-app/tests/test_workbench*.py` 检查以下十项。

1. 所有工作台 Python 文件最多 400 行，子包顶层显式声明 `__all__`。
2. 禁止跨模块私有符号导入和访问，禁止导入研究基准包，子包间不成环。
3. 领域、端口与用例不依赖框架、内核或文件系统，端口签名不暴露物理资源。HTTP 层不读取文件。
4. 仅 `adapters/legacy_artifacts*` 可解释旧研究目录和文件名，AST 与字符串扫描拦截泄漏。
5. 通用平台只提供系统视图、文献、提案、进化树、调用轨迹和经验库。禁止课题硬编码及专用实验路由，校验完整路由表并用陌生项目验证六个视图。
6. C1 验证全部 GET 与记忆筛查 POST 在无库、离线和只读回放时保持项目文件清单、哈希和修改时间。创建数据库、迁移与维护须有显式写入口。
7. C2 与 W6 用项目、运行、轮次和来源标识隔离文献。轮次按数值排序，任务 ID 不充当运行 ID。
8. W1 保留所有父边、跨路线关系、提案修订及预检修复。逐种子实测只在条件一致时计算差值。
9. W2 区分缺失日志、损坏行和未写完的尾行，保留已完成调用与工具双向关联。条件筛查按预算组装，运行快照不回填当前经验。
10. W5 从运行详情读取 `data.approval.id` 和信封 `revision`，审批提交 `approval_id`、`approve` 及 `revision`（也可用 `If-Match`）。版本缺失、过期或节点变化返回 409。内核 `approve_research` 支持可选的 `expected_pending`，写入前再次核对节点。

## 本地文件与清理

Git 忽略各级 `runs/`、`local/` 和临时 `REPORT_*.md`。本机配置和需保留的临时报告分别放在 `local/` 和 `local/reports/`。清理演示或测试产物前，先确认它们属于本次运行、相关进程已停止且无需恢复，再按运行 ID 清理对应目录。保留其他运行、`runs/jobs/` 下仍需恢复的任务、研究检查点和实验记录。不要整目录清空 `runs/` 或 `local/`。

## 检查

在仓库根目录执行；各套件分别运行：

```sh
PYTHONPATH="$PWD/mars-core" .venv/bin/python -m pytest -q mars-core
PYTHONPATH="$PWD/mars-core" .venv/bin/python -m pytest -q mars-app
PYTHONPATH="$PWD/mars-core" .venv/bin/python -m pytest -q mars-deploy
cd mars-app/web
npm test
npm run build
```

前端构建放在应用测试之后，更新 web/dist，移除构建替换的旧哈希文件。Python 使用 Ruff，行宽 120；只格式化本次修改的文件，既有未格式化测试仅追加用例。

```sh
ruff format --config ruff.toml path/to/changed.py
ruff format --check --config ruff.toml path/to/changed.py
.venv/bin/python mars-deploy/build/release_audit.py --include-untracked
.venv/bin/python mars-deploy/build/release_audit.py --forbidden-words /path/to/local-words.txt
```

禁用词文件为 UTF-8，每行一个字面词，空行和 # 开头的行跳过；由发布者保存在本机。审计默认扫描 git ls-files 对应的当前内容，包括 dist，命中返回 1、执行错误返回 2，不输出匹配值。二进制图片另做目视核验，PDF 同时提取文本；新增发布文件在提交前使用 --include-untracked 检查。

## 提交与评审

一个提交解决一个具体问题，标题说明行为变化。评审材料写清触发条件、修复结果、测试命令和兼容影响。涉及界面附实际截图；涉及研究执行附临时项目、约定和产物路径。运行、缓存、本机配置和根目录 REPORT_*.md 不入库。

包含凭据或越权访问的问题，通过代码托管平台的私密安全报告入口提交最小复现；入口不可用时使用维护者指定的私密渠道。普通缺陷在 Issue 中提供版本、系统、命令、错误和脱敏日志。
