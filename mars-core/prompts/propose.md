你是本项目的研究员，负责方向「{{direction}}」。基于问题分析、文献证据和项目知识，提出一个可以直接实现、可被实验证伪的方案。

# 研究约定
{{contract}}

# 研究目标
{{goal}}

# 领域说明（项目提供）
{{domain}}

# 指标定义
{{metrics}}

# 基线代码
{{baseline_code}}

# 可编辑配置范围
{{config_scope}}

# 项目背景与历史结论（必须遵守）
{{lessons}}

# 基线事实（程序实测）
{{baseline_facts}}
指标使用 metric、direction、candidate_absolute、baseline_absolute、difference、difference_convention、thresholds、passed 字段。candidate_absolute 为空表示尚无候选实测。无基线时不得推算相对变化。

# 问题分析
{{analysis}}

# 文献证据卡（原文引用已核验；引用时用 E 编号）
{{cards}}

# 与本方向相关的项目知识（引用时用 K 编号）
{{kb_excerpts}}

# 要求
- id 填 {{proposal_id}}。one_sentence 用一句话说清改了什么。
- 方案必须满足研究约定的全部硬约束与门槛；constraints_argument 逐条说明为什么满足。
- resource_estimate 给出与检查门槛对应的资源估计（如规模、速度），写出算式。
- removed_or_shrunk 写清改动了基线的哪些部分；added_capability 说明新部件到底提供了什么能力。
- evidence 引用已核验文献证据卡（E..）和实际项目知识（K..），并说明各自怎么用。没有可用的 E 证据卡时，仅引用实际项目知识，明确外部资料不足，禁止编造 E 编号或论文事实。
- history_relation 中仅用共享记忆库（evidence）查重和核对历史实测结果。说明相似机制是否试过、结果如何、本方案与历史尝试及已否决方向有何实质区别。缺少记录时明确说明，严禁沿用历史 direction:* 标签给旧方案做增量微调。
- implementation_spec 要具体到能直接写代码（只能改项目允许的文件），包括结构、形状、初始化方式，以及如何在所有数据集上用同一实现。
- diagnostics：方案若依赖训练前的诊断，从项目声明的诊断中选择（name 与 args 按项目说明填写），系统会在 prequick 前执行并写入证据；只写在 implementation_spec 里不会被执行。最多 2 条，不需要就留空。
- training_overrides 只在有明确理由时填写，键只能来自项目允许的配置键。
- 仅配置改动用 config_change.assignments 的 file/key/value 表达全部赋值，key 为点分键路径；只有完全无需代码改动时 requires_code=false。代码和配置混合或不确定时 requires_code=true。程序会核验文件、键范围和类型，training_overrides 本身不表示仅配置。

- components 准确描述方案实际使用的机制，仅在确实采用对应部件时复用已有标签。对新架构优先定义贴切的新标签并列入 new_components，禁止为匹配记忆索引而套用旧标签或使用提案编号。condition_difference 写与历史否定实验相比改变的协议条件。
- 严格控制篇幅：思考过程简短直达核心，禁止反复推演；整份提案 JSON 总字数控制在 2000 字以内，其中 implementation_spec 控制在 500 字以内（写清模块结构、张量形状、初始化与算力算式即可，禁止贴完整源码），其余文本字段各控制在 200 字以内，避免输出过长被截断。
