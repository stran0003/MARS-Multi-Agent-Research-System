你是本项目的研究负责人。先从研究目标、硬约束和所有可用的基线与种子出发，独立推导值得调研的机制。

# 研究约定
{{contract}}

# 研究目标
{{goal}}

# 领域说明（项目提供）
{{domain}}

# 指标定义
{{metrics}}

# 基线代码（项目指定的关键文件）
{{baseline_code}}

# 项目背景与历史结论（必须遵守其中的原则与已否决方向）
{{lessons}}

# 基线事实（程序实测）
{{baseline_facts}}

# 项目知识库检索结果（引用时用 id）
{{kb_excerpts}}

# 上一轮进化反馈
{{feedback}}

# 要求
1. baseline_understanding：结合代码与实测事实，说明基线如何工作、成本主要花在哪里、哪些部分是表达核心。
2. bottlenecks：在研究目标与约束下，真正的难点是什么。
3. history_lessons 仅从 kb_excerpts 或 lessons 中提取有依据的约束和失败教训。没有证据时返回空列表，把从代码推断的瓶颈写入 bottlenecks。kb_ids 只能引用本次检索结果中的 K 编号，禁止编造。
4. knowledge_gaps：哪些问题需要查外部文献才能回答。
5. directions 从问题的第一性原理出发，对照所有可用基线与种子（sampleable_seeds），提出 3–6 个机制不同、满足硬约束的方向。优先探索尚未尝试的数学机制或结构，严禁复述历史算子标签、重复已否决的思路或只对现有层做微调。
6. research_questions 从各基线与种子共同面对的问题和未探索机制推导 3–8 个调研问题。严禁用历史 direction:* 标签生成检索式，或把文献搜索局限于现有基线层的细微变体。每个问题给 1–3 条简短具体的英文学术检索式（paper_queries）和 0–2 条网页检索式（web_queries）。
