# MARS V2 架构演进、文件依赖树、后端接口清单与提交记录手册

> 对比基线：旧版 `upstream/main`（提交 `c1d9deeeb7`） → 新版 `standalone/v2`（共演进 **45** 次提交）。
> 数据来源：仓库 AST 静态导入图扫描 + 运行态 FastAPI `/openapi.json` 实测提取。

## 1. 新旧版整体代码体量与分层变化

| 子系统目录 | 架构角色 | 旧版文件数 / 行数 | 新版文件数 / 行数 | 关键变化说明 |
|---|---|---:|---:|---|
| `mars-app/web/src/workbench/` | **V2 新版前端视图层** | `0` / `0` | `47` / `4,656` | 全新六大视图（系统/文献/提案/进化树双可视化/轨迹/经验库），40 个 TS/TSX 文件均长仅 **97 行** |
| `mars-app/web/src/`（其余目录） | 共享配置与工具抽屉前端 | `75` / `12,388` | `41` / `5,794` | 净砍掉 **53%** 旧版冗余 V1 页面（提交 `f809fc0` 单次清理 `-11.3k` 行），前端总代码反降 `1,938` 行 |
| `mars-app/server/mars_workbench/` | **V2 六边形工作台后端** | `0` / `0` | `26` / `3,345` | 严格 `http → application → ports ← adapters → domain` 五层架构，**0 个超 400 行文件**，对 `mars_app` **0 反向导入** |
| `mars-app/server/mars_app/` | FastAPI 宿主与配置/导出层 | `33` / `10,195` | `29` / `8,495` | 删掉旧 `memory_routes.py`（31 路由）、`figure_routes.py`（13 路由）等死接口；仅通过 1 条接缝挂载 `mars_workbench` |
| `mars-core/mars/` | 双阶段科研进化引擎核心 | `81` / `35,698` | `83` / `36,850+` | 新增多起点种子 `seeds` Pareto 采样、alphaXiv MCP + 内网 arXiv 网页检索、慢思考模型超时/防死锁、外部文档开关与父代拓扑一致性 |
| `mars-core/mars_memory/` | 持久化经验与证据账本 | `20` / `4,502` | `20` / `4,541` | 切断对 `step1.analyze` 检索词的上游污染，聚焦立项查重、已证伪避坑与历史实测对照 |
| `mars-core/prompts/` | 阶段提示词模板 | `11` / `349` | `11` / `360+` | 增加字数预算控制、编码沙箱白名单透出、第一性原理防套路与多基线提示 |
| `mars-deploy/` | 离线打包与环境自检 | `45` / `4,174` | `47` / `4,436` | 新增 `mars.env` 代理覆盖同步、`sources.intranet.yaml`、离线 `tiktoken` 词表与本地 ZCode 打包 |
| `mars-core/tests/` | 核心测试与架构门禁 | `84` / `24,689` | `93` / `26,600+` | 新增 `test_architecture_gates.py` 静态 AST 门禁、自死锁静态审计、内网检索、多起点种子与外部文档开关测试 |

---

## 2. 全栈单向依赖树（AST 实测导入矩阵）

### 2.1 后端与引擎四大 Python 包依赖矩阵

- `mars_app → mars_workbench`：**1 条边**（仅 `mars_app/main.py` 调用 `mars_workbench/bootstrap.py` 挂载 `/v1/projects` 路由）
- `mars_workbench → mars_app`：**0 条边**（100% 纯净隔离，不反向耦合旧宿主）
- `mars_workbench → mars`：**1 条边**（`adapters/mars_api.py` 读取完整性异常类型）
- `mars_workbench` 内部 **58 条单向边**：
  - `domain/`（`identity.py` 84L、`models.py` 129L、`evolution_model.py` 342L）：**0 外部依赖**
  - `ports/`（`protocols.py` 47L）：仅依赖 `domain`
  - `application/`（`queries.py` 82L、`commands.py` 42L）：仅依赖 `domain` + `ports`
  - `http/`（`routes.py` 176L）：仅依赖 `application` + `domain`
  - `adapters/`（13 个模块，最大 281L）：实现 `ports`，封装只读 SQLite、`trace_cache.py` 增量偏移缓存、Git diff 与 AST 计算图提取
- `mars → mars_memory`：**73 条边**；`mars_memory → mars`：**11 条边**（旧内核历史双向依赖，已由 `architecture_c1d9dee.toml` 冻结上限，严禁新增）

### 2.2 前端四大模块层依赖矩阵（78 个 TS/TSX 文件）

- `workbench_v2 → workbench_v2`：**124 条边**（40 个 TS/TSX 文件，3,918 行，均长 97 行）
- `workbench_v2 → components_shared`：**2 条边**（仅 `ToolPanel.tsx` 复用 `ConstraintField` 与 `StudyGates`）
- `workbench_v2 → core_client`：**3 条边**
- `workbench_v2 → pages_legacy`：**0 条边**
- `pages_legacy / components_shared → workbench_v2`：**0 条边**

---

## 3. 按开发需求快速找文件指南

| 你想修改或排查的功能 | 主入口文件 | 配套联动文件 |
|---|---|---|
| 新建研究表单（默认轮数、门禁 Tab 补全、三份外部 `.md` 注入开关） | `mars-app/web/src/workbench/ToolPanel.tsx` | `mars-app/web/src/components/StudyGates.tsx`, `ConstraintField.tsx` |
| 进化树横向树状图、全屏看树/看代码、DSP 计算图、Loss 收敛曲线 | `mars-app/web/src/workbench/views/evolution/` | `mars-app/server/mars_workbench/domain/evolution_model.py`, `adapters/legacy_artifacts_visuals.py` |
| 调用轨迹详情原文（Prompt/思考/输出）、分页与增量缓存 | `mars-app/web/src/workbench/views/TraceView.tsx` | `mars-app/server/mars_workbench/adapters/trace_cache.py`, `trace_normalizer.py` |
| 研究指令右侧抽屉拖拽宽度、切页草稿保留、防追问 Tab 模板 | `mars-app/web/src/components/CommandBar.tsx` | `mars-app/server/mars_app/command_routes.py`, `mars-core/mars/director.py` |
| 外部文献检索（alphaXiv MCP、内网 arXiv 网页解析、PDF 校验、代理） | `mars-core/mars/research.py` | `local/sources.yaml`, `mars-deploy/templates/sources.intranet.yaml`, `mars-deploy/install/run.py` |
| Step 1 问题分析、检索词生成、提案起草、质询与打分 | `mars-core/mars/step1.py` | `mars-core/prompts/analyze.md`, `propose.md`, `critique.md`, `judge.md` |
| 可采样种子基线（`seeds`）注册入库与 Pareto 多起点采样 | `mars-core/mars/archive.py` | `mars-core/mars/step2.py` (`_ensure_seeds`), `.mars/project.yaml` |
| 编码 Agent 沙箱路径/命令白名单与父代感知一致性检查 | `mars-core/mars/codingagent.py` | `mars-core/mars/step2.py` (`ALLOWED_COMMANDS`, `_task`), `mars-core/mars/pretrain.py` |
| 模型调用超时、`max_tokens` 上限与慢思考模型兼容 | `mars-core/mars/llm.py` | `local/models.yaml`, `mars-core/mars/gateway.py` |
| 三份外部知识文档（`context_sources` / `domain` / `implement`）开关 | `mars-core/mars/project.py` (`external_docs_settings`) | `mars-core/mars/run.py` (`prompt_text`, `refresh_kb`), `mars-core/mars/workspace.py` |

---

## 4. 三份外部 `.md` 知识文档职责与显式开关（`external_docs`）

项目共有三类外部 Markdown 文档，可在新建研究界面勾选/取消，或在 `contract.yaml` / `.mars/project.yaml` 中通过 `external_docs` 控制（默认全开 `true`，向后兼容所有历史研究）：

1. **`external_docs.context_sources`**（对应 `context/PIMC_UNIVERSAL_KNOWLEDGE_BASE.md` 等 `context_sources` 文件）：
   - **注入位置**：在 `Run.refresh_kb()` 切块进入本地 BM25 知识库，按相关性检索作为 `project_material` 注入 `step1.analyze`、`step1.propose` 等上下文。
   - **关闭效果**：`Run.kb` 仅保留代码文件（`source/model.py` 与 `seeds/*.py`），彻底屏蔽外部长背景文档。
2. **`external_docs.domain`**（对应 `.mars/pack/prompts/domain.md`）：
   - **注入位置**：直接填入 Step 1（问题分析、起草提案、质询、修订、评审）及 Step 2 结论判定（`decide.md`）的 `{{domain}}` 槽位。
   - **作用与关闭效果**：给“研究员与评审专家”的领域纲领与反伪创新原则；关闭后不注入任何领域引导词，完全靠目标门禁与源码自由探索。
3. **`external_docs.implement`**（对应 `.mars/pack/prompts/implement.md`）：
   - **注入位置**：直接填入 Step 2 编码 Agent（`prompts/implement.md`）的 `{{domain_rules}}` 槽位。
   - **作用与关闭效果**：给“编码工程师”的函数接口、张量形状与动态读取 `cfg` 规范；关闭后编码 Agent 仅根据源码与 `check.py` 预检反馈实现。

---

## 5. 后端 HTTP 接口全景清单（旧版 175 个 → 新版 131 个）

### 5.1 V2 工作台核心 REST `/v1` 接口（共 18 个，`mars_workbench/http/routes.py`）

所有 `/v1` 接口均由 `WorkbenchRoute` 统一包装为 `ApiEnvelope(revision, data, completeness)`，输入模型开启 `extra="forbid"`。

| 方法 | 路径 | 应用层调用 | 功能说明 |
|---|---|---|---|
| `GET` | `/v1/projects` | `queries.projects()` | 获取工作台已注册项目列表 |
| `GET` | `/v1/projects/{pid}/runs` | `queries.runs(pid)` | 获取项目下全部研究运行摘要 |
| `POST` | `/v1/projects/{pid}/runs` | `commands.start_run(...)` | 新建并启动研究（`202 Accepted`） |
| `GET` | `/v1/projects/{pid}/runs/{rid}` | `queries.summary(ref)` | 获取单次研究实时状态、审批门与停止原因 |
| `DELETE` | `/v1/projects/{pid}/runs/{rid}` | `commands.delete_run(ref)` | 删除已停止的研究记录与中间产物 |
| `GET` | `/v1/projects/{pid}/runs/{rid}/system` | `queries.system(ref)` | 系统视图：阶段流转拓扑与健康告警 |
| `GET` | `/v1/projects/{pid}/runs/{rid}/literature` | `queries.literature(ref)` | 文献视图：检索日志与已核验证据卡 |
| `GET` | `/v1/projects/{pid}/runs/{rid}/proposals` | `queries.proposals(ref)` | 提案视图：提案正文、质询答辩与评审得分 |
| `GET` | `/v1/projects/{pid}/runs/{rid}/evolution` | `queries.evolution(ref)` | 进化树视图：基线/种子/提案世代血缘、全指标对比与代码 Diff |
| `GET` | `/v1/projects/{pid}/runs/{rid}/evolution/nodes/{node_id}/visuals` | `queries.visuals(ref, node_id)` | 节点双可视化：AST DSP 硬件架构图 + 分层 MAC 占比 + 收敛曲线 |
| `GET` | `/v1/projects/{pid}/runs/{rid}/trace` | `queries.trace(ref, cursor, limit)` | 调用轨迹分页流（带增量偏移缓存） |
| `GET` | `/v1/projects/{pid}/runs/{rid}/trace/calls/{call_id}` | `queries.trace_call(ref, call_id)` | 单次调用完整 Prompt、推理过程、输出原文与上下文配额 |
| `GET` | `/v1/projects/{pid}/memory` | `queries.memory(pid)` | 项目持久化经验库总览 |
| `POST` | `/v1/projects/{pid}/memory/screen` | `queries.screen(pid, body)` | 按阶段与预算模拟经验库检索筛选 |
| `GET` | `/v1/projects/{pid}/runs/{rid}/memory-snapshot` | `queries.memory_snapshot(ref)` | 单次研究绑定的经验快照 |
| `POST` | `/v1/projects/{pid}/runs/{rid}/approvals` | `commands.approve_proposals(...)` | 提交人工审批决定（支持 `If-Match` 版本乐观锁） |
| `POST` | `/v1/projects/{pid}/runs/{rid}/interrupt` | `commands.interrupt_run(ref)` | 暂停并中断运行，保留检查点 |
| `POST` | `/v1/projects/{pid}/runs/{rid}/resume` | `commands.resume_run(ref)` | 从检查点断点恢复研究 |

### 5.2 宿主与配置服务 `/api/*` 接口分组汇总（共 113 个，`mars_app/`）

| 路由前缀 | 数量 | 所在模块 | 职责说明 |
|---|---:|---|---|
| `/api/projects` | 17 | `mars_app/main.py`, `projects.py` | 项目创建、打开、列表、归档、预检与绑定管理 |
| `/api/commands` | 10 | `mars_app/command_routes.py` | 研究指令抽屉：与主控对话、起草约定与运行中控制 |
| `/api/datasets` | 9 | `mars_app/onboarding_routes.py` | 数据集导入、探针检查、配置覆盖与约定联动 |
| `/api/runs` | 9 | `mars_app/workspace_routes.py` | 工具抽屉兼容的运行状态与产物读取 |
| `/api/sysview` | 8 | `mars_app/sysview/__init__.py` | 底层上下文快照与原始文件透视 |
| `/api/discussions` | 6 | `mars_app/command_routes.py` | 立项前多轮研讨会话 |
| `/api/materials` | 6 | `mars_app/onboarding_routes.py` | 背景资料上传、启停开关与文本提取预览 |
| `/api/project` | 6 | `mars_app/onboarding_routes.py` | 自动接入向导（onboard）与领域说明编辑 |
| `/api/reports` | 6 | `mars_app/report_routes.py`, `main.py` | Word / PPT / Excel / Markdown 报告导出 |
| `/api/charts` & `/api/figures` | 10 | `mars_app/chart_routes.py`, `workspace_routes.py` | 实验图表渲染（已移除旧 `figure_routes.py` 13 条冗余路由） |
| `/api/jobs` & `/api/job-settings` | 7 | `mars_app/job_routes.py` | 后台 Worker 进程管理与并发设置 |
| `/api/models` | 5 | `mars_app/main.py`, `models_config.py` | 模型角色配置与在线连通性体检 |
| 其他辅助路由 | 14 | `mars_app/main.py`, `workspace_routes.py` | `/api/health`, `/api/filesystem`, `/api/execution-environments`, `/api/execution-sandbox`, `/api/study-drafts` 等（已移除旧 `memory_routes.py` 31 条与 `main.py` 37 条废弃路由） |

---

## 6. 前后端工程规范性评测总结

- **新版 V2 模块（`mars_workbench` + `web/src/workbench`）达到生产级 A 档规范**：
  - **高内聚小文件**：后端 26 个模块 100% `<= 400` 行（最大 `342` 行）；前端 40 个 TS/TSX 模块平均仅 **97 行**，纯状态计算模型（`model.ts` / `layout.ts`）与视图组件解耦。
  - **严格单向边界**：`test_architecture_gates.py` 静态 AST 门禁每次自动拦截跨模块私有导入（`_private`）、子包循环依赖、缺失 `__all__` 与超长新模块。
  - **统一错误契约与高吞吐可观测性**：`ApiEnvelope` 统一响应结构 + `TraceCache` 文件偏移增量读取 + 单视图 `ErrorBoundary` 隔离，支撑 12 小时以上无人值守长跑不卡顿。
- **现存历史技术债（均继承自旧版 `mars-core` 内核，已被白名单封顶冻结）**：
  - `mars-core/mars/step2.py`（2,705 行）、`api.py`（2,212 行）、`step1.py`（1,628 行）、`llm.py`（1,394 行）属于历史大模块；
  - `mars` 与 `mars_memory` 存在历史双向导入；
  - 旧「项目设置 / 模型连接 / 研究指令」抽屉通过同源 `<iframe>`（`AppTool`）桥接复用。

---

## 7. Git 演进提交全记录（`upstream/main` → `standalone/v2`）

| 序号 | 提交哈希 | 日期 | 变更规模 | 提交说明 |
|---:|---|---|---|---|
| 45 | 本次提交 | 2026-12-25 | 核心+前端 | `feat(core,workbench)`: 外部 `.md` 文档显式注入开关、经验库防检索词诱导、Step 1 多种子感知与 Step 2 父代拓扑一致性修复 |
| 44 | `6d8ee10` | 2026-12-25 | `+28/-2` | `fix(core)`: 拒绝未知 gate `expected` 键静默回退，连续进化模式下将 AI `reverify stop` 降级为跳过复验防误停 |
| 43 | `5b6f974` | 2026-12-24 | `+263/-43` | `feat(core)`: 支持项目声明可采样种子基线（`seeds`）融入 Pareto 归档与 Step 2 演进 |
| 42 | `99a8df5` | 2026-12-24 | `+93/-6` | `fix(research)`: 对齐 alphaXiv MCP `discover_papers` 真实工具与 Markdown SSE 响应解析 |
| 41 | `b2b972a` | 2026-12-24 | `+684/-31` | `feat(research,deploy)`: 新增内网 arXiv 网页检索、PDF 完整性校验、alphaXiv 开关与 `mars.env` 代理覆盖 |
| 40 | `f3f10b3` | 2026-12-24 | `+14/-14` | `fix(core)`: 将全部辅助 LLM 步骤与空闲超时上调至 600s 适配慢思考模型 |
| 39 | `84d48e4` | 2026-12-24 | `+35/-5` | `fix(llm,pretrain)`: 取消长耗时调用 45s 首字截断，收窄 `consistency` 门禁聚焦核心结构 |
| 38 | `986f9d1` | 2026-12-24 | `+16/-0` | `fix(coder)`: 在 `PermissionPolicy._inside` 中归一化 Windows MSYS `/x/...` 路径 |
| 37 | `7554beb` | 2026-12-24 | `+14/-1` | `fix(coder)`: 在 `implement` 提示词中暴露精确 `pack_dir` 与展开后的 `build` 检查命令 |
| 36 | `d777a57` | 2026-12-24 | `+62/-23` | `fix(coder)`: 命令白名单允许安全 Shell 变量赋值（`PY=...`）与环境变量前缀 |
| 35 | `c40a40c` | 2026-12-24 | `+48/-2` | `fix(coder)`: 归一化 Windows Python 路径白名单并在 `implement` 提示词中展示沙箱白名单 |
| 34 | `f818fd3` | 2026-12-24 | `+17/-0` | `fix(workbench)`: 读取历史收敛曲线时自动重映射迁移后的 `workspace/bindings` 路径 |
| 33 | `62c3690` | 2026-12-24 | `+45/-22` | `fix(core,workbench)`: 上调 `prediction_seconds` 至 180s 并防止外层图截止时间污染晚期 `step1.judge` |
| 32 | `9e7d7d0` | 2026-12-24 | `+22/-16` | `fix(llm)`: 上调各阶段 `max_tokens` 至 65536 并在提案提示词中约束篇幅上限 |
| 31 | `fc76edd` | 2026-12-24 | `+53/-2` | `feat(core)`: 增加 `evaluation_slot` 运行时自死锁检测与静态锁审计测试 |
| 30 | `bb6d255` | 2026-12-24 | `+49/-25` | `fix(core)`: 修复 `max_parallel=1` 下 `tool.evaluate` 自死锁 |
| 29 | `f046af5` | 2026-12-24 | `+23/-0` | `docs`: 在 `AGENTS.md` 中补充精简反膨胀开发规范 |
| 28 | `73dca26` | 2026-12-24 | `+40/-37` | `fix(core,workbench)`: 上调调研、`pretrain fast_check`、摘要与重试时限 |
| 27 | `2ebc101` | 2026-12-24 | `+376/-33` | `feat(workbench)`: 新建研究表单新增可编辑目标门禁与 Tab 默认值补全 |
| 26 | `cfcbe4d` | 2026-12-24 | `+55/-28` | `fix(workbench)`: 新建研究表单暴露筛选/复验轮数、种子数与编码限时，避免 500 步默认陷阱 |
| 25 | `d295d49` | 2026-12-23 | `+41/-15` | `feat(core)`: 新增 `MARS_DISABLE_INTEGRITY_CHECK` 开发开关并放宽思考模型 token 上限 |
| 24 | `3cbed26` | 2026-12-23 | `+1330/-28` | `feat(evolution)`: 新增 DSP 硬件电路架构图、分层 MAC 对比条与收敛曲线双可视化面板 |
| 23 | `46a926e` | 2026-12-23 | `+218/-75` | `feat(workbench)`: 新建研究硬约束框支持灰色模板与 Tab 一键补全 |
| 22 | `7d098ef` | 2026-12-23 | `+306/-139` | `feat(command-bar)`: 整理研究指令界面布局并支持防追问灰色模板 Tab 补全 |
| 21 | `e11c319` | 2026-12-23 | `+985/-110` | `feat(workbench)`: 支持研究指令抽屉拖拽拉宽、持久草稿与完整研究预算控制 |
| 20 | `7416dc1` | 2026-12-23 | `+462/-118` | `feat(evolution)`: 横向提案分组进化树、进化树与代码 Diff 全屏弹窗、停止原因横幅与中文化检查项 |
| 19 | `4fd3f50` | 2026-12-21 | `+437/-130` | `perf(trace)`: 轨迹 JSONL 增量缓存 + 防重叠轮询，指标统一保留 2 位小数 |
| 18 | `15a80e4` | 2026-12-21 | `+32/-18` | `chore(llm)`: 解除局促的阶段 `max_tokens` 上限并扩大思考模型默认超时 |
| 17 | `9f91777` | 2026-12-21 | `+1/-1` | `fix(evolution)`: 路线尚无历史记录时保持提案溯源链接可点击 |
| 16 | `eb6ab43` | 2026-12-21 | `+259/-40` | `fix(evolution)`: 回退读取绑定仓 Git Diff、修复提案链接并展示预检指标与筛选错误 |
| 15 | `75bb044` | 2026-12-21 | `+76/-18` | `feat(evolution)`: 增加通用全指标对比总表（含差值与百分比） |
| 14 | `a65ca7d` | 2026-12-21 | `+996/-107` | `fix(v2)`: 轨迹详情展示 Prompt/输出/报错原文，顶栏支持删除与恢复研究，主控支持源码读取 |
| 13 | `f809fc0` | 2026-12-21 | `+1440/-12801` | `chore(standalone)`: 清理旧版 V1 废弃 UI、死接口与过时测试（净删 `-11.3k` 行） |
| 12 | `0e0ff85` | 2026-12-21 | `+619/-111` | `feat(deploy,workbench)`: 离线打包 `cl100k_base` tiktoken 缓存并新增 V2 删除研究流程 |
| 11 | `33bc6fb` | 2026-12-21 | `+3/-3` | `fix(deploy)`: 修复部署打包循环变量遮蔽归档文件名的问题 |
| 10 | `b57b5ae` | 2026-12-21 | `+63/-39` | `feat(deploy)`: 支持 `--codingagent-resources` 无 CDN 本地打包 ZCode |
| 9 | `ceb8177` | 2026-12-21 | `+63/-25` | `fix(core,deploy)`: 移除 64KiB `call_tokens` 字节悬崖并对齐 `mars_workbench` 部署测试 |
| 8 | `f6871d5` | 2026-12-21 | `+117/-30` | `fix(director,workbench)`: 收紧绘图覆盖正则、归一化工具参数并对失效运行返回 409 |
| 7 | `65ae786` | 2026-12-21 | `+647/-146` | `fix(core,workbench)`: 防止编码器重复读取被逐出输出、重放 `reasoning_content` 并优化诊断展示 |
| 6 | `5264eb3` | 2026-12-21 | `+317/-116` | `feat(core)`: 新增 `isolate_data`、`continuous_evolution`、`defer_holdout` 与 `verify_only_frontier` |
| 5 | `cd59b4e` | 2026-12-20 | `+404/-36` | `feat(workbench)`: 增加 `request_id` 错误追踪、`ViewErrorBoundary` 与健康告警诊断 |
| 4 | `637779e` | 2026-12-20 | `+359/-437` | `feat(workbench)`: 恢复实时系统全景桥接并明确本地代码证据展示 |
| 3 | `fd8e35b` | 2026-12-20 | `+4529/-2962` | `feat(workbench)`: 基于 `/v1/` API 重建 6 视图 React 工作台前端 |
| 2 | `0178637` | 2026-12-20 | `+3270/-246` | `feat(workbench)`: 新增六边形 `mars_workbench` v1 后端包、只读 `StoreReader` 与架构门禁 |
| 1 | `ac74a4a` | 2026-12-20 | `+1009/-488` | `feat(win,arch)`: 隔离 Windows 兼容层并建立 AST 静态架构门禁 |
