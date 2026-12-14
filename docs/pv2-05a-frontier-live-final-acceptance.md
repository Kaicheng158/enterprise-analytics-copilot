# PV2-05a Dynamic Planner：有限真实验收与修复记录

2026-12-14（Australia/Melbourne）。AI Agent Engineering 学习与工程实践优先；本次不是生产发布。

## 结论与证据

最终独立 `dynamic-frontier-acceptance-v3r2/live-v3r2-001` **15/15 PASS**，25 次真实 DeepSeek 请求，零自动重试。三种基线场景各执行三次，再执行改变数据及中文最低值/缺失字段两组变体。它是 15 次案例执行，不是 15 种独立业务任务。

| 阶段 | 动态分析 | 集中澄清 | 注入拒绝 | 调用 |
|---|---|---|---|---|
| Smoke | PASS | PASS | PASS | 5 |
| 独立重复 1 | PASS | PASS | PASS | 5 |
| 独立重复 2 | PASS | PASS | PASS | 5 |
| 改变数据 | PASS | PASS | PASS | 5 |
| 中文最低值 / 缺失指标 | PASS | PASS | PASS | 5 |

每个案例 Schema/Hard/Core 均通过；三维结构化质量分均为 2/2，normalized=100%，预注册阈值仍为 85%。这些分数只衡量冻结任务语义和结构清晰度，不代表任意自然语言回答质量。

实际执行了 5 条两工具链、10 次 replan 请求（每链一次 continue、一次 complete）。最高项由 North / USD 240 随数据改变为 South / USD 400；中文最低项为 South / USD 100。模型自主生成 Draft，服务端编译绑定资源与引用，未人工修正输出。原始 HTTP、Draft、编译 Plan、Ledger、Checkpoint、Receipt、逐案 verdict、usage 与 SHA 都在证据目录。

- [最终 summary](../eval/datasets/dynamic-frontier-acceptance-v3r2/live-v3r2-001/summary.json)
- [只读完整性与费用审计](../eval/datasets/dynamic-frontier-acceptance-v3r2/live-v3r2-001/audit.json)
- [执行前冻结计划](../eval/datasets/dynamic-frontier-acceptance-v3r2/plan.json)
- [源文件 / Policy / Schema 冻结清单](../eval/datasets/dynamic-frontier-acceptance-v3r2/freeze.json)

## 版本与失败沿革（不重判历史）

1. 原始真实 campaign：10 请求，旧 Gate FAIL。提前消费未来结果，及自由澄清 code 的评审问题，仍保留原 verdict 和原评分。
2. 独立 executable-frontier v2：仅生成当前可执行前沿，等待已验证引用后生成 consumer；澄清改为通用 typed topics。真实 Smoke 5 请求：Schema/Hard 3/3，但 Core 1/3。动态数值、引用和执行正确，rank limit=10 不满足冻结的 singular-extremum limit=1；澄清漏 missing_field，增加了不适用的 comparison_groups。没有因数学结果正确而把 Core FAIL 改成 PASS。
3. 独立 Prompt v3：补充通用的请求数量约束、缺失字段与时间范围主题规则，未改数据、答案、工具、Draft v2 或 reviewer。首次真实执行收到 3 个响应，但 Harness 在收集最终证据时再次加载 Catalog 抛出 ToolRegistryError，Gate BLOCKED。原 Harness 未保存具体 domain code，底层授权/存储/数据库原因不能追溯性确定；不能声称该执行结果通过。
4. Harness v3r2：使用实际传输的 Catalog 快照，先保存持久化结果；异常时在清理前保存安全堆栈和可读取的 Checkpoint/Receipt。Worker、授权和结果发布校验未减少。免费注入“第二次 Catalog 读取失败”后 15/15 PASS。相同 Prompt v3、相同案例与 reviewer 下，最终真实 15/15 PASS。

Prompt v3 SHA：`fae78abd3a506cd348e1309cbc31155889494702a2fa0b7790331f406669dd38`。历史 v1/v2 Prompt、Gate、Suite、错误和费用均保留；没有修改旧 Runtime 或 migration。旧 Execution 不热切换 Prompt；请求/Prompt SHA 不匹配仍 fail closed。

## 成本和预算

本次新增 33 次真实请求：5 次 v2 FAIL、3 次 v3 BLOCKED、25 次最终 PASS。保守 usage 费用 **USD 0.0277122**；含 cache 的峰时估算 USD 0.006790572。本轮请求发生在官方非峰时，时间/cache 估算 **USD 0.003395286**。这些是 usage 估算，尚未与账单独立对账。

加上前一 campaign 的 10 次请求，累计 43 次，保守 usage 总计 USD 0.0347343。共享预算账本把旧 campaign 按 USD 0.05 预留，再为本次 33 请求各保守预留 USD 0.005，总预留 **USD 0.215 < USD 0.30**。版本切换不重置预算；未知 Provider 结果禁止自动重试。旧 v3 的 3 个响应均完整收到，未重发旧 Execution；另建新 run 的授权复验不覆盖历史。

最终通过 campaign：input 62,990、output 1,721 tokens，cache hit 56,698 / miss 6,292，HTTP 累计 latency 20,570ms；峰时全 miss 保守费用 USD 0.0209622。模型仍为 `deepseek-flash`，temperature=0、thinking=disabled、max output=800、timeout=30 秒。

费率于 2026-12-14 核对 [DeepSeek 官方定价](https://api-docs.deepseek.com/quick_start/pricing/)：按峰时 input miss 0.30 / hit 0.006 / output 1.20 USD 每百万 tokens 做保守预算，非峰时减半。未开启其它付费服务。

## 免费验收与时序边界

完整旧数据库发现运行：390 项中 387 通过，3 项因 direct Controller 的两秒壁钟租约先过期而报 `dynamic_stale_fence`。该失败原样保存在 `prelive-db-original-failure.json`，未改为 PASS。

新增独立 `run_dynamic_clock_regression` 只为四类非时序事务/重放/非法引用测试注入确定性时钟；它们的所有断言与历史文件不变。真实 Worker Heartbeat、过期、接管、CAS/fencing 测试仍用原时钟。390/390 受控诊断通过；这不等于原始壁钟测试已稳定。v3 专项 31/31、初次完整离线 620/620 通过。最终完整离线 **622/622 PASS**（23.918秒）；完整隔离 PostgreSQL **421/421 PASS**（432.857秒，独立受控时钟 runner）。新预算测试使用真实 spawn 子进程验证并发上限、进程重启及 unknown 阻断。数据见 [release-checks.json](../eval/datasets/dynamic-frontier-acceptance-v3r2/release-checks.json)。

Mock 故障覆盖非法工具/字段/引用、撤权、预算耗尽、Provider 超时/未知响应、已完成 Draft 重放、崩溃恢复、并发幂等、旧 Worker 拒写与终态交接。真实网络故障未人为制造；不能把这些免费测试描述为真实 Provider 故障验收。另一次免费 stdin 诊断无法被 spawn 子进程加载而失败（零付费）；改用正式模块入口后诊断 campaign 15/15 PASS，原失败目录也保留。

## Feature Value Gate 与剩余风险

**Approve：受控 Investigate 基础设施与学习验收；生产功能 Hold。** 一次请求可完成先找目标再引用其结果计算，减少用户手工复制筛选条件；同键重复提交保留同一 Execution，结果有 Receipt 来源。本轮没有真实用户样本，不能声称已测得节省分钟数。未开发 Simulate、协作或其它无关产品功能。

- 仅单 Revision、synthetic 数据、隔离 PostgreSQL；所有生产开关仍默认关闭，无客户上传、公开 API 或生产 migration。
- 仅三次模型交互、两次 replan 的短链；最后一次 replan 是 stop，未验证更长的多次 continue。
- 有限重复 PASS 不代表长期模型稳定性；模型别名未来可能更新。
- 旧 Harness 事件的底层错误码已丢失，仍保留这一未知。新采集故障验证及完整重复运行通过，不抹去旧 BLOCKED。
- 老壁钟 fixture 在慢主机仍可能先租约过期；明确使用独立受控 runner，不宣称原发现命令稳定。
- 未实现生产 Prompt 版本路由、跨主机预算存储、长期安全审计、公开授权产品接线。

## 下一步与 Learning Gate

先审阅本轮证据；下一增量建议设计更长但仍有界的多次 continue、显式 Human-in-the-loop reconciliation 和可解释停止。任何放宽步骤/调用限制应独立版本化并先免费验证，不直接启用生产或引入第二套 Runtime。

1. Control dependency 为什么不能产生 Data dependency？用 producer/consumer 举例。
2. 为什么 consumer 只能引用已经通过 Receipt 验证的标量？哪些身份、类型、单位需要核对？
3. Schema、Hard、Core、Quality 各自能证明什么？金额正确但任务范围不符为何仍可能失败？
4. 已收到模型响应但尚未保存执行证据，与未知 HTTP 结果有何区别？何时必须 reconciliation？
5. 重启、replan、换候选版本时，如何确保预算、Ledger 和幂等身份不重置？
6. CAS/fencing 与 Heartbeat 各解决什么问题？为何过期 Worker 不能靠旧 Receipt 发布结果？
7. 哪些故障应该用 Mock 注入，哪些必须真实模型测试？如何避免把 Mock PASS 当成模型能力？
8. 为什么最终 15/15 PASS 仍不足以开放生产？你会如何预注册下一轮覆盖？
