# EAC-REVIEW-01 · 执行权与提交边界

基线 53fa0e5。独立验收离线 659/659，冻结迁移评估 288 条计时之外一致，首列九次遗漏保留。串行 Worker 与 Discovery 原 17/18，CAS 用例 lease_lost / dynamic_stale_fence，heartbeat 7、checkpoint 9、receipt 2，单跑通过。另在隔离库中延迟第二道锁返回，推进 0 和 2 秒均写入一条记录，后者违规。重开 HOLD。旧 468/468 和定向 7/7 不能覆盖这两个边界。

## 修复前冻结

analytics-agent-env/bin/python -m unittest -v tests.db.test_review_fencing。[测试摘要](../eval/datasets/review-fencing-v1/tests.sha256)与[失败记录](../eval/datasets/review-fencing-v1/red.txt)。初次 1/9，回执夹具误用 UTC 代替业务时钟，触发 dynamic_time_limit。改用控制器业务时钟并固定后继结果顺序后重新执行 1/9，控制组通过，其余八项均触发预期缺陷。原 Worker 被事件屏障阻塞在已提交和 done 之间，心跳 2、版本 9、回执 2，误报丢租约。后继执行完成后向旧 Worker 注入后继结果，误报成功。两者分别证明机制，不确定原偶发失败唯一根因。

硬判要求九项全部通过。原联合 18 项和新增九项串行三轮，任一次失败保留，不能以重试覆盖。新旧冻结 Gate、完整离线与隔离库各一轮零跳过。运行时一秒租约及原有断言不变。场景覆盖两次终态心跳、接管、回执插入后过期、账本写入后过期、记录有无延迟、终态等于到期点、解租第二锁等待和真实检查点行锁跨期。失败不得发布、不得留下部分写入。合成数据，真实请求零，预算 USD 0.245 不变。
