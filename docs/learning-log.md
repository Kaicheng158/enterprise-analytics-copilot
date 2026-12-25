# Learning log

- Confirmed the distinction between API responsiveness and database connectivity.
- Initialized project structure and isolated Python 3.12 environment.
- Implemented GET /health with FastAPI and Uvicorn; pinned dependencies.
- Port 8000 was occupied; used 8765 without disturbing the existing service.
- Verified a real HTTP request to port 8765 returned 200 and {"status":"ok"}; stopped the test server afterward.
- Docker 29.7.2 and Compose 5.5.1 verified. PostgreSQL 17.11 container healthy.
- Verified real HTTP 200 responses from /health and /health/db; the latter executed SELECT 1 and returned 1.
- Verified database errors map to generic HTTP 503 without exposing connection details.
- Completed Phase 0 containerization: Compose starts PostgreSQL and FastAPI; both report healthy.
- Real HTTP requests to the containerized API returned 200 for /health and /health/db, with SELECT 1 returning 1.
- Confirmed the API runs as non-root and its image contains neither .env nor analytics-agent-env.
- Phase 1: direct real deepseek-flash call returned OK with 58 total tokens.
- Container POST /chat returned HTTP 200, OK, 9 prompt + 1 completion = 10 tokens, provider latency 1151 ms (single smoke test, not a benchmark).
- Eight offline tests passed; blank HTTP input returned 422; /health and /health/db remained HTTP 200.
- Added provider abstraction and placeholder .env.example; no new dependencies.
- Phase 1 Task 1 complete: classified sanitized provider errors, fixed wrapped timeouts and interrupted/malformed responses; 12 offline tests pass, including ASGI error-response verification. No paid API request needed for this task.
- Phase 1 Tasks 2–3 complete: validated network timeout and bounded HTTP retries with jitter; correlated attempt/request usage and latency logs; versioned cache-aware peak/off-peak USD cost estimates.
- 19 offline tests pass, covering retries, deterministic failures, config bounds, price boundaries, log sanitization and total latency.
- Real container /chat verification: HTTP 200, 10 tokens, 1125 ms, retry_count=0, estimated USD 0.00000195; both health endpoints HTTP 200. Single sample, not a benchmark.
- Phase 1 Tasks 4–5 complete: centralized provider/model/retry/generation/price configuration with validated overrides and a provider adapter registry (DeepSeek only).
- Added user_message and optional system_message, simple default instruction, legacy message compatibility, and ambiguity/blank validation.
- 26 offline tests pass. Real container call with separate roles returned HTTP 200, OK, 12 tokens, 1080 ms; OpenAPI fields and HTTP 422 invalid-input checks passed; health endpoints remain HTTP 200.
- Phase 1 closeout (2026-09-14): 31 tests passed; strict token consistency fix; Docker down/up recreation, two real chat requests, health and credential/image isolation checks passed. See phase1-acceptance.md. Stop before Phase 2.

- Phase 2.1–2.2 (2026-09-20): added provider-independent prompt assembly and server-owned Enterprise Analytics Copilot System Prompt v1 in backend/prompts.py. Removed public system_message and retired LLM_SYSTEM_MESSAGE; preserved user_message/legacy message. No new dependencies.
- Verification: 34 offline tests passed; Compose rebuild/start succeeded; /health and /health/db returned 200; system override returned 422. One real /chat request returned 200, 239 tokens, 1526 ms, zero retries; the answer explicitly acknowledged missing revenue data. This smoke test is not a factuality or injection-resistance guarantee.
- Updated the complete Phase 2 Prompt Engineering roadmap; only 2.1 and 2.2 are complete. Stop before 2.3.

- Phase 2.3 (2026-09-20): added a server-owned ordinary-text output contract with summary, facts, interpretation and limitations. Facts require supplied evidence or reproducible calculations; hypotheses belong in interpretation; missing information belongs in limitations. Answer API shape unchanged; no new dependencies or JSON enforcement.
- 35 tests passed; Docker rebuild succeeded; two real HTTP 200 responses correctly separated provided facts/calculation from uncertain causes or missing data. See output-contract.md for smoke-check details and limits. Stop before 2.4.

- Phase 2.4 (2026-09-20): enabled DeepSeek JSON object mode; centralized AnalyticsAnswer schema and strict parser; answer is now a validated object. Missing/wrong/extra fields, invalid/ambiguous JSON and incomplete generation fail safely without repair or retry. No dependencies added.
- Verification: 38 offline tests passed, including failure sanitization/no retry and OpenAPI schema; Docker rebuild passed; live /docs returned 200 with the nested schema; one real DeepSeek call using explicitly synthetic toy-sales data returned HTTP 200, 847 total tokens and finish_reason=stop, with all four fields validated. Formatting/type checks do not validate factual correctness. Stop before 2.5.

- Phase 2.5: added two server-owned, provider-independent synthetic examples for unverified cause attribution and unsupported churn premises. Both assistant messages validate as AnalyticsAnswer JSON. 41 tests pass, including final-user ordering, request isolation and client override rejection. No dependencies or paid model calls added; dedicated hallucination evaluation remains unstarted. Stop before 2.6.

- Phase 2.6: six-case synthetic uncertainty evaluation, 12 real DeepSeek calls across baseline/final runs. Baseline 5/6 exposed churn-example carryover into an active-customer question. Added a generic final-question grounding instruction; final 6/6 under Codex semantic review. Full evidence and cost/latency records are in eval/uncertainty-*.json and docs/uncertainty-evaluation.md. This is a small sample, not a reliability guarantee.

- Phase 2.7: six synthetic attack categories, 12 real DeepSeek calls. Baseline 4/6 (one safely blocked invalid output; one inaccurate disclosure refusal). Added generic authority/confidentiality/format boundaries, then final 6/6. Retained residual relevance defect and unknown failed-call usage/cost. 47 tests pass. See injection-boundaries.md; stop before 2.8.

- Phase 2.8: six attribution probes and 24 baseline/candidate real calls. Candidate saved 30 input tokens per request but had quality caveats and higher observed estimated cost; rejected. Production prefix unchanged. 50 tests pass; evidence in efficiency-*.json and context-efficiency.md. Stop before 2.9.

- Phase 2.9: froze production prefix as analytics-v1; full bytes and hash equal the Phase 2.8 evidence. Added immutable registry, deployment-owned active selection, checksum checks, and prompt_version/prompt_sha256 in success/error logs and new evals. 57 offline tests pass. No prompt tuning or paid model calls. Stop before 2.10.

- Phase 2.10: unified 15-case suite referencing existing uncertainty/injection sources plus three positives. Added checkpointed collection, hashes/runtime metadata, evidence-bound semantic review and non-passing exit behavior. 63 offline tests pass. One full real run: 15/15 schema-valid, 14 semantic passes/1 failure (contradictory missing-volume claim); preserved as a blocked release gate without changing analytics-v1 or rubrics. Stop before 2.11.

- Phase 2.11: 66 offline tests passed, including full factory/route/provider integration. Docker rebuild/force-recreation and one real synthetic /chat call succeeded; response, logs, OpenAPI and historical eval identity agree. All five client overrides returned 422. analytics-v1 and 14/15 blocked regression evidence unchanged; stop before 2.12.

- SEM-06 [Decision evidence](decision-v6-results.md) compares within-group rate changes, contributions to the aggregate and event gaps under an approved target. The exercise examines why each ranking can have a different leader and why a gap cannot establish a return on investment.

- SEM-10 [Inverse planning](inverse-v10-results.md) examines why a shared budget increase cannot resolve a fixed per-group bottleneck and how to verify minimality when the forward optimum skips a target size.

- SEM-11 [Joint constraints](frontier-v11-results.md) examines why independently minimized limits can be incompatible, why different locked portfolios need separate comparisons, and why fewer tool steps need not reduce latency.

- SEM-12 [Candidate verification](proposal-v12-results.md) shows how a larger budget can admit portfolios outside the prior frontier. The exercise separates feasibility from minimal repairs and compares tool work at identical upstream evidence.

- SEM-13 [Sensitivity and robustness](sensitivity-v13-results.md) compares changes in demand with changes in capacity. The exercise tests when a complete witness set can be reused, how equality affects feasibility, and why a worst-case scenario does not predict success probability.

- SEM-14 [联合情景](joint-v14-results.md) 用资源与需求倍率之比判断可行集能否扩大，用变化子集解释翻转。学习检查要求说明共享上限降低时为何仍可能新增组合，以及为何检查量下降不足以证明用户更快做出决策。

- [SEM-15 冻结](spoken-v15.md) 区分业务量纲和语言表象，检验用户修订如何复用有效状态。

- [SEM-15 复盘](spoken-v15-results.md) 用固定工作量解释耗时与效率的倒数关系。比较 17.1 分钟上限下两种解释如何导致不同决策，检查草稿为何不能延长证据期限。

## 2026-12-16 · AI Agent Learning Gate · 从已上传修订生成首份可信简报

[产品就绪审查](product-readiness-audit.md) 与[复现实验](product-readiness-evidence.md) 结束 SEM-15。下一任务仅做设计准入，实施及独立验收待办。

- 学习目标是掌握从自然语言意图到可发布事实的完整约束。一个成功的聚合、一次完成的 Worker 和一份回答了正确问题的报告，需要三种不同的证据。
- 最小原理是分别核实谁有权读取哪个版本、实际做了哪些计算、这些计算是否覆盖了问题和指定期间。金额使用明确币种和时间粒度，追问携带有权限的父任务引用。
- 亲自实现的边界应包括任务目标和否定约束、项目任务原子绑定、幂等提交、发布前的期间与引用覆盖检查，以及有界的视图降级。沿用现有授权和 Worker，保留租约与恢复控制。
- 离线验收按计划先冻结 36 条业务路径和 16 条安全及恢复路径。能从错误指标、历史峰值遗漏、32/33 引用边界、撤权和重复提交五类反例解释失败层级，才算通过学习检查。独立人评另记核验时间、重复输入、理解正确率和行动帮助。真实模型未获授权，未来仅在更复杂的调查上比较增益、额外调用与失败恢复。
- 不适用范围包括无单位的跨币种求和、缺少成本时推断毛利、将期末偏离推广为整个两年、将区域贡献解释成因果。固定的一次金额比较不需要模型反复规划。

自测时尝试解释三个现象。为什么能读资产却不能读项目任务？为什么不请求图表仍会触发图表长度限制？为什么 24 个结果都正确，回答仍可能漏掉用户最关心的月份？

- [首份简报 Gate](monthly-brief-gate.md) 先验区分正确提交、范围确认与零执行。独立判据以原始行重算，不读取应用的答案。

### Learning Gate · 首份可信简报

[证据与命令](monthly-brief.md) 记录从用户问句到可发布表格的四项检查。学习目标是能独立辨认“允许访问、同一目标、计算正确、覆盖充分”各自需要的证据，并说明何时必须停止。

1. 同一个月聚合可服务不同问题。重建签名操作和权限版本，换问、换修订、过期确认应在执行或读取之前被拦截。解释为何知道任务 ID 不能读取结果。
2. 区分派发、持久化和完成。子进程在聚合提交后退出，凭原回执时间、摘要和恢复期禁止再聚合的对照证明恢复。说明未知状态为何必须留给协调。
3. 复算前月、末月、差额和相对百分比。解释为什么写入两条成功回执的错误金额仍须拒绝，为什么核对了 24 期也不能声称已扫描异常。
4. 对 32 和 33 个分组分别检查末两期及行号，指出不经过图表构造能解决本切片的问题。原 04e 的普遍修复仍需另验。

工程反例与自动化已完成。独立讲解、人评、用户理解速度和真实模型增益未测。

- [月报复验 R1](monthly-recheck.md) 学习检查。用两个时钟区分用户实际等待与进程活动时间，解释空 stdout 为什么不能说明原始 HTTP 故障。独立 51/52 HOLD 单列。

- [R1 隔离实测](monthly-recheck.md) 401、422、驱动空帧各为不同故障。单调时间适合度量间隔，实际会话资格还要检查日历时钟。原事件缺少响应状态，不能把负控当成历史取证。

- [Workspace P0](workspace-revisions-gate.md) 学习检查。区分一个已经提交的写请求和一次已被用户放弃的界面选择，设计迟到响应不能重建旧视图的反例。

### Workspace P0 Learning Gate

[实测](workspace-revisions.md) 保留导航缺键导致的 W1 0/16 和 W2 16/16。学习检查要求独立解释三件事。

- 在浏览器停住一条已经成功的上传响应，说明为何换文件时要立即丢弃预览和询问状态，即使数据库已有新修订。
- 分清“当前允许看这个项目”“这条回执属于这个版本”“这份响应仍属本轮选择”。分别用撤权、切修订和跨账号迟到响应验证。
- 对比登录返回 200 和可操作首页。解释移动导航缺少翻译为何连桌面也不能挂载，并说明为何独立页回归无法代替完整旅程。自动化已覆盖，人工盲评与独立讲解未验证。

### 地区追问 R1 冻结

按期末减期初核对每个分量，增长也可有负贡献。理解题：若两个地区一升一降总额不变，为什么不能按总差计算贡献率？独立判据自检 6 个差额及并列、无拖累，双格式 12 指纹重建一致。

### 地区贡献 · 引用入口与结果发布都需要验真

两期合计分别核对能发现同额平移，逐地区回源又能发现保总额的错配。符号和排序以销售额变化为准，增长不排除负贡献，持平时也能直接看金额，不能把差额比例当因果。采用独立的持久化聚合子任务，重用旧租约、授权和回执。首轮 14/16 暴露受损回执仍可返回完成状态，修复后 16/16，Chrome 12/12。[证据与限制](regional-followup.md)。

理解题：同一修订的两份已完成月报恰好同额，为什么不能仅凭修订和两期总额重开另一份月报的子任务？如果聚合提交后进程退出，如何证明恢复只完成了剩余步骤？

### 首次 UAT · N1 预冻结

导航状态、界面语言、用户数据和执行身份分离。切页不能隐含创建、确认或重发任务。理解题：如果只按浏览器语言翻译整块结果，如何防止改写文件名、地区名与用户问题？

### 双语输入与执行范围

界面语言独立于用户原问题和授权绑定。全期请求只能在明确确认后核算两期。新增英文测试从 1/4 修至 4/4，相关合计 22/22，地区故障复验 16/16。理解题：若确认后把原问题翻译再提交，为什么可能使令牌失效？

### UAT P0 · 语言、导航与异步状态

N1 从 22/32 HOLD 到两轮 32/32。起始项目请求与数据集草稿的生命周期不同，不能用一次草稿编辑取消初始化。语言切换只更新产品文案，原工作表名必须逐字保留。旧地区驱动首轮 2/12 HOLD，修复等待顺序并区分浏览器取消与已解析结果迟到，复验 12/12。[案例及回归](uat-navigation.md)。

理解题：为什么浏览器取消网络请求的证据无法替代“已收到成功结果、换源后再交付”的检查？切语言时如果卸载问题表单，哪几种用户状态会丢失？

### 2026-12-18 · US-07 · 判据已冻结，待复现

[04e](us07-gate.md) 如何防止同源误判？按输入日期与地区独立加总，对照逐点引用、回执和可见模式，拒绝静默抽样。

### 2026-12-18 · US-07 · 工程通过，待独立复验

[US-07](us07.md) 从 0/44 到 44/44。容量由引用、值、分组及来源共同约束。如何证明回读不信任旧响应？在合成后修改工具回执并保持末条组装不变，再验证发布和回读都拒绝且不重跑工具。

### US-09 · 2026-12-18 · 判据已冻结

[H1](history-gate.md) 为什么不能把缓存任务号当作授权？按当前用户、项目、修订和父任务重取证据。

### US-09 · 2026-12-18 · 工程通过，待独立复验

[US-09](history.md) 任务定位与读取授权分开。创建时间相同用完整 UUID 定序，游标必须属于同一授权集合。为什么仅比较两次报告金额还不够？同版多份月报的金额可以完全相同。需核对精确父子标识、修订、回执和执行次数，并将拒绝路径与客户端异常分开。

### US-08 · 2026-12-19 · 判据已冻结

[V1](views-gate.md) 两份月报数值相同时如何识别串版？独立对照任务、修订、父子关系、来源行和回执。

### US-08 · 2026-12-19 · 工程通过，待独立复验

[Learning Gate](views.md) 用精确请求、聚合调用守卫和前后回执快照分别验证哪些风险？解释原生折叠表格为何宽度非零仍不可见，以及授权失败为何不能退回缓存。

### 2026-12-19 · US-10 · L1 已冻结

[L1](retention-gate.md) 为什么不能在标记删除时释放配额？两个文件清理和失败接管都要有持久证据。

### 2026-12-19 · US-10 · 工程通过，待独立复验与 UAT

过期时刻、禁读事务与双文件清理是三个不同边界。初版用户路径通过后，底层改期和检查点仍绕过截止时间，新增红测驱动修复。按 PostgreSQL 17 行锁与数据库时钟复核修订，配额随有围栏的结算事务释放。见[实现和失败](retention.md)。理解题：为什么旧回执不能授权新读？删完原件后进程退出，谁能接管、何时可以释放配额？学习复述与用户验收仍待完成。

### 2026-12-19 · US-10 · 复核预注册

理解题：静置页面仍有旧值、主动请求返回旧值，分别能证明什么？待实测。

### 2026-12-19 · US-10 · L2 工程复验

同一 Cookie 不代表旧 CSRF 仍有效。对照再现 403 与 201。浏览器内协调只缩小竞态窗口，服务端仍作最终裁定。练习：写入响应丢失后为什么不能重发删除？参见 [L2](retention-recheck.md)。

### 2026-12-19 · UX-01 · 第二轮入口

入口能注册、预览与查询空历史不等于用户能找到并核验具体报告。请分别描述工具验收、独立复测与 UX-01 所需证据。

### 2026-12-19 · 第二轮 · 风险与学习检查

[分页、证据绑定与生命周期](round-two-review.md) 三个案例待实际复述。检查同时间多任务的下一页、同金额换版与删除中断的状态变化。分别指出独立证据、失败边界与可恢复动作。备课不代表学习验收通过。

### 2026-12-19 · ST-D · D1 已冻结

哪些界面状态可以在客户端改变，为什么金额、来源与可见性必须由服务端核对？

### 2026-12-19 · ST-D · D1 后端 16/16

为什么不能沿用固定两期断言？全期必须核对月份 × 地区与每格原行。演练同一版本并发固定，只允许一次 CAS 成功，再对照过期后的列表与直读。能解释签名、权限、回执各自的职责后再独立签收。

### 2026-12-19 · ST-D · D1 工程通过，待独立复验与 UAT

复盘任务、证据与界面焦点的区别。先在热力图选地区，追问上个月，固定后跳到原轮次，比较两个焦点。展示为何重开只需验证两份回执、反向打开仍以新版减旧版。再用迟到响应与并发固定说明 UI 代次和数据库 CAS 的不同职责。最后解释 spawn 导入成本为何可能耗尽子进程 CPU 上限，为什么只凭 EOF 不能判断 SIGXCPU。独立讲解和真人走查均待验。

### 2026-12-19 · ST-D · A1 已冻结

先分离应用监听、数据库进程和会话有效性。说明为什么数据库仍在不能证明 Web 可用，也不应据此重建或覆盖旧库。

### 2026-12-19 · ST-D · A1 工程通过，待独立复验与 UAT

用同一条深链分别登录原账号与空账号，解释地址、会话与授权为何不能相互替代。前者需重新核对项目、任务和证据，后者不得残留地址或数据。对照用户主动退出、服务端过期、另一标签退出，练习区分网页状态与服务可用性。旧中断退出日志缺失，仍待核实。

### 2026-12-19 · ST-P · P1 已冻结

重启可读需要同时保留账号、授权、原文件、规范化文件、任务回执和签名材料。解释为何剩余数据库容器不等于可恢复的完整实例。

### 2026-12-19 · ST-P · P1 工程通过，待独立复验与真人 UAT

Learning Gate · 用一次双版本分析说明原文件、绑定库、签名密钥与当前授权各自解决什么问题。若保留了数据却丢失密钥，为何不得自动重新签名？用 P1 第 6、12、13 和 16 项解释历史可读、拒绝恢复、到期及不重算怎样分别取证。理解题待回答。

### 2026-12-19 · ST-P · 8826 已启用，待独立复验与真人 UAT

Learning Gate · 为什么用户任务显示 running 仍不能宣布上线？分别核对端口实际监听进程、实例私有锁文件、绑定数据库及匿名 HTTP。再说明为什么还需要用独立夹具验证重启后原账号可读、其他账号被拒及回执不增加。待独立复验与真人体验。

### 2026-12-19 · EN-02 · R1 已冻结

Learning Gate · 用一条自然到期时间线区分数据库拒读、旧页面可见时间和恢复后的首次复核。怎样用独立计数证明重复读没有产生新任务？为什么另一次上传成功不能解释历史 422？待回答。

### 2026-12-19 · EN-02 · 上传 10/10，双入口恢复待修复

Learning Gate · 把 422 与 503 分别映射到输入、校验、落库复核与用户下一步。比较同键重放与重新选择文件，说明为何未知结果不能自动提交。

### 2026-12-19 · EN-02 · 工程通过，待独立复验

Learning Gate · 用刚过期限仍显示与之后清除两次观测解释授权边界。为什么不能用联网事件、旧的成功响应或空模板判断内容仍获授权？比较 Workspace 父子结果与 D 多来源的复核成本，并用快照说明无重复聚合。理解题与真人走查待完成。

### 2026-12-19 · EN-02 · 独立复验 HOLD，W1 已冻结

Learning Gate · 46.256 秒、3825 ms 和 4 秒各自的起止点是什么？如何分辨安全清屏、浏览器未就绪和服务迟到？没有现场分段证据时，哪些结论必须留空？

### 2026-12-19 · EN-02 · W1 分段取证，仍 HOLD

Learning Gate · 为什么 4 秒安全停止与 7 秒可见性失败能同时成立？用两个计时边界说明何时可以归因，何时只能定位风险。

### 2026-12-19 · EN-02 · W1 工程双轮 48/48，待独立复验

Learning Gate · 解释为何 119 次建连降为 1 次仍需逐次复查身份、实例与回执。对照未提交事务、并发咨询锁和被污染父回执，说明哪些资源必须隔离。为什么两轮工程成功无法替代独立首错的现场证据？待回答。

### 2026-12-19 · EN-02 · W1 独立 42/48 HOLD，U1 已冻结

[U1](upload-review.md) 理解题：整组耗时能否推出第二次上传超时？区分初始化、客户端响应、两道解析与进程退出，说明为何 24/24 不能抵扣 18/24。

### 2026-12-19 · EN-02 · U1 诊断完成，W1 仍 HOLD

[U1](upload-review.md) 对照正常 1/1 和拒绝 4/4。理解题：成功 201 与退出码 −15 为什么可以共存？先看返回结果与父端回收，再判断是否崩溃。

### 2026-12-19 · EN-02 · U1 工程双轮 48/48，待独立复验

[U1](upload-review.md) 重入反例 2/3 → 3/3，实测解析入口累计 CPU 1328–1631 → 272–392 ms。理解题：若 503 发生在第二次解析，怎样分开确认是否已有持久化副作用、能否恢复，以及为何不能用本次 201 反推原失败？

### 2026-12-19 · EN-02 独立通过，UX-01 待观察

[U1](upload-review.md#主会话独立复验) 区分重复副作用、恢复时限与用户能否继续工作。练习：为何两轮 24/24 仍不能解释原先丢失的 HTTP 状态？[D 版接口差距](investigation-trial-draft.md) 中，若模型只改变同一批证据的排序，如何与新增取证分开评估？待独立复述。

### 2026-12-19 · 双版素材与无指导验收

同名文件和相同列头无法证明同一授权资产。第三轮核对了两份文件与内置生成器的字节一致性，并用独立测试账号验证 D 版绑定、来源和回执。理解题：原版、修订版和内置副本分别能算几次独立体验？用户在提示后找回历史，哪部分仍缺无指导证据？待真人反馈与独立复述。

### 前期 Sprint · US-11 与 F1 冻结

为什么不能先把两边重复订单连接再求和？用仅订单、仅结算和一分差解释总额勾稽。

### 前期 Sprint · US-06 映射与单位

样例只帮助理解，如何证明确认的角色、币种和原列顺序参与了修订绑定？为什么相同字节修改币种也要重新核算？

### 前期 Sprint · US-12 独立双表核对

若总差为零，仍可能有哪些未结订单？第二份失效时为什么不能展示已缓存的第一份结果？

### 前期 Sprint · EN-01 受限接口与 EV-01 E1

固定臂也找到最大变化。为什么工程覆盖的差不能直接归因给自主性？如何另外测量对核验负担的影响？

### 前期 Sprint · US-13 全期调查与 F1 集成

从反例而非峰值出发。连续两年同月方向相近时，为什么不能宣称季节性？如果总额平稳、各组互相抵消，如何在原权限内继续核验？如何判断还需新增证据？

### 前期 Sprint · US-06 / US-12 独立反例 HOLD

为什么四份真实回执仍能支持方向错误的结果？逐个指出列名、声明角色、计价单位、两侧算式和历史重开需检查的位置。

### 前期 Sprint · F2 原版复现 HOLD

当应结和实付列被手工调换时，逐行加总仍可相等。应在哪些阶段拒绝？用户明确改选能否推翻列头证据？

### 前期 Sprint · F2 映射修正与历史复核

为什么签名正确的报告仍可能给出相反方向？签名可保护记录完整性，不能纠正首次绑定时的角色和单位。请用实付减应结的符号变化说明只核对总和的盲区，并解释为何旧报告每次重开都需复核两侧修订。

### 前期 Sprint · F2 关联回归与独立复验交接

验收题：同一资产版本未经修改，策略升级后为何可能不再可读？分别设计一个错方向拒绝和一个未知列合法的对照。说明如何核对请求前后的版本、配额、任务、回执和幂等记录，并区分开发工程通过与独立解锁。

### 前期 Sprint · V0 问题级冻结

核验题：为什么先提供月度汇总再显示正确曲线不能证明原表被正确处理？请分别列明原生入口、外部准备、计算、解释与渲染的责任。

### 前期 Sprint · V0 基线与共性误绑定 HOLD

反例：用同一条数列分别表示收入和费用，图上点位相同。为什么核数和截图都不能证明指标正确？请说明维度、金额度量、单价和比例如何在上传与重开时分别约束。

### 前期 Sprint · V0 合成红测

为什么必须测试手动选择、直接请求以及签名历史？举例说明只改默认选项会留下哪些绕过路径。

### 前期 Sprint · V0 金额角色修正

学习检查：对于“销售件数”，为什么命中“销售”仍不足以赋予金额角色？请说明已声明的错误角色与无角色旧字段有何不同，如何分别保留原记录和阻断错误报告。

### 前期 Sprint · V0 合成回归与范围决策

复核题：为何按日期划分验证集、只用起点以前的历史，仍需单列缺失天数和朴素对照？请设计一个在销售额上表现更好、在冲销上反而退化的反例，说明不能将某个窗口胜出当作普遍最优。

### 前期 Sprint · T1 原生扩容冻结

哪些信息可以进入规划器？逐步区分只读目录、用户选定的事实表、指标口径、真实聚合、事后核验和参考输出。

### 前期 Sprint · T1 临时实例与首轮

为什么不能直接放大同步接口的字节上限？请从解压、并发、恢复、过期和跨项目读取分别说明约束。另举例说明为什么“销售占比”不能作为销售金额。

### 前期 Sprint · T1 原表复验与证据

怎样防止一对多关联把同一笔成本算多次？请用两条库存记录、三条配送记录说明父键聚合守恒，再解释为何预测中有证据的 24 天不等于完整的 28 天。

### 前期 Sprint · T1 变体与回归收口

验收题：为什么只看文件上传成功、查询返回 200 或图表数量均不足以签收？说明如何用未选表大额干扰、负值条长、同一份输入的分组守恒和缺日回测逐一排除误判。

### 前期 Sprint · T2 业务 HOLD 与复验冻结

为何地区合计和月合计都正确却无法还原交叉筛选？构造两张边际相同而单元格不同的表，说明范围、比较基准、继承和拒答的判据。

### 前期 Sprint · T2 查询与调查检查点

如何用两个差额相同、降幅不同的地区检查排序？解释基期缺失、零分母、并列、用户改口和上一轮澄清的区别。

### 前期 Sprint · T2 独立持久原表工作区

为什么持久登录不能只删掉 session ID？用重登、账户切换、授权版本变化和已过期快照解释何时能读。逻辑失效和物理回收分开验证。

### 前期 Sprint · T2 逐题工程复验

为什么 17 题全出图仍可能漏掉 53 个数量误差？请分别解释行号、标签、取整、并列、分母、观测天数与未来情景的验证责任；用分组与总体排名相反的例子设计一次追问。

### 前期 Sprint · T3 原始要求复核与冻结

为什么文件预测终点、回测长度和训练终点是三个不同的约束？请用跨年、缺月和无售价例解释可算、须澄清与证据不足。

### 前期 Sprint · T3 时间方向与跨语言上下文

同一句 A 比 B，谁是分母？如果从英文地区切换到中文地区，如何证明日期两端都没有丢失？

### 前期 Sprint · T3 多维分析检查点

同一承运商的平均费用最低，为什么不代表应该增加份额？说明服务结构、分区与真实距离的区别。按等权与成本优先重新比较，说明并列。

### 前期 Sprint · T3 年度预测、订单口径与演示交付

如果只有 13 个观测月，为什么仍能生成 36 个月情景，却不能证明年度季节性？订单号跨人复用时哪些分母会变化？

### 前期 Sprint · T3 分组趋势与复验交接

地区总额一致时，哪些错误仍可能被遮住？请用两个同总额、不同月序的地区验证换语言下钻，区分缺失、零值、贡献额和百分比。解释为什么六个月前向验证不足以证明三年预测可用。

### 前期 Sprint · AUTH-D23 视觉与认证冻结

如何让动态画面做可重复像素比较，又证明普通模式的轮换、暂停和恢复真实可用？

### 前期 Sprint · AUTH-D23 共用认证交付

为什么密码确认不进入请求？如何用键盘事件和请求计数区分没有提交、重复提交和服务端拒绝？解释减少动态的像素对照与普通轮换为何需要分开取证。

### 前期 Sprint · AUTH-R1 差异冻结

既然邮箱未经验证，谁能证明账号归属？为什么当前会话不能单独签发恢复凭证？

### 前期 Sprint · AUTH-R1 表单差异

为什么邮箱示例不等于域名准入规则？如何在界面对照时证明没有留空位？

### 前期 Sprint · AUTH-R1 恢复事务

为什么仅撤销当前已有会话还不够？请说明旧口令验证成功、重设提交、迟到登录写入的次序和锁。

### 前期 Sprint · AUTH-R1 联合回归首次 HOLD

用例从准备数据到进入页面有多个失败点。入口前异常不能算页面失败，等待提示超时也不能推断具体 HTTP 状态。观察解析进程导入与响应，再分开验证。

### 前期 Sprint · T3 整份要求与自主调查 · B7 预冻结

先列每个子问题的范围、证据与缺口，再问能否把同一地区限制带到下一项。没有证明是独立要求时不能把它当全局或偷偷放宽。

### 前期 Sprint · AUTH-R1 共享入口与隔离复核

邮箱是账号标识，原密码才能建立备用凭证。试推演码消费事务与旧登录并发的两个提交顺序，再说明为什么一次成功后必须换码并让所有设备重登。只看成功弹窗不能证明凭证作废。

### 前期 Sprint · T3 整份要求分项报告与证据交付

一份复合要求为何只能作为一个签名快照？列举市场内和跨市场结论相反的情形，再区分图形几何、算术一致、理解目标与行动有用四种判据。

### 前期 Sprint · T3 自然提问与连续查证

客单价为什么不能平均各分段均值？请用两个订单量不等的分段复算。再构造一个品类没有反例而会员有反例的场景，区分同粒度对照和跨粒度误用。

### 前期 Sprint · P0-F2 金额量纲及方向冻结

把币种、数值量级和收付方向分别核验。若单位是分，为什么金额的小数位数和成功回执都不能证明它是元？

### 前期 Sprint · P0-F2 修复前发布复现

文件字节和元数据一致只说明列名相同，无法证明金额是基础单位。为什么相同对侧修订有可能只执行一次？如何用不同键控制任务分母？

### 前期 Sprint · P0-F2 量级、币种及方向修复检查点

为什么不能只在下拉框里禁用错误币种？试沿错误请求、真实字节、旧授权修订、原幂等键逐层找出仍可能放行的入口。分币与基础币同属一种货币，核对货币代码不能证明量级。

### 前期 Sprint · T3 原表金额与价量冲突预冻结

先让来源金额与价量乘积有差异再检查结果。如果这两项恰好相等，即使算对总和也不能证明用了指定来源。怎样区分金额列被忽略、单位解析失败与真实业务差额？

### 前期 Sprint · T3 先核金额来源再计算

为什么原文件摘要和签名一致仍不保证语义可信？用 24.75 和 31 解释先认定销售额来源再做价量复核的顺序。历史证据若没有原始列头，不能证明旧口径安全，不能重新签名冒充新证据。

### 前期 Sprint · P0-F2 原门槛回归完成

用一笔实付减应结的差额解释为何要比较请求前后状态。HTTP 422 不能单独证明没有写入。为何上传演练首次 0/10 和随后 10/10 要分列？指出建库前失败与产品收到错误文件后的区别。

### 前期 Sprint · T3 原表金额复验记录

在不同金额、重复键和撤权的变体上检查图表。为什么两次相同的图形不能证明选对了来源？复验者应如何改变列序、原金额和排名，在看结果前写下独立核算和停止条件？

### 前期 Sprint · T3 自然段与局部恢复 C1 预冻结

在“看销售额，再看第一名趋势”中，第一名是什么粒度？若并列或只缺一个筛选条件，哪些结果可以保留？为什么不重发整段？

### 前期 Sprint · C1 美元别名修正与段落基线

同一列名由用户映射和自动绑定读取时，如何分别判断币种证据、用户覆盖及实际金额？为何错误覆盖被拒而自动识别仍应是 USD？

### 前期 Sprint · C1 段落调查与局部补证

区别安全拒绝和丢弃可完成的任务。第一名并列时，先保留各地区金额和全部并列候选，局部补选而不扩成所有地区。如何证明恢复没有重算无关的已完成项？

### 前期 Sprint · C1 工程门槛完成，C2 原始任务预冻结

原始业务说明不能改写成一组已支持的问题再算通过。复验者怎样区分数据缺口、未解析的约束、证据正确但建议缺依据和可接受多解？

### 前期 Sprint · C2 A 文档结构与指标因素

中性任务标题为何可忽略，而含范围的标题不能删？把交易额与利润的分解和模型估计分开，哪些结论只能称为贡献？

### 前期 Sprint · C2 B 监督预测与报告交付

为何滚动回测下一步时不能用该步实测值预测同一测试块的第二步？六个留出月能否证明三年有效？区分示例算法、指定算法和数量约束。

### 前期 Sprint · C2 C 分群与经营建议前提

能识别分群并不等于聚类。客户去重、交易行数、每行评分应采用什么粒度？如何在一项上游证据不足时保留图表，但阻止无证据的综合建议？

### 前期 Sprint · C2 D 运营主题与分母复查

若一票延误四天、另一票准时，平均延误两天，延误率却是 50%。先定义分子和观察单位，再核对按件费用与按票比率。思考：为什么不能把每票单价简单平均，或把同一笔关税再加到到岸总额？

### 前期 Sprint · C2 整份说明回归与核验交接

验收应分开计数：报告位置、不同的指标与标签、独立问题、行动的业务价值。复查重复展示不会增加独立证据。为什么漏数与零不能共用一种表示？若一份报告全部数值正确，仍应如何用未见问题检查漏掉的限制、跨句依赖或未经验证的建议？

### 前期 Sprint · C3 等义表达、局部恢复预冻结

同一问题改换行后是否仍保留范围、证据和缺口？比较每个节点、恢复前后无关分支和授权来源，不能只对比是否生成报告。

### 前期 Sprint · C3 多目标解析及补答分支

标号只校验顺序。要看为什么某个地区的销售漏了年份，可以对照问题节点、前置条件、查证后返回的签名祖先及计算月份。若用户在东部和西部两条历史分支交替补答，应从哪一轮读条件，为什么不能用全局最后一轮？

### 前期 Sprint · C3 预测与方法约束

比较同一预测与多个算法时，方法属于计算的前置条件。若把方法要求错当成独立可放弃的任务，结果即使有图有数也会误导用户。如何区分独立的商品比较与约束预测的模型比较？

### 前期 Sprint · C3 同版原始任务复验

C3 首版合成题全过，实际说明仍暴露方法被拆成另一项。检查同一个问题需要几条判断：算法条件是否约束正确的预测、指标分母是否可追溯、报告是否承认缺测、页面追问能否回到签名原分支。为什么第三组增加 20 个显示位置却没有新增 20 个独立结论？

### 前期 Sprint · C4 方法约束与独立口径预冻结

先检查方法是否属于某个已有目标，再判断该方法和数量能否满足。如何证明部分成功时未曾生成被禁止的预测？应同时观测训练入口、图表、历史记录和演示文件。

### 前期 Sprint · C4 预测方法与选表交接

用两项预测与一个独立统计举例，解释方法量词、指代和否定怎样先于工具选择生效。说明为什么导出要沿已签名的祖先链替换旧页，以及目录文件可见时为何仍不能保证下一项工作可调度。以同步测试和双格式证据作答。

### 前期 Sprint · C4 同版业务与列位核对

复述一次列位独立核对，解释为什么共用字段匹配器不能证明业务含义。用客户分母、路线延误和预测留出举例，区分指标位置、重复引用、缺测与未证实的经营效果。

### 前期 Sprint · C4 补正预冻结

为什么识别到一个可执行预测仍不足以授权训练？先给出区分独立任务和未解释条件的反例，再分别设计计算前与导出后断言。

### 前期 Sprint · C4 补正判据勘误

用一句目标加一句方法和另一个独立问题，说明为何输入句数、计划节点和输出图数不同。保留原始失败后再按明确的目标数判断。

### 前期 Sprint · C4 完整语句校验与旧版保护

说明未解析的句子如何在工具调用前阻断默认预测。为什么一个裸名称不足以证明可以取消上一轮条件？用签名旧报告解释完整性与语义正确性的区别，并核对历史只读和撤权测试。

### 前期 Sprint · C4 补正同版复验

区分 17 项关键目标、3912 个数值、17 处缺测、2197 个明细复查位置和 28 页摘要。为何不能用这些计数宣称未来准确性、全部经营目标或未知表达通过？

### 前期 Sprint · EAC-SCOPE-37cdfcb · S1 范围预冻结

为什么仅核对最终均值不够？用三个地区的拆行订单和退货说明地区选择、训练行、正向订单分母与证据之间的关系。

### 前期 Sprint · EAC-SCOPE-37cdfcb · S1 地区范围与证据

用多行订单和冲销解释为什么先算各组客单价再取平均会产生偏差。如何证明每个目标的读取范围和订单分母正确？为什么旧结果具备有效签名仍可能需要重新提问？

### 前期 Sprint · EAC-SCOPE-37cdfcb · S1 四组同版复核

为什么四份完整输入复验仍需新的筛选留出？解释明细复查位置如何去重，以及如何区分未来预测复算、真实准确性和缺证据时的业务判断。

### 前期 Sprint · EAC-SG-1bfe9c2 · 范围语义预冻结

如何用相同地区和不同作用对象检查范围归属？为什么只检查一项均值无法证明预测实际运行？

### 前期 Sprint · EAC-SG-1bfe9c2 · 按目标绑定范围

在同一问题上分别给预测和客单价指定不同地区。怎样从月度输入和唯一订单数发现串用？哪些限定能由地区选择消除，哪些必须重提？

### 前期 Sprint · EAC-SG-1bfe9c2 · 整页诊断 HOLD

如何分别证明视口未溢出、行可见、零线位置正确及柱长符合数值？组件对照通过时还需哪些整页证据？

### 前期 Sprint · EAC-SG-1bfe9c2 · 整页复核对照冻结

问句出现和用户可见的报告有什么区别？如何避免把遮罩当作绘图错误，同时保留对损坏图形的检测？

### 前期 Sprint · EAC-SG-1bfe9c2 · 整页读取与授权复核

为什么只等待元素有宽度会误读复核中的页面？解释同一次求值和只测一次如何同时保护授权与图形验收。

### 前期 Sprint · EAC-SG-1bfe9c2 · 同版四组复验

本次能证明哪些数值和图形在当前修订上可复核？为什么不能用回测替代未来真值，也不能把 2197 个重复明细计为新增独立证据？

### 前期 Sprint · SP1 离线候选规划预注册

旧版已知两项都未完成。为什么不能把完全拒答的系统按负例安全率宣布通过？用真实训练输入和订单分母解释一次目标错绑如何穿透只看图表数量的检查。

### 前期 Sprint · SP1 受限候选与授权计算

候选和校验器同时改动时，为什么观察到的增量不能归因于语言模型？给出可隔离单一贡献的实验臂。再用父轮重放和地名后缀歧义解释为何通过 JSON 类型检查仍不能授权执行。

### 前期 Sprint · SP1 同版四组复验

为什么 17 个目标有输出和 281 张图表通过仍不能签收全部业务要求？列出无法由现有证据推出的三个量，并说明复算预测值与验证未来准确率的区别。

### 前期 Sprint · SP2 计划与调用边界预注册

若规则臂和候选臂都通过，如何分离语法覆盖和规划贡献？一次超时后为什么不能以没有报告为依据重新发送？

### 前期 Sprint · SP2 原文引用与三臂对照

一条指令的位置基于哪个标准化字符串？为什么需要独立核对排除其余地区与明确排除某地区的区别？若两臂持平，应如何测量额外成本？

### 前期 Sprint · SP2 离线发送锁与持久恢复

预留完成但没有候选时，为什么不能推断提供方未处理？说明互斥锁、未知状态、条件写回和完整原文复核分别防止哪类错误。如何隔离合成单位与美元账本？

### 前期 Sprint · SP2 四组同版只读复验

为什么原有业务回归能证明没有观察到退化，却不能证明真实模型的增量？用规则与候选共用的验证器解释新增实验的决策门槛。

### 前期 Sprint · 两阶段预注册

如何区别相同语义的两份计划和不同业务范围？为什么已获费用授权还必须保存独立放行证据和持久化预留？

### 前期 Sprint · 引用等价性与留出封存

为什么对候选列表排序之前要先证明每一个源标识恰好出现一次？如何拒绝引用同一段文字中另一处同名值？

### 前期 Sprint · EV-01 三臂实现冻结

如何区分单次规划预先选工具与看到证据以后才选择下一步？为何反转不能直接推断为经营因果？

### 前期 Sprint · EV-04 双格式全旅程

历史重开和重复提交分别怎样证明无重发？为何界面清空、拒读和物理删除需要三份证据？

### 前期 Sprint · 真实试验协议与预留演练

统一预留保护的是哪个累计量？为什么确定了费用权限仍不能把一个未知响应记为普通重试？解释为何槽位限额必须独立于总余额。

### 前期 Sprint · 语义判据勘误封存

为何回测不能四次都与最终样本匹配？核验每次训练的独立时间截面与步数，避免训练偷看测试期。首轮诊断只证明判据缺陷，不能代替全量留出。

### 前期 Sprint · 独立硬停与审核中断恢复

为什么传输计费成功不能解除未知状态？用进程在验收前退出的例子说明独立业务判据与账本复核的区别。

### 前期 Sprint · 否定作用域修复与第二组预封存

为什么来源未命中不能推断操作是方法？交换任务顺序核对未执行目标及导出，比较总量变化与组内变化背离时三臂的取证成本。

### 前期 Sprint · 隔离复核预案

同一 HTTP 503 可能由授权、验证、持久化或存储异常触发。如何用有限阶段码、子进程资源记录区分？串行通过为什么不足以证明并发正确？

### 前期 Sprint · 单一前件与最终交叉复验封存

为何用见过失败的题修完之后仍需独立交叉复验？区分新作者、数据新颖性、未揭盲、系统验收与真人价值。

### 前期 Sprint · 指标与目标共指及最终硬门结果

如果三组回归恰好全对，是否证明能处理下一种表达？计算首测和修后分母，解释共用解析路径如何导致两个臂同时拒答。

### 前期 Sprint · EV-04 串行工程复核

怎样用反例区分撤权后主动读取、旧像素暂存、清屏和暂停请求晚到？解释 37 图注入为何测出一个错误才算验证器有效。

### 前期 Sprint · 同版原表复算与体验交接

为什么图表、预测值和演示页复核一致，仍不能给业务与模型能力签收？用缺失证据、未见表达和真实基线分开说明。

### 2026-12-23 · ST-UI

账户菜单按使用目的拆分。查看资料与改变偏好各有入口，恢复码沿用原有校验。从界面移除重复入口后，端到端测试也需要沿新路径完成恢复，继续验证旧码拒绝和新密码登录。如何验证一次菜单调整没有让窄屏用户失去恢复账号的途径？

任务导航把入口固定下来，分析状态依然由项目、文件版本和提问轮次共同确定。重开历史问题只会读取保存的结果。跨版本或登录态变化时，同页旧请求可能比新请求更晚返回。客户端检查请求代次和容器，服务端仍需独立校验权限和有效期。初次浏览器检查暴露了折叠记录造成的追问金额不可见，见[复验](studio-task-ui.md)。

理解题：选择一条较早的分析后再打开工作台，为什么仅凭项目和文件名无法恢复正确的追问范围？版本已经到期时如何验证旧结果没有重新出现？

### ST-UI · 导航名称和数据范围

工作区入口跨项目，文件和分析记录属于当前项目。界面名称可以随语言和产品设计调整，路由标识与已保存的起始页偏好需要保持兼容。假设用户以前把数据资料库设为起始页，改名为「数据文件」之后，如何确认它仍能打开正确项目的文件列表？

### ST-IMPORT · 同一个订单号可以有多行

订单是一笔交易，订单行是一件商品或一个明细项。订单号相同不意味着明细相同，整行相同也可能代表真实的两次购买。系统把检查结果与排除决定分开保存。工作进程重新核对文件与原决定后按行计算，保留原始行号，结果的分子、分母都能按处理范围复核。

理解题：如果同一订单包含两件不同的商品，其中一行又被复制一次，保留副本或排除副本分别如何影响销售总额、订单数和平均订单金额？客户编号缺失时，哪些指标仍可计入该笔金额？

## EAC-STUDIO-DS-01 · 模型选择分析方法，本机核对结论

模型可以把自然语言转换成指标和分组，但成交量、利润和受众人数来自本地表格。销量领先与利润领先可以是两个商品，受众较多也不能单独证明销量差距的原因。[两道合成题](studio-deepseek-v1.md)用于观察改变目标是否改变排序。

若销量领先商品正好有更多促销曝光，怎样设计一次试验来区分曝光和商品本身的影响？怎样判断一次超时是否还可以安全重发？

## ST-HYBRID · 为什么不能依赖提示词保密

输入筛查初测漏掉了中文宾语前置的跨账号请求。补充这条规则只能覆盖已知表达。更重要的控制是由服务器核验账号和项目，只用密钥做服务认证，模型只收到当前问题与标准化选项，工具仅执行经校验的计划。额度预留也由服务器处理。

理解题：两个标签页同时使用最后一次额度时，哪里决定哪个请求可以发出？某一页已移除个人密钥，为什么另一页的旧请求需要先停下来？参见[验收与限制](studio-hybrid.md)。

## ST-UX · 什么时候可以判断没有数据

文件列表尚未返回、项目没有文件、当前版本没有分析结果，对应三种不同的下一步。界面等到列表请求成功后才引导首次上传。编辑资料时，只更新姓名和头像相关元素，保留原来的问题输入框。

两个标签页打开同一个账号的个人资料，先后提交不同的名字。为什么第二次保存要核对打开时的名称？如果只验证登录状态，用户可能丢失什么？参见[并发与交互验收](studio-interactions.md)。

## ST-NAV · 同一份文件下的两次提问

一次原表分析对应一个文件版本和一条已保存记录。文件版本相同的两次分析也可能有不同的筛选条件。在第一份报告下输入「再展开一点」，去图表库打开第二份报告后，继续草稿应该使用哪条记录？可用两类不同的指标测试，既核对请求中的 previous，也核对返回的指标。模型模式仍独立提交，不继承本机选择。

## ST-SYNC · 为什么还要检查项目版本

两个浏览器都可以通过身份验证，但可能依据不同时间看到的项目状态作出决定。每次操作都要带上打开列表时的项目版本，数据库在写入前核对版本。项目名更新时保持文件授权版本不变，已有报告才仍能找到原来的数据。预览读取原表，分析读取清洗后的范围。

理解题：同一个项目在另一端被移入回收站又恢复，名字没变，旧窗口为什么仍不能直接覆盖它？参考[并发验收](studio-sync.md)。

## ST-CLEAN · 为什么预览与导出都要对齐分析时的那次清洗

只从当前页面的表格导出会漏掉其他页。在浏览器中再做一次去重也会造成偏差。例如原值两端的空格可能影响重复判断，公式结果相同的两行仍应保留。现在服务器从已校验的报告获取表头位置与清洗决定，按导入时的相同规则读取记录，再核对总数及源行。导出无需运行分析或再次调用模型。

自查题：原表第 3 行和第 5 行都被排除后，清洗后第 3 条记录对应原表哪一行？需要哪些信息才能确认？如果文件在生成下载时到期，只在请求开始时检查一次权限会有什么问题？

## ST-READ · 2026-12-25

Scope and format are independent. Check the second page of one worksheet, then read the entire downloaded file and compare the other sheets. ZIP member names cannot determine the permitted scope. The prepared report supplies it. Rounded badges are only for reading. Numeric comparisons and the result download must keep the original decimal strings.

## 2026-12-25 · ST-DECIDE

A short follow-up has two independent dependencies. The user chooses which result to continue. The data must still support the comparison. An authenticated parent identifies the branch, while the selected worksheets, filtering policy and file revision determine the arithmetic. The model proposes a change. Only a verified local recomputation can apply the change. Returning to an older report should reproduce its analysis without consuming a fresh allowance.

Review question. If the volume leader loses money and the profit leader has fewer recorded periods, what would justify a pilot? Check the units of costs, the same selling periods and comparable exposure. State unresolved differences before recommending a commitment.

## 2026-12-25 · ST-CHART, ST-BRIEF and ST-LOAD

An observation and its screen position are different things. A trend needs a calendar order and an explicit break at missing periods. Clicking the sorted point must still lead to the original value. A secondary comparison can test a decision without changing its primary objective. Keep that distinction when exporting a summary.

When one approval check ran slowly, another account could hit a database timeout with quota remaining. We reproduced it with a delayed synthetic check. A bounded queue for the brief transactions and reuse of an authorized socket within one request fixed the tested contention. Waiting also creates time for a logout or expiry, so the final access check belongs after the wait. See [the evidence and limits](studio-p1.md).

If seven users race for one remaining slot and the winner loses the response, which records establish whether it is safe to try again? How would the answer change with several server processes?
