# 工程研究与质量决策

## 2026-12-26 · 注册和经营通知

[Brevo 事务邮件 API](https://developers.brevo.com/reference/send-transac-email) 的 201 和消息 ID 只证明服务端受理。[免费计划](https://help.brevo.com/hc/en-us/articles/208580669)每日 300 次发送，超额事务邮件可能排队。验证码可能在送达前失效。本人试收在本机另设每滚动 24 小时 12 次尝试，仍不能推断供应商剩余额度。只给[事务邮件资源](https://help.brevo.com/hc/en-us/articles/40158277171474)权限。实测仅覆盖本地 SMTP、模拟 HTTP 响应及一次性 PG17，不作为 Brevo 可达、域名认证、反滥发或生产安全验收。

## 2026-12-26 · 周报邮件的接收与重试

按 [Python 3.12 smtplib](https://docs.python.org/3.12/library/smtplib.html) 和 [RFC 5321](https://www.rfc-editor.org/rfc/rfc5321.html#section-4.2.5) 区分 DATA 前明确失败、投递后确认和结果未知。只在明确临时拒绝时自动重试。参考 [PostgreSQL 17 锁](https://www.postgresql.org/docs/17/explicit-locking.html) 处理计划变更与并发领取。参考 [OWASP 一次性凭证建议](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) 设置时效、单次使用和速率控制。仅用于通知演练，禁止把同界面收件作为外部所有权或账号恢复证明。实际工程结果见[验证记录](stage-zero.md#周报邮件与通知偏好)。

## 2026-12-26 · 经营工作流与企业基础的评估依据

- 参考 OpenAI 的[数据分析](https://help.openai.com/en/articles/8437071-data-analysis-with-chatgpt)和[项目](https://help.openai.com/en/articles/10169521-projects-in-chatgpt)说明。对照允许表格核验与熟练模板，冻结可见设置。首轮不覆盖跨周项目记忆，不能从一次性任务推出整体产品优劣。
- 参考 [NIST 分组设计](https://www.itl.nist.gov/div898/handbook/pri/section3/pri3321.htm) 与 [GOV.UK 可用性基准](https://www.gov.uk/service-manual/measuring-success/usability-benchmarking-a-website-or-whole-service)。[首轮](uat-operations.md) 平衡顺序和文件暴露，分别报告任务完成与用时。小样本存在学习效应，不能消除人员和场景的交互影响。
- [Parquet 格式](https://parquet.apache.org/docs/file-format/)和 [DuckDB 的 Parquet 读取](https://duckdb.org/docs/stable/data/parquet/overview)支持评估列式存储与过滤裁列。Parquet 是候选文件格式，DuckDB 是候选查询引擎。[PostgreSQL 扩展](https://duckdb.org/docs/stable/extensions/postgres)仅作备选对照。读取外部表不证明串联的过滤、关联、权限和聚合均在源端完成。
- 对齐 [Compose](../compose.yaml) 的 PostgreSQL 17，参考[行安全](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)、[权限](https://www.postgresql.org/docs/17/ddl-priv.html)、[执行计划](https://www.postgresql.org/docs/17/using-explain.html)与[超时设置](https://www.postgresql.org/docs/17/runtime-config-client.html)。候选查询身份不得使用超级用户、绕过行安全的角色或默认豁免的所有者。组合行策略、列授权和只读视图，检查继承权限和连接池重用。执行计划验证放在合成环境，超时不能取代扫描与费用控制。
- 以上用于约束取舍。引擎、身份源、数据仓库、服务目标和部署方式仍待评估。实施前锁定实际版本、配置与适用条款。[企业验证](uat-enterprise.md) 按档记录，参考资料不构成本项目性能、安全或合规证明。

2026-12-15 核对。AGENTS.md 定义授权与底线，本页提供决策方法。选用与问题直接相关的资料。版本变化、安全边界变化或评估失效时重查原文，记录日期、适用条件、替代方案和改变决定的证据。参考框架不构成认证。

## 本机原表扩容的复核边界

SP2 依据下文 Contrast Sets 和 CoSQL 的思路，把候选产生和原文验证分开。固定验证器，比较规则构造与离线协议，另保留旧入口。先看是否进入规划、候选引用是否正确、有效计划是否被误拒，再对照实际工具轨迹。对称的规则覆盖不能证明模型增益。真实发送前另核对所选版本的模型契约和单价。

[T1](local-tables.md) 只将原表交给隔离产品。先按用户问题选择受支持的字段和度量，计算后才由评审与独立期望比较。按源行覆盖、数值抽核、渲染、语义与决策价值分别计分。排名参照只有前十时保留其余并列，不能把多显示的并列判错或计作全量比对。异类金额先拒绝，聚合比率分母和一对多父成本守恒需独立测试。资源限制只适用于显式的隔离入口，不能用这次结果给长期上传、生产或其他域背书。

T2 复验补充。边际总量不能验证交叉筛选。新问题须保留受支持条件、复核前轮引用或拒答。独立复算核对标签和值的对应、次序和并列，同向测试须含排名反转和数量小数。金额容差不得延用到计数。实际图形、文字依据、验证过的业务问题和用户决策质量分别举证。

F2 补充。币种、量级和业务方向应分开造反例，尤其核对手动误选和分词边界。对旧版曾真实发布的错误，用同库升级验证列表、直读、同号重放及换号请求。合法对照还要验证数值不变，不以报错数代替正确率。相同文件复用回执时按独立内容统计，单查业务请求数会高估执行数。

C1 取舍。参考 [Decomposed Prompting](https://arxiv.org/abs/2210.02406) 的可组合子任务，优先比较同一输入在不同证据覆盖和来源排序下的行为。当前只用本机可检查的结构和计算，不引入外部规划器。按范围继承、无关结果保留、非法回复副作用和未回答部分分别核验。已有脚本中的编号拆分不能证明产品能独立读懂原始业务段落。

## 从风险到可检查的工程控制

| 依据 | 在本项目中的应用与限制 |
|---|---|
| [OWASP GenAI](https://genai.owasp.org/) LLM Top 10、[Agentic Apps 2026](https://genai.owasp.org/risk-maps-supported/top-10-for-agentic-apps-2026/)、[ACS](https://genai.owasp.org/resource/agent-control-standard-acs/) | 对输入、工具、身份、跨步结果及外部调用做威胁分析。测试越权、提示注入、伪造来源与资源耗尽。控制由服务端执行。 |
| [NIST AI RMF 1.0 与生成式 AI Profile 600-1](https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence)、[ISO/IEC 42001:2023](https://www.iso.org/standard/42001) | 明确风险归属、使用范围、测量与处置。新增供应商或真实数据前单独评估隐私、访问与留存，按需复核 ISO/IEC 27001 等适用要求。 |
| [ISO/IEC 25010:2023](https://www.iso.org/standard/78176.html)、[SRE](https://sre.google/workbook/implementing-slos/)、[DORA](https://dora.dev/insights/dora-metrics-history/) | 从任务质量选指标。上线前为用户路径定服务目标、时间窗与错误预算。交付趋势看变更周期和失败恢复等，不能用提交数代替质量。 |
| [Anthropic](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)、[OpenAI](https://developers.openai.com/api/docs/guides/trace-grading)、[τ-bench](https://arxiv.org/abs/2406.12045)、[LangGraph](https://docs.langchain.com/oss/python/langgraph/persistence) | 分开核对最终状态、过程与多次一致性。检查已完成步骤重放、幂等边界和外部副作用。只借鉴机制，具体 SDK 和服务可用性在接入前核实。 |

## 最小决策记录

1. 定义用户、任务、不可接受的错误、当前替代流程和候选改进。比较复用、扩展和替换的收益、复杂度、迁移风险及回退。按风险选取测试层级。
2. 评估前独立准备预期值、允许的等价路径和禁止行为。区分开发集与验收集。记录样本、重复次数、随机性、超时、失败、跳过、版本和数据边界。确定性小样本要求硬条件逐案通过，不能推断真实模型成功率。评估器也要用刻意构造的错例检验。
3. 任务完成率分母含失败和超时。成功任务成本为全部尝试投入除以合格成功数，零成功时报告未定义。报告延迟分布和样本量，吞吐量注明并发与硬件。比较同一数据、配置与任务；没有数据时明确未测。可靠性看恢复后重复副作用及状态一致性。可维护性看重复逻辑、迁移负担和变更涉及的模块。
4. 对失败区分模型、工具、数据、契约、运行时和评分器原因。保留原证据，新版本独立验证。成本、响应时间和创新性不能抵消错误结果或授权违规。真实模型、生产服务和用户体验各自独立验收。

## 产品机会与验证

[Databricks Genie](https://docs.databricks.com/gcp/en/genie-agents/monitor) 的基准问题与 [Power BI 已验证回答](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-prepare-data-ai-verified-answers) 提供两个比较维度。面向需要复核区域销售结论的分析师，尝试将问题、数据版本、工具证据和停止原因串成可复核记录。先用合成数据对比纯答案与带证据答案的核验时间、错误发现率和操作数，再衡量存储与权限成本。未经用户实验，差异化和节时均为假设。

### 2026-12-16 · 区域对比

借鉴 [FActScore](https://arxiv.org/abs/2305.14251) 的原子事实粒度，逐项核对差额、指标、方向和引用。原论文场景和本项目不同，不沿用其分数。参照 [Power BI verified answers](https://learn.microsoft.com/en-us/power-bi/create-reports/copilot-prepare-data-ai-verified-answers) 保留受控基线。参照 [LangGraph durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution) 隔离外部副作用，使用 [PostgreSQL 17 显式锁](https://www.postgresql.org/docs/17/explicit-locking.html) 管理短事务。按 [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode) 单独测试空内容和截断。结构化输出本身不能证明语义正确。若开放自由文本，需逐句标注事实、推断、建议，加入否定词、单位、方向、因果及跨修订反例和独立人工复核。

### 2026-12-16 · 诊断与解释价值

[DeepSeek JSON 指南](https://api-docs.deepseek.com/guides/json_mode)建议提供示例。v1 仅有文字约束，v2 添加 JSON 示例并由服务端关联请求身份，不要求复述长散列。该改动不代表已查明历史首错。借鉴 [ALCE](https://arxiv.org/abs/2305.14627) 分开评价流畅度、正确性和引用，结合 [FActScore](https://arxiv.org/abs/2305.14251) 逐句拆解主张。结构化字段正确无法担保同一响应中的散文正确。候选文本只进隔离评审，未经过独立逐句核验不得作为答案。

### 2026-12-16 · 探索式分析

[ReAct](https://arxiv.org/abs/2210.03629) 和 [LangGraph workflows/agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents) 启发按观测决定下一步，采用短有界循环，避免引入额外框架。参照 [Anthropic 评估指南](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) 区分最终结果与合法轨迹，[Databricks Genie](https://docs.databricks.com/aws/en/genie/set-up) 提示先明确可用业务语义。参考 [NIST 异常值检测](https://www.itl.nist.gov/div898/handbook/eda/section3/eda35h.htm) 修正 Z 分数。用历史窗口而非全样本、最低七期是本项目筛查约定，未验证统计功效。多指标搜索需要留出验证和多重比较控制。指标目录不足时先澄清。

### 语义边界与多解

[dbt 比率指标](https://docs.getdbt.com/docs/build/ratio)提供显式分子、分母和过滤口径的设计参照。仅采纳语义约束，不引入 dbt 执行依赖。[AmbiQT](https://aclanthology.org/2023.emnlp-main.436/) 关注词义和关系路径多解。本地将必须澄清的业务定义和允许多解的调查解释分开，合成中文结果不与该基准的 SQL 成绩比较。

### 口径方向和改口

借鉴 [Contrast Sets](https://aclanthology.org/2020.findings-emnlp.117/) 用尽量小的改动检查决策边界，在相同原始行上交换业务角色。参考 [CoSQL](https://aclanthology.org/D19-1204/) 的多轮跨域设定，逐轮核查更正和历史答复。这是本地受限中文合成测试，不推断通用对话能力。

### 时间方向与比例

参考 [Eurostat 的百分比变化与百分点说明](https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Glossary%3APercentage_change)。本项目比较两个比例时取百分点差，保留精确有理数直到展示。问句主语相对参照期的差与按时间先后的变化分别表示，不从四舍五入的展示值倒推判断。

本机 Python 3.12.7。对照 [Python 3.12 进程通信](https://docs.python.org/3.12/library/multiprocessing.html#multiprocessing.connection.Connection.recv_bytes) 和 [子进程超时](https://docs.python.org/3.12/library/subprocess.html#subprocess.TimeoutExpired)，将父进程读取失败与内存查询超时分别诊断。故障注入仅证明归类路径，不能追溯无底层记录的历史异常。

### 决策证据

参考 [HM Treasury Green Book 2026](https://www.gov.uk/government/publications/the-green-book--2/the-green-book-2026) 对备选方案、成本收益和不确定性的区分。项目只借用评估思路。固定分母的达标情景是描述性算术，资源投入决策还需干预可行性、成本和反事实证据。

### 目标澄清

参考 [CIGAsk](https://aclanthology.org/2026.findings-emnlp.314/) 对澄清时机与澄清内容的区分。这里仅借用问题拆分，明确分报可答时多问与确有歧义时问错。没有训练或调用模型。

### 资源约束与目标

参考 [OR-Tools 背包问题](https://developers.google.com/optimization/pack/knapsack) 对资源消耗与目标价值的区分。此处每个新增达标组只在统计组数时记一份，不能作为财务价值。最多八组，直接验证所有并列方案即可，无需新求解器。

### 资源量纲与核验

参考 [Python 3.12 Fraction](https://docs.python.org/3.12/library/fractions.html) 与 [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver)。当前规模的工时比率可用有理数与小规模子集枚举，避免浮点舍入和引入额外求解器。将来扩展约束时须验证整数缩放和最优性状态。

### 逆向资源调查

参考 [Gurobi 不可行性分析](https://docs.gurobi.com/projects/optimizer/en/current/features/infeasibility.html) 区分诊断限制与有选择的约束放宽。当前规模可逐个检查子集和剩余阻断条件，仅读取原计划，不修改原模型，也不把违反条件的并集称为最小冲突集。

### 多约束取舍

[Gurobi 多目标文档](https://docs.gurobi.com/projects/optimizer/en/current/features/multiobjective.html) 说明加权和分优先级求解各需给定权重或次序。本场景未必有此偏好，采用分量比较保留全部非支配点，并单列同一点的并列组合。初次开发预检发现并列夹具存在严格更省的组合，正式冻结前修改该夹具的共享次数上限，保留原预检失败。

### 候选与补救

参考 [Gurobi 的不可行性分析](https://docs.gurobi.com/projects/optimizer/en/current/features/infeasibility.html) 区分检查当前约束与寻找补救。先独立重算候选，保留固定条件。只有当前分配不足且允许继续测算时才需要评估增量，补救不改变原计划。

### 方案敏感性

参考 [Gurobi 多情景分析](https://docs.gurobi.com/projects/optimizer/en/current/features/multiscenario.html) 以共同基准描述情景差异。这里将单位用时和上限分开建模，保留原案，利用有理数独立判定边界。最坏情景是给定区间的条件判断，不作概率预测。

### 联合情景与解释层次

参考 [NN/g 渐进披露](https://www.nngroup.com/articles/progressive-disclosure/) 将关键结论和复核详情分开呈现。两者共用同一份已核验结果，避免简答重新计算或省略关键限制。字符数仅为紧凑程度的观察项，易用性要独立评审。

### 澄清与修订

[Task-Oriented Dialogue as Dataflow Synthesis](https://aclanthology.org/2020.tacl-1.36/) 将引用和修订明确表达为操作。这里仅借用这种区分。待确认的百分比不进入原候选，只有绑定到同一份有效证据后才能执行。论文的对话实验没有验证本项目的权限或业务正确性。

### 月报 v1 的运行边界

[FastAPI Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/) 支持响应后执行任务。本机仅用作已入库任务的派发信号，不将进程存活视为完成证明。[PostgreSQL 17 SELECT](https://www.postgresql.org/docs/17/sql-select.html#SQL-FOR-UPDATE-SHARE) 对 SKIP LOCKED 的说明适用于队列抢占，跳过锁定行产生的视图不适合当作完整业务结果。沿用原项目队列，额外收窄到本次授权任务。发布检查独立重读修订与回执。[验收](monthly-brief.md) 用进程退出、错误金额但回执一致、撤权和漏末期分别反证派发、计算、访问与回答覆盖。

## 本机离线恢复

2026-12-20 查 [NIST SP 800-63B-4 §4.2.1.1](https://pages.nist.gov/800-63-4/sp800-63b.html#savedrecoverycodes) 和 [OWASP Forgot Password](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)。采用离线随机码、限流、摘要存储、消费后替换及重新登录。邮箱未经验证，不能承担身份核验或发送通知。未实现独立通知，未声称合规。产品取舍及风险见 [AUTH-R1](auth-r1.md)。
