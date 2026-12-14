# PV2-05b 人工协调 · 本地合成验收

2026-12-15 · 本地 Gate PASS，生产 Hold。以下结论取代本页旧检查点状态，原记录保留。

## 实现与安全边界

- 服务端用原 Ledger、对应 Runtime、操作者和授权回调创建 `PlannerReview`。仅隔离库显式应用 [local.sql](../eval/datasets/human-review-v1/local.sql)。审核授权及可信证据由独立受信方预置，不接受模型提供的身份、授权或证明。未改应用迁移或默认开关。
- `backend/planning/dynamic_human_review.py` 的 inspect 与 submit 分别开启短事务。人工等待期间不持锁。提交时锁定执行范围内的授权记录和执行行，核验租约、版本、快照 SHA、工具在途状态、调用身份及审核票据。撤权先提交则拒绝审核，审核先取得共享锁则撤权排在该事务之后。事务外身份系统仍需生产集成。
- 证据与调用、请求摘要及决定绑定。保留中的请求只能暂缓。另有未决请求时禁止关闭。defer 仅幂等记录审计，保持原执行状态。两个确认证据路径复用 `dynamic_planner_calls.py` 的 reconcile_call 和原连接保存点，在外层事务中记录审计并通过 `dynamic_postgres_store.py` 的终态写入释放租约。旧票据再次提交会被拒绝。审核、审计或终态失败一起回滚。
- 安全恢复指重新取得有效租约与票据后关闭不确定执行。超过规划时限仍可关闭，不增加执行额度。未知结果不会产生可用 Draft、工具调用、费用退还或成功报告。普通缺字段进入 needs_clarification，不触发审核。新的一轮付费或新执行仍需独立授权。
- 范围限本地可信调用方和合成证明。未验证真实外部凭证真伪、生产身份、不可篡改外部归档、自动恢复运行或前端。审核表随隔离数据库清理。此处审计覆盖提交成功的决定，拒绝路径不写入决定表。历史 campaign 预算锁独立，不能用本功能解除。

## 验收与失败归因

[策略](../eval/datasets/human-review-v1/policy.json) · [结果及 SHA](../eval/datasets/human-review-v1/results.json) · [数据库测试](../tests/db/test_dynamic_human_review.py)

在原仓库使用 analytics-agent-env/bin/python。离线 `-m unittest discover -s tests` 630/630。原环境可运行 ps，密钥检查使用原配置，未复制密钥。隔离 PostgreSQL 17 的 `-m scripts.run_dynamic_clock_regression` 432/432，沿用既有受控时钟，真实 Worker 时序用例保持原样。未改变历史失败判定。

随后新增首次请求超时和正常澄清两个端到端用例。首次请求在 revision 0 超时，固定创建基础 Ledger 使 DynamicExecutionSnapshotV1 拒绝执行壳类型和版本 0。修复为在事务内沿用传入的 Ledger 类型和原版本校验规则。修复后 `-m unittest tests.db.test_dynamic_human_review tests.test_dynamic_human_review -v` 21/21（13 隔离、8 离线），重新覆盖所有受影响用例。两组存在重叠，不能相加或当作一次 434 项运行。Mock 超时后确认失败，再启动 Worker，累计模拟请求 1 次、工具 0 次。付费请求 0。

## 下一阶段与 Learning Gate

下一阶段先验证 initial → continue → continue → complete。交互数是 4，实际工具计划版本是 3，continue 增加版本而 complete 不增加。同步检查 DynamicPlanningLimits、累计预算、PlannerCallRecord、SQL 013 的 interaction_number、重放与终止逻辑。保持旧版冻结，避免简单扩大所有上限。

1. 为什么在读取审核票据与提交之间必须释放锁，提交时再检查授权和 fencing？
2. 为什么审计写入失败必须撤销已经写入的调用决定和 Checkpoint？
3. 首次请求超时与已收到 needs_clarification 有何证据差异？为什么接管不能重新发送未知请求？

---

# PV2-05b 人工协调开发检查点 · 2026-12-15

基线 5c95b294。v3r2 freeze.json 的 64 个文件逐一匹配。audit.json 记录 15 次案例、25 次请求和 10 次 replan。dynamic-acceptance-budget-20261213.jsonl 的序号与预留逐行连续，旧结转 50000 加 33 × 5000 = 215000 microUSD。v2 FAIL 5 次、v3 BLOCKED 3 次、v3r2 25 次。历史 622 offline、421 controlled-clock DB 属于旧版。保留历史失败和原始时钟限制。

## 本地人工审核边界

backend/planning/dynamic_human_review.py 的 PlannerReview 仅供受信调用方显式构造。服务端注入 actor、审核权限和当前 lease/checkpoint。inspect 先验权限，读取 reserved 或 ambiguous 记录，仅展示身份、摘要、预留与版本。调用方使用 canonical_json_sha256(ticket.model_dump(mode="json")) 绑定所见快照。提交 ReviewDecision 时重新读取并核验，defer 无写入，两个确认选项委托 dynamic_planner_calls.py 的 reconcile_call。事务执行 CAS、租约、授权及冲突检查。关闭调用不产生可消费 Draft，不退款、不重发、不恢复执行。

摘要只能检测快照变化。它不证明人类身份或证据真实性。审核角色检查在事务外，仍需可信身份接入、事务内撤权检查、证据归档和操作审计。reserved 可能仍在途，接入前须验证接管和外部终态证据。暂缓没有持久化记录。验收用 campaign 账本与运行时调用表独立，人工决定不能解除 campaign unknown。

## 免费验收与限制

- python -m unittest discover -s tests -p test_dynamic_human_review.py 通过 8/8。首次 Mock spec 未包含实例属性 authorized，改为显式设置授权回调。使用真实契约与模拟 Store。
- 全量离线 630 项，627 通过。test_dataset_parsing 两项 worker_failure 在未改基线同样复现，环境拒绝 /bin/ps，保留内存防护。test_tool_calling_live_evidence 需要本地 .env，克隆未复制密钥，在原仓库独立复验该文件 2/2 通过。Docker socket 拒绝访问，未跑隔离 DB。无新付费调用、生产接线或发布。Gate HOLD。
- 下次在允许内存检查、具备本地配置和隔离 PostgreSQL 的环境完成回归，补充并发审核、接管、重复决定和撤权事务测试。

## 后续顺序

1. v1 的 DynamicPlanningLimitsV1、累计预算、PlannerCallRecord 和持久化层共同限制 3 次交互、2 次 replan。两次 continue 后显式 complete 需要第四次交互。先冻结独立 v2 合同与合成用例，同时核对数据库约束、序列化、恢复和预算。复用 Controller/Store，禁止修改 v1 上限。覆盖三次工具执行、提前完成、重复无进展、伪造引用、超限和每个边界崩溃恢复。区分依赖顺序与标量传递。
2. 将人工协调与正常澄清分开。后者只能从已验证 Receipt 和当前授权恢复，保留原预算。验证旧 fencing、迟到响应与重复提交。独立验收后才接入 Worker。
3. 复用 04e 的可信数值与引用验证器，先做 Synthesizer Mock 对照，再单独申请真实验收。Memory 先做项目及 Revision 隔离、过期和撤权。LangChain/LangGraph 仅对照现有状态转移和恢复成本，MCP 仅在需外部工具互操作时适配 Registry。Multi-Agent 最后以独立审查能否提升冻结语义分且费用可控为准。

## Learning Gate

- 为什么 checkpoint 与 fencing 都必须绑定？审核期间 Worker 被接管会怎样？
- 为什么确认 Provider 已完成仍可能没有可用 Draft？为何不能重置预算？
- 两次 continue 后直接把最后一条工具结果当作 complete 会漏掉哪些检查？
