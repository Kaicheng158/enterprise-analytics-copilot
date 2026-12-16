# EAC-REVIEW-01 · 执行权与提交边界

基线 53fa0e5。独立验收离线 659/659，冻结迁移评估 288 条计时之外一致，首列九次遗漏保留。串行 Worker 与 Discovery 原 17/18，CAS 用例 lease_lost / dynamic_stale_fence，heartbeat 7、checkpoint 9、receipt 2，单跑通过。另在隔离库中延迟第二道锁返回，推进 0 和 2 秒均写入一条记录，后者违规。重开 HOLD。旧 468/468 和定向 7/7 不能覆盖这两个边界。

## 修复前冻结

analytics-agent-env/bin/python -m unittest -v tests.db.test_review_fencing。[测试摘要](../eval/datasets/review-fencing-v1/tests.sha256)与[失败记录](../eval/datasets/review-fencing-v1/red.txt)。初次 1/9，回执夹具误用 UTC 代替业务时钟，触发 dynamic_time_limit。改用控制器业务时钟并固定后继结果顺序后重新执行 1/9，控制组通过，其余八项均触发预期缺陷。原 Worker 被事件屏障阻塞在已提交和 done 之间，心跳 2、版本 9、回执 2，误报丢租约。后继执行完成后向旧 Worker 注入后继结果，误报成功。两者分别证明机制，不确定原偶发失败唯一根因。

硬判要求九项全部通过。原联合 18 项和新增九项串行三轮，任一次失败保留，不能以重试覆盖。新旧冻结 Gate、完整离线与隔离库各一轮零跳过。运行时一秒租约及原有断言不变。场景覆盖两次终态心跳、接管、回执插入后过期、账本写入后过期、记录有无延迟、终态等于到期点、解租第二锁等待和真实检查点行锁跨期。失败不得发布、不得留下部分写入。合成数据，真实请求零，预算 USD 0.245 不变。

## 修复与验收

基础 Worker 以前将 shutdown_wait_ms 作为终态提交到控制器 done 的间隔上限，控制器完成事务后仍需读取 revision_hashes 和 list_receipts。现在 dynamic_worker_runtime.py 在心跳发现 stale 或 terminal 时复查与原 lease 绑定的终态。只有同令牌、版本、状态、摘要一致且已清空所有者、租约和进行中步骤才继续在原 operation_timeout 内等待 done。不会续约、增加心跳计数或仅凭数据库已完成就结束基础 Worker。控制器返回时重新比对完整快照和回执数，覆盖首次心跳前完成。令牌不同返回 lease_lost，证据不可信返回 failed。独立 VerifiedTerminalDynamicWorker 的崩溃后已提交结果恢复策略仍使用原验证器。

dynamic_completion_verification.py 抽出 terminal_checkpoint，使用同一只读可重复读事务。常规计划继续验证授权、活动计划、回执范围、散列和输出。Discovery 的零号 Shell 通过 durable.py 的 discovery_terminal 检查身份、完整决定和承诺形状，读取仍需授权重算。该路径不宣称已有独立工具回执。

dynamic_postgres_store.py 中执行行锁保护版本和令牌，时间仍会推进。第二道锁后重读时钟，更新条件带版本、所有者、令牌及到期谓词。检查点、终态、释放、观测、回执和续约在相应写入后仍处于事务中时检查有效期。dynamic_planner_calls.py 与 dynamic_mock_store.py 同步校验 Planner 账本。判定 now >= expires 立即抛错，回滚同事务先前写入，包括已经插入的调用和回执。先前已提交预留不能重置。参考 [PostgreSQL 行锁](https://www.postgresql.org/docs/17/explicit-locking.html) 和 [事务快照](https://www.postgresql.org/docs/18/transaction-iso.html)。

边界为持有执行行锁时最后一次校验。未证明数据库物理提交或网络确认必在到期前，未验证跨主机时钟偏差。真实行锁实验使用 pg_blocking_pids 确认被当前测试连接阻塞。时钟注入另外覆盖恰好过期。后继结果测试使用真实后继提交并把结果注入原调用，验证旧持有者不得认领。旧历史三次失败不重新归因。

原 Worker 代码按原 SHA 归档为 runtime-v1.py.txt，原 freeze-v1.json、场景、判据与阈值保持不变。活动 Worker 在测试前另封存 freeze-v2.json，原资产哈希测试同时校验两个版本和不变字段。红测 SHA 未变。执行记录见[摘要](../eval/datasets/review-fencing-v1/green.txt)。

学习检查：为何持有执行行锁时仍可能越过租约截止点？为什么控制器 done 和数据库终态分别都不足以证明当前 Worker 可以报告成功？

## 直接控制器推进时续约

Discovery v2 首次全套 488/489，历史兼容测试直接调用 controller.run，终态 _guard 报 dynamic_stale_fence。该入口未运行后台 Worker；堆栈未记录原始 owner、剩余时间或调度延迟，无法确认唯一原因。新增 tests/db/test_direct_progress.py 在真实库用同一秒 TTL 对比连续两次 600ms 决策、单次 1000ms 停顿和两次 10ms 决策。

首轮 2/3，第二次工具回执触发 step_receipts_check。注入时钟比墙钟快时，开始时间来自 Store 而完成时间来自控制器系统时间。加入协作续约后的首轮 28/30 仍触发该约束，另一个 CAS 竞争用例 heartbeat 6、checkpoint 8、receipt 2，报告 stale。回执完成改读相同 Store 时钟，事务内到期新增脱敏日志。诊断轮 29/30，时序与 CAS 通过，但 stdin 入口不能由 macOS spawn 重载，解析子进程 worker_failure。原失败保留。CAS 这次偶发错误未获取所有权证据，不将其归为已证明根因。

dynamic_controller.py 在领取租约后创建本轮 progress_heartbeat。到达工具执行前、规划前及规划后授权复核通过时，如果距上一次本地取时已过 TTL 的三分之一，调用 dynamic_postgres_store.py 原 renew_lease。选三分之一为后续处理预留时间，不能保证长阻塞期间持续存活。使用原始 Lease 和正常 CAS，不重新获取所有权，不更改 TTL、检查点、预算或重试动作。后台 Worker 仍负责阻塞中的独立心跳，可能出现额外续约。单次停顿到期拒绝，后继令牌递增。快速路径不续约。原 9 个检查点与 2 份回执断言保持。

执行 -m unittest tests.db.test_direct_progress tests.db.test_dynamic_worker_runtime tests.db.test_discovery_durable tests.db.test_review_fencing 连续三轮 30/30。运行命令与保留失败见[摘要](../eval/datasets/review-fencing-v1/progress.txt)。学习检查：哪些操作有可用的协作续约点，哪些必须有独立心跳？为什么不能通过重新获取令牌恢复同一次执行权？
