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
