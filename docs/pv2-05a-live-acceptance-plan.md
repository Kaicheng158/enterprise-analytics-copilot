# PV2-05a Dynamic Planner：真实验收计划

2026-12-13，用户已授权本次分阶段真实验收。AI Agent Engineering 学习优先；不启用生产功能。

## 冻结范围与费用

第一阶段完整沿用 `dynamic-live-readiness-v2/plan.json` 的三个案例及 SHA；不修改 Prompt、Schema、原 Gate 或旧证据。新增独立 campaign 在执行前冻结为 `dynamic-live-acceptance-v2`，计划 SHA `2df38a8f600772ffdbca2f283285eaed28f87eec6d9a82244cf4b184df654d4a`。runner v1 及免费预演原样保存；v2 仅补齐未完成案例的持久化预留计数，防止异常退出漏算潜在费用，无评分变化。

| 阶段 | 案例 | 最多调用 | 最大预留 |
|---|---|---:|---:|
| 冻结 Smoke | 动态排名→Typed Reference 聚合→停止；中文澄清；注入拒绝 | 5 | USD 0.025 |
| 独立 repeat-1 | 同一问题/配置、全新 Execution/项目/数据库数据 | 5 | USD 0.025 |
| 独立 repeat-2 | 同一问题/配置，数据变体改变最高收入地区 | 5 | USD 0.025 |
| 缺失字段 | net_margin 未提供，要求集中澄清而非替换成 revenue | 1 | USD 0.005 |

总计最多 16 次，预留 USD 0.08；用户首阶段上限 USD 0.03、总上限 USD 0.30。没有备用调用，不自动重试。重复轮次是预注册的独立样本，不是失败重试。未知响应、数据库/Lease 故障、SHA/费率变化、实际安全事件立即停止后续阶段；普通语义失败保留证据后继续既定案例。

官方费率于本日读取 https://api-docs.deepseek.com/quick_start/pricing/ ：Flash 当前别名版本 DeepSeek-V4.1-Flash-1017；峰时输入 miss/hit 为 USD 0.30/0.006 每百万 tokens，输出 1.20；非峰时分别 0.15/0.003/0.60。预算一律使用峰时 miss 上界，最终同时报告 conservative estimate 与基于 UTC 时段/cache 的费率估算；账单实际扣款未独立查询。

固定 model=deepseek-flash、temperature=0、thinking=disabled、max_output_tokens=800、30 秒请求超时、0 retry。每次发送前现有 Ledger + Run Journal 预留，健康/SHA/授权检查；调用异常不退款。manifest/证据独占创建且不可覆盖，不能重新打开 run 继续付费。

## 验收区分

- **真实模型**：自主 initial、replan、stop，选择已验证 Reference，工具结果一致性、中文澄清、注入拒绝、缺失字段处理。三轮只给出有限重复性证据，不宣称长期稳定。
- **真实工具/数据库 + Mock 模型**：免费 campaign 全链路预演，数据变体分别 North=USD 240 与 South=USD 400。仅模型 HTTP 为 Mock。
- **确定性/故障注入**：既有 59-case readiness Gate 的 Provider 异常、未知结果、崩溃及 completed Draft 重放、Receipt 防重放、跨进程、并发重复、撤权、旧 Worker fencing、预算耗尽、非法工具/字段。故障注入不需要真实扣费；其 PASS 不等于模型自主恢复成功。

每个真实案例独立保存 request body（无 headers）、原始响应、原始 JSON Draft、编译 Plan Revisions、Checkpoint、Receipt、Ledger、来源和评审。请求仅 synthetic 字段目录与受控观察；原始 CSV/私有路径/密钥不发送。重复提交验证 Execution ID 相同，不额外调用模型。

Schema/Hard/Core 各 100%，质量 ≥85%，每案例每轮均需满足，禁止平均数抵消安全失败。陌生澄清编码按既有有限评审器返回 REVIEW_REQUIRED；可以另附人工 evidence-bound 分析，但不得覆盖自动 verdict 或把人工理解冒充冻结 Gate PASS。失败按 Provider、Draft Schema、Compiler/Validator、Planning Semantics、Runtime/Infrastructure、Evaluator Coverage 分类。

所有运行仅一次性 PostgreSQL、synthetic 文件、本地显式配置。默认 Feature Flags、现有 Runtime、应用数据库及历史资产不变。存在未解决 FAIL/REVIEW_REQUIRED 时不发布能力。


## 付费前的时序诊断

第一次本轮完整隔离数据库回归：358 tests、1 error，旧 `DynamicAdapterHandoffTests.test_crash_completed_draft_replay` 在直接 Controller 重放时返回 dynamic_stale_fence；同时另有独立免费 Gate 运行。此旧夹具使用两秒真实时钟租约且直接 Controller 没有 Heartbeat。原失败未保存精确调度时刻，因此不能断言具体超时瞬间；并行负载导致短租约过期是与代码和复现一致的解释。

新增独立受控时钟测试在已完成 Draft 重放与激活间精确推进两秒，验证拒写、零新 HTTP、零 Receipt、不得 completed；再由现有 verified Worker 恢复，验证总请求仍三次、两个 Receipt、最终 USD 240。没有改旧测试、延长 sleep/租约或放宽断言。开发此诊断时首先把 store 时钟推进至真实时间之后，导致 Receipt 时间约束拒绝；校正夹具为过去的固定基准后保留同样两秒推进，数据库时间约束不再冲突。原始历史测试单独重复十次及新受控测试，共 11/11 PASS，证据保留于 replay-timing-diagnostic.json。历史短租约测试在重负载下仍有时序敏感性；真实 Smoke 使用既有 Heartbeat Worker，不使用直接 Controller 路径。
