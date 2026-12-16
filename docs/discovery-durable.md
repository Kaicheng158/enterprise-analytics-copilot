# Discovery 持久化 · 本地合成检查点

2026-12-16 · EAC-0315。仅测试代码构建 LocalDiscovery，未注册路由、网络适配器或生产配置。使用受信任的合成 Mock。禁止绑定真实提供方。无迁移。

## 执行与恢复

1. backend/discovery/durable.py 以数据授权上下文、问题、Catalog 与协议摘要绑定请求。同作用域幂等键重用必须匹配请求。授权修订变化后不可读取旧结果。使用独立运行的唯一 Worker ID，沿用 DynamicWorkerRuntime 发放及续约、Shell、行锁、CAS 与 Fencing。
2. DiscoveryStore 从检查点重算状态摘要，并比对执行 ID 与版本。Journal 继承 ShellSnapshotV1。既有 Planner 预算和调用表仅允许三个交互，Discovery 的第三次探查之后还需一次选择，因此四个位置单独保存在版本化快照中。每次先提交请求散列和输入 6000、输出 800 的累计预留，再调用模拟器。四次上限 24000/3200，保留实际用量，未计入付费账本。检查点摘要可发现不一致，不防拥有数据库改写权限的攻击者同时替换内容与摘要。
3. 完成后仅保留协议允许的结构决定和用量，不存响应包。重启按顺序重建请求，散列匹配才复用已完成决定。预留未完成可能是发送前崩溃，也可能已发未收到结果，一律停止。超时进入 blocked，不允许自动重发。明确的非法响应也停止，保留失败原因。现有人工协调接口尚未接入此 Journal。
4. 数值、分解、来源和呈现沿用 explore。最终仅保存完整结果承诺摘要。read 重新检查身份，重跑确定性只读聚合并重建请求、父引用、证据与呈现，比较整份结果摘要。不会重调模拟模型。此处的 receipt 是授权聚合结果散列，未生成独立的 PersistentStepReceipt，Worker receipt_count 为 0。重复聚合会增加读取成本。无自由文本生成，当前仅测试受限结构与模板。
5. 参考 [持久执行与幂等](https://docs.langchain.com/oss/python/langgraph/durable-execution) 的恢复原则，沿用已有运行时。单靠幂等键无法判定外部请求是否生效。未来真实调用必须另行绑定全局累计账本、提供方身份、逐次授权、未知状态人工协调及不可变 Receipt。没有把旧 Planner 限制提高到四次。

## 验收与限制

在原分支执行 analytics-agent-env/bin/python -m unittest -v tests.db.test_discovery_durable。独立临时 PostgreSQL 库 7/7（6.463 秒）。明细见 [测试](../tests/db/test_discovery_durable.py)。

|注入或场景|硬判结果|
|---|---|
|真实授权聚合及重读|收入差值 40，来源一致，授权上下文修订不符拒读|
|四轮分解及重复提交|同一执行、四次预留、零费用，拒绝同键异问和数据变化|
|预留提交后抛错|模拟发送数为零，接续后拒绝重发|
|首个决定提交后抛错|接续复用，总计四次，无重复预留|
|超时|只发送一次，后续不发布|
|额外字段|拒绝，检查点不留自由文本|
|摘要损坏|读取检查点失败|

崩溃注入用异常中断并主动释放租约。真实行锁与过期接管另见[租约实验](discovery-v1.md)，尚未覆盖进程强杀并跨主机接管。已有完整隔离套件 468/468 在新增文件前发现测试，七项独立执行，不合报为一次全套。最终 analytics-agent-env/bin/python -m unittest discover -s tests 为 659/659（17.088 秒）。付费调用 0，历史预留 USD 0.245。旧 05e 与决策 v2 FAIL、05c 待办保留。

学习检查：预留已提交而响应未落盘时为何不能直接重试？验证结果摘要与重新核实授权分别防止什么错误？重算和保存独立回执的审计及延迟成本如何权衡？

[EAC-REVIEW-01](review-fencing.md) 补充第二锁及写入后过期拒绝、预算和回执回滚测试。零号 Shell 终态元数据验证与 read 的完整证据重算分开，不能以 Worker 成功绕过授权重读。

## Discovery Journal v2 · 独立回执与中断恢复

本节更新前述 v1 的本地能力。基于 f4a9bb3 预先封存的[恢复判据](../eval/datasets/contrast-v1/recovery-gate.json)。不新增表、外部入口或真实调用。生产关闭。只接收服务端合成数据适配器。旧运行身份与同键新请求冲突时拒绝新建，已写 v1 的 Journal 不自动转为 v2；保留历史版本供隔离审计。版本切换不授权重发或清账。

### 写入与读回

- backend/discovery/durable.py 的 CheckedSource 在通过授权后执行只读聚合，复核身份和源散列格式。backend/discovery/receipts.py 的 EvidenceMixin 将每个成功的 series 或 split 对应到 aggregate_轮次。step_receipts 独立记录输入散列、来源散列与矩阵摘要，HMAC 绑定执行、请求身份、Shell、轮次、决定和输出。与 completed_step_ids 和累计工具计数同一事务，沿用 CAS、令牌、行锁及最后写入后复核。组合计算仍由两条来源派生，组合本身不增加工具回执。
- 终态、恢复及读取核对独立记录集合。已完成的执行要求所有探查都有对应回执，缺失、多余、替换、摘要变化均拒绝。授权重算时再次比较来源、矩阵和整个结果承诺。原 Worker 的 receipt_count 现在反映成功的聚合数。已提交的模拟决定不再发送；进程中断前未提交的纯读取可能重算。工具计数反映提交的逻辑探查，不含额外核验读取。不能将这一设计移用于有副作用的外部工具。HMAC 依赖可信服务器密钥，不能抵御密钥泄露或整个数据库回滚。
- 预留结果未知时以 blocked / outcome_unknown 和同一事务的 ambiguous 回执停止。UnknownReview 仅允许服务端绑定的审核主体检查终态，按执行、快照和主体绑定票据。从可信回调核对该执行、票据及决定对应的证据散列，写入 reconciliation_events 并复核权限。并发同一决定仅一条记录。相反决定、缺失证据、审核期间撤权均拒绝。confirmed_succeeded 表示外部结果经人工确认，原响应仍不可用；两种裁决都不会重发、生成答案、退还预算或改变原失败状态。尚未对接真实身份、证据库、审核界面或付费账本。

### 验收

tests/db/test_discovery_recovery.py 使用单独 Python 解释器连接一次性 PostgreSQL。仅子进程在指定边界调用 os._exit(73)，不执行 finally 或主动释放。父进程确认退出码及模拟发送数；非终态先验证原租约仍有效且强制接管被拒，再等待实际一秒 TTL 到期，由新 Worker 取得更高令牌并拒绝旧令牌。

|中断点|每轮三次的硬判|
|---|---|
|预留提交，模拟发送前|零次发送，保留预留，阻断|
|模拟发送后，未记录结果|累计一次发送，阻断|
|首个决定提交后|累计四次，复用决定|
|回执插入后、检查点写入前|事务回滚，接管后总计两份有效回执|
|回执和检查点提交后|接管复核既有回执，不重复累计|
|终态提交后|直接授权读回，不再调用模拟器|

首轮 3 个测试方法通过，含 18 次进程退出。补充审核期间撤权、版本冲突和来源格式约束后再次执行。合并 5 个恢复测试、原 18 项与 EAC-REVIEW-01 九项，共 32/32，59.314 秒。真实授权聚合脚本复核两份来源、重复读、撤权和 Journal 不变。见[最终执行摘要](../eval/datasets/contrast-v1/recovery.txt)。测试不覆盖数据库进程掉电、跨机器时钟偏差、真实供应商对账或人为接管操作。

学习检查：为何只读聚合可重算而未知调用不能自动重发？若复核外部调用成功但无法取回原响应，为什么不能发布答案？

## EAC-SEM-04 隔离库回执诊断

首次执行 analytics-agent-env/bin/python -m unittest tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery tests.db.test_dynamic_worker_runtime，27 项用时 93.307 秒。test_independent_receipt_integrity 的 corrupt、move、extra 均在 LocalDiscovery.read 遇到 not_published。单独复测 1/1，3.822 秒。原套件不改动重跑 113.451 秒仍有两处错误，extra 出现 not_published，另有 test_bad_source 建立合成数据时触发 parse_timeout，尚未进入聚合断言。完整失败日志保存在本机。没有证据表明损坏回执获准发布。

Worker 失败结果同样可能从持久化表读出两条回执。原用例仅检查数量，无法证明执行已提交终态。前一子例异常又跳过下一次创建执行的语句，可能将问题带到后续子例。原记录缺失 Worker 结果，不能把最初未完成归因为具体租约、锁等待、调度或其他错误。未复现原始底层诱因，仍需监测。

tests/db/test_discovery_recovery.py 现在为删除、篡改、移植和额外回执分别创建全新执行。变异前要求两条回执、Worker 完成、快照完成、授权重算可读，失败仅附带结果、安全码、心跳计数、检查点版本、回执数和状态。变异后仍要求 discovery_receipt_invalid，外来回执来源和未修改控制均应继续可读。另在终态前注入中断，确定性证实即使有两条回执也必须拒绝发布。该注入说明存在这一状态，不能反推原故障成因。没有修改 Worker、解析时限、1 秒租约、Fencing、CAS、预算或重发规则。

学习检查：为何已提交的步骤回执不能替代整个执行完成的证明？为何每个篡改用例都要先验证独立的未篡改控制？

修复后使用相同解释器。-m unittest tests.db.test_discovery_recovery.Recovery.test_receipts_alone_do_not_publish_after_interrupted_finish tests.db.test_discovery_recovery.Recovery.test_independent_receipt_integrity 2/2，3.529 秒。上述四模块联合 28/28，64.106 秒。独立回执测试随后连续三次串行 3/3，8.944 秒。-m unittest discover -s tests 离线 727/727，16.878 秒。本轮隔离库仅运行相关模块，未重跑全部数据库套件。

## SEM-06 期间的租约回归

使用 analytics-agent-env/bin/python -B -m unittest tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery tests.db.test_dynamic_worker_runtime。首轮 28 个测试方法，107.054 秒，两个方法共三个子例失败。独立回执 corrupt 控制准备阶段和 _insert_evidence 进程中断后恢复的重复 1、2 都出现 lease_lost / dynamic_stale_fence。前者心跳 1、版本 11、两份回执、running，后两者心跳 0、版本 12、两份回执。保留本机原日志 eac-sem06-db.HJ6orq。没有证据表明篡改的回执被接受。

诊断启用 dynamic_postgres_store 的时间、归属变化布尔值和版本差。原回执用例单测通过，但可观察到多个同所有者、同围栏、版本差 1 的续约冲突。背景读版本与续约之间，控制器可持续先提交。新 tests.db.test_discovery_progress 在真实隔离库固定 1 秒租约，禁用背景线程的直接调用每轮推进 270 ms。原代码在第四轮过期 80 ms，所有者、围栏和检查点版本均未变，红测明确拒绝。该路径可独立复现，不足以还原历史三次失败各自的调度与锁等待。

LocalDiscovery 在已授权进度边界复用 progress_heartbeat，沿用三分之一租期触发、当前快照 CAS 和原有过期复核。无重试、不增加租期、不改变调用预算。纯读重放不续约。单次阻塞跨过期、调用中被接管仍拒绝，未知结果不重发。后台心跳仍负责阻塞段。控制器协作续约不纳入 Worker 后台心跳计数。

诊断期间用标准输入启动 unittest 导致 spawn 找不到 <stdin>，31 个方法中 5 个解析夹具启动错误，另 26 个通过。保留 eac-sem06-progress.b3tavr。这次错误有明确入口证据，不能替历史解析 worker_failure 定因。改回标准模块入口，未改解析配置。

学习题：为何控制器提交了检查点，仍可能没有一次成功的后台续约？什么情况下进度边界也必须拒绝写入？

标准入口在首轮四模块后加入 tests.db.test_discovery_progress tests.db.test_review_fencing，串行 40/40，76.398 秒，覆盖原子例、18 次进程退出、真实锁等待、撤权、CAS 与终态。完整离线 -m unittest discover -s tests 761/761，19.600 秒（含同期开发中的 19 项决策测试）。未运行全部数据库套件。
