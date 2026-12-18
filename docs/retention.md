# US-10 · 单修订过期与删除

2026-12-19 · [L2 补测](retention-recheck.md) 保留首轮 2/12，修复后 12/12，独立复测与用户 UAT 分列。

[L1 冻结标准](retention-gate.md) · 基线 0b8afaf · 冻结 02079e1 · [脱敏运行记录](../eval/evidence/retention-v1/)

## 使用路径

仅限新建的本机合成演示。先按仓库 compose.yaml 锁定的 pgvector PG17 镜像创建独立的回环临时实例，使用空闲宿主端口、临时存储和独立凭据。显式设置五项 POSTGRES 连接变量并核对实例，不复用现有服务、库或环境文件。确认 8796 空闲。

```sh
analytics-agent-env/bin/python -B -m scripts.region_demo --serve-synthetic --with-retention
```

在全新浏览器配置打开 http://127.0.0.1:8796/#login，注册一次性账号。使用程序本轮生成的 sales.csv 或 sales.xlsx。在 Data Library / 资料库创建项目、上传，在 Analysis & Chat / 分析与对话问销售额环比、哪个地区拖累了销售，再回资料库。Settings / 设置可切换语言。普通入口不挂载清理 API。退出演示会回收整套临时夹具，不能据此证明单项清理完成。

在版本保留区核对文件名、修订号和完整修订标识。确认只作用于这一份修订。失效后状态清单只保留编号、标识和状态，不再显示原始文件名或内容。取消不提交。过期与删除都不可撤销。

| 用户操作或状态 | 可读性与持久化 | 下一步 |
| --- | --- | --- |
| Expire now / 立即过期，或到达操作员预设期限 | 拒绝新读，文件和配额保留。用户不需等维护任务执行 | 需要清理时确认删除 |
| Delete files / 删除文件 | 允许直接删除当前修订。先提交禁读标记，随后在同一请求尝试物理清理 | 请求结果不明时刷新核对，不自动重发 |
| Cleanup pending / 待清理 | 禁读，仍计入配额。可能只删了一份，或清理进程仍持有租约 | 原操作结束或租约过期后 Retry cleanup / 重试清理 |
| Cleaned up / 已清理 | 两个私有文件已移除，存储引用已清空，逻辑配额已释放一次 | 刷新仅查状态，无恢复入口 |

无定时清理承诺。审计、去重、清理操作、墓碑、授权与受限执行记录仍可能含原始元数据、检查点、回执及衍生值。删除不清理用户设备上的原件、已导出内容、外部副本、快照或备份，不保证介质安全擦除。已交付给浏览器的字节、截图及其他设备的静置页面无法追溯收回。未评估法规合规、自动保留策略、生产吞吐或用户价值。

## 执行链路与取舍

- [入口](../backend/local_product_facade_app.py) 显式开关、回环连接、测试库名称和临时目录检查仅用于隔离演示。安全边界仍由会话、同源、CSRF、活动所有者、写入围栏和项目内精确修订解析组成。[路由](../backend/product_facade/retention.py) 只接受动作和匹配路径的修订确认。客户端不能提交存储路径、操作号、租约或权限。GET 只读状态，无全局维护入口。
- [PV2-02b](pv2-02b-dataset-lifecycle.md) 保留原状态机和账本，不增加迁移。过期与标记删除时，在同一事务撤销属于该项目与资产修订的全部任务绑定，沿用写入触发器阻止迟到回执和检查点。旧绑定不等同于当前读授权。到期未维护时，列表、元数据、旧合同、工具及任务结果均按数据库时钟复核，禁止改期复活。
- [月报与地区提交](../backend/product_facade/brief.py) 在原子绑定前对精确修订取共享行锁，取锁后再判期限。先提交的任务受随后失效事务约束，后到的提交回滚。采用 PostgreSQL 17 的[行级锁](https://www.postgresql.org/docs/17/explicit-locking.html#LOCKING-ROWS)与[实时时钟](https://www.postgresql.org/docs/17/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT)，避免只看事务开始时刻。读取已完成结果也要复核当前授权和修订摘要，不能只看旧回执。
- [清理](../backend/datasets/lifecycle.py) 复用操作唯一键、项目锁、租约、递增围栏和最终结算事务。进程失联后默认租约 30 秒，重试不创建第二个操作。回收的是源文件与规范化文件的逻辑字节，物理空间回收受文件系统影响。禁读到结算存在间隔，数据库事务无法覆盖文件系统。
- [资料库](../frontend/product-upload/app.js) 确认即清空当前预览、草稿、视图、历史及会话定位，推进选择代次，拒收旧响应。读取与页面切换复核。使用 [BroadcastChannel](https://developer.mozilla.org/en-US/docs/Web/API/Broadcast_Channel_API) 给同账号同源标签发失效提示，只触发本地失效与重新查询。跨设备、不同存储分区或挂起时无送达保证。避免轮询和持久化报告副本，代价是静置页面不能实时得到服务端到期推送。
- 回退时关闭演示开关，禁读判据与历史记录必须保留。禁止回滚已删除文件、复活修订或重置配额。

## 复验与证据

在同一干净的本机测试环境中串行执行。输出文件必须全新。测试各自创建临时库、文件和 Chrome 配置，Chrome 需要本机安装、Node 和空闲回环端口。调试开关仅记录阶段、时钟偏移和允许的错误类别。保留原始脱敏运行记录，仓库只存阶段编号、用时、异常类型和计数。原错误日志不得上传。

```sh
d=$(mktemp -d)
export EAC_LOCAL_TRACE=1
py=analytics-agent-env/bin/python
"$py" -B -m unittest tests.db.test_retention
"$py" -B -m scripts.verify_retention database "$d/l1-db.jsonl"
"$py" -B -m scripts.verify_retention chrome "$d/l1-browser.jsonl"
"$py" -B -m scripts.verify_history chrome "$d/h1-browser.jsonl"
"$py" -B -m scripts.verify_history db "$d/h1-db.jsonl"
"$py" -B -m scripts.verify_views "$d/v1.jsonl"
"$py" -B -m unittest tests.db.test_private_dataset_lifecycle tests.db.test_private_dataset_persistence tests.db.test_product_dataset_upload tests.db.test_project_authorization tests.db.test_monthly_brief tests.db.test_dataset_agent_integration tests.db.test_dataset_analysis_tools tests.db.test_product_facade
node --test frontend/workspace/tests/*.test.js
"$py" -B -m unittest discover -s tests
```

- [L1 驱动](../scripts/verify_retention.py) 按 H1/R1 首份输入独立核对月报和地区差额。每格式两个任务、两个绑定、两次聚合和四份回执。对照同名另一修订、另一项目的相同输入和另一账号。伪造确认、错项目、无 CSRF、无权、非法动作、未标记的重试全部拒绝。诊断中的 metadata 422 对应故意提交的非法动作。
- 删除故障注入只拦截新临时文件的首次移除。单独的真实子进程删除原件后以 73 退出，夹具指定 4 秒租约并核对剩余时间。租约内继续不得抢占，过期后两次 HTTP 并发续清再重复删除，断言一项操作、三次领取、一次完成审计、两个文件消失、占额精确减一次，旧上传键不能复活。受限历史任务和回执仍存在且内容摘要不变。
- [浏览器](../scripts/retention_browser.cjs) 从登录开始，英文桌面 CSV 与简中 390px XLSX，核验具体父子及四个回执、图、预览、取消、过期、拦停后放行的真实历史响应、刷新、删除出错、重试、换版与换号。全过程禁止新聚合，严格三次写入。未独立模拟第二个浏览器标签、跨设备、备份恢复或硬件断电。
- [事务并发](../tests/db/test_retention.py) 在撤销绑定后注入异常，检查双文件、任务与状态均回滚。另将新月报暂停在原子绑定前，直接删除可读修订后再放行，检查无新执行、旧任务已撤权、文件与占额清零。

### 失败与修正

1. L1 浏览器首轮 0/16，两格式的脚本都错误地要求脱敏预览包含地区原文。改为同时核对表格的精确修订标识、文件名、版本号、遮罩和原文缺失，保留授权报告的地区金额和回执检查。原判据、时限与分母不变。第二轮 16/16。
2. 初版 L1 隔离库 16/16、原相关库 75/75，但补测发现在维护前可延长已过期限，且可直接从完成任务的 get 与 final_output 读取缓存。三个补测方法中两个失败，其中缓存方法有两个失败子项。旧合同路径已加期限检查，首测通过。封堵续期和缓存后，原三方法 3/3。
3. 首轮 H1 库 16/16、Chrome 2/16。CSV 已完成两项后触发 239 秒看门狗，退出时临时配置尚未清空，外层记录 OSError。单调时长仅 51.279 秒，同一窗口有本机睡眠和唤醒记录。XLSX 首次上传返回 422，未到项全部计失败。原日志无解析子码，无法断言同因或已消除。补充本地诊断和失败后等待 Chrome 退出，保留看门狗原值。复验使用 macOS caffeinate -i 仅在该命令运行时阻止空闲睡眠。初轮 V1 为 16/16。

### 最终工程复验

| 验收 | 通过 | 证据文件 |
| --- | --- | --- |
| L1 隔离库 | 16/16 → 16/16 | database1、database2 |
| L1 Chrome | 0/16 → 16/16 → 16/16 | chrome1、chrome2、chrome3 |
| H1 隔离库 | 16/16 → 16/16 | historydb1、historydb2 |
| H1 Chrome | 2/16 → 16/16 | historyc1、historyc2 |
| V1 Chrome | 16/16 → 16/16 | views1、views2 |
| 相关隔离库、单独事务竞态 | 83/83、1/1 | checks 中 db2、race1 |
| 前端、离线 | 26/26、970/970 | checks 中 front1、offline1 |

独立验收建议在另一套新建合成实例复跑 L1 与事务竞态，额外关注待清理期间重开、时间边界和跨标签。用户 UAT 另行签收。历史 HOLD/FAIL、PV2-05c 真实长链待办、累计预留 USD 0.245 不变。无模型发送或付费调用。
