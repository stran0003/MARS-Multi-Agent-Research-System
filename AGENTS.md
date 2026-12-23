# MARS V2 开发与防膨胀规范（AGENTS.md）

本规范吸收并适配自 `NVlabs/nanolize` 的 `nano-coding` 精简工程理念，适用于 Antigravity、Codex 及内网编码智能体在本仓的日常迭代。

## 1. 架构红线（严禁破坏）

- `mars-app/server/mars_workbench/` 与 `mars-app/web/src/workbench/` 必须保持 100% 项目无关，禁止硬编码任何特定课题名或字段，所有改动须通过 `mars-app/tests/test_workbench_architecture.py`。
- 尊重 `mars_workbench` 既有单向分层（`domain -> ports -> application -> adapters / http`）；禁止修改 `mars-core/tests/architecture_c1d9dee.toml`。
- 仅推送至自有远程 `origin`（`standalone/v2`），禁止向 `upstream` 推送；严禁提交 `local/`、API Key、实测数据或运行日志。

## 2. 精简工程守则（Nano-Coding Discipline）

- **先定影响面再动笔**：只读需求、直接改动文件与调用点，列出受影响位置即可开改，不漫游无关目录。
- **只做明确要求范围**：禁止自作聪明添加未要求的开关、兼容垫片、预留钩子或泛化模式；旧能力被替代时同步删除废弃路径。
- **复用阶梯**：按顺序优先选用 ① 省略非必需功能 → ② 复用仓内已有代码 → ③ 标准库与现有依赖 → ④ 最少量直接代码。
- **拒绝单调用者仪式感**：在出现第二个调用方之前，不新增单调用包装类、Factory、Registry 或 DTO 适配器；优先使用普通函数、`dict`、`tuple` 或 `@dataclass(slots=True)`。
- **数据表驱动与精简抽离**：3 个以上仅数据不同的分支合并为可直接检索的字面量配置表；仅当「函数定义 + 调用 + 导入」总行数明显少于重复代码时才抽取 helper。
- **改齐、实测、立刻收手**：一次同步更新所有调用方，仅对含分支/边界/解析的新逻辑补精简测试；测试通过即停止，不做第二轮过度润色。

## 3. Windows 原生验证基线

- 后端：使用 `.venv\Scripts\python.exe -m pytest`，不依赖 WSL。
- 前端：在 `mars-app/web` 下使用本机 `npx vitest run` 与 `npm run build`。
