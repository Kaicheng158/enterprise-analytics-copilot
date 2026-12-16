# EAC-SEM-05 比较参照继承

5bd8887 的 fresh() 先问前一个月修复总量是否比上个月高，得到 2025-11 比 2025-12 高 12 次。追问“为什么高”却按自然时间下降否定前提，追问“为什么低”反而给出分组解释。“反过来呢”未识别。这组开发反例和原 v4 HOLD 均保留。

先封存[判据](../eval/datasets/reference-v5/gate.json)、[独立评分器](../eval/datasets/reference-v5/judge.py)和[设计摘要](../eval/datasets/reference-v5/design.json)。analytics-agent-env/bin/python -B -m scripts.reference_sample 分离合成输入与本机私有标签。-m scripts.reference_eval run old 加本机目录，修复前封存两个分层原始输出。首次预检误用旧 360 条专用执行器，216 条在条数校验失败，未落盘预测、未接触标签。原执行脚本和运行锁移入 preflight 保留，适配器按已锁定的交错序列严格核对条数，沿用同一批输入、同一应用、相同判据、同一评分器，执行器纳入新版运行锁。

候选 run 分别锁定代码和两组输出，再 grade，独占写入。每层六套合成词表、三次乱序重复。分组优先和构成优先各要求参照 216/216、贡献 72/72，分别 72、24 个不同问题链。生成规则作者可见，标签不进入预测进程，独立人工价值未验收。

参照以主语期减参照期核验。显式时间线和反向比较可切换方向，改分母需重算，视角切换不重读。贡献按各组对总体差额的带符号贡献核验，必须与总体严格对账。机器结构性指标与独立用户偏好分开。学习题：为什么时间线下降可以同时支持前一个月更高？组内变化最大的组一定是总体差额贡献最大的组吗？

## verify_intent 子进程复查

收到原 worker_failure 报告，未找到可核实该次底层异常的日志。原版 -B -m scripts.verify_intent 隔离库合成复测 1 次通过。backend/datasets/service.py 的 worker_failure 是本地解析父进程对未分类异常的统一错误码，与分析任务 Worker 的租约状态分开。保留公开码，增加固定阶段和类别，不包含异常文本、源数据、路径、标识或凭据。scripts/verify_intent.py 仅在原码出现时补充打印这两项，仍抛出原失败。无重试，未更改时限、资源防护或授权。

以 analytics-agent-env/bin/python -B -m unittest discover -s tests -p 分别运行 test_parse_worker_diagnostics.py 和 test_dataset_parsing.py。六种父进程故障注入 1/1 方法、解析套件 26/26。启动、内存查询超时、空内存样本、轮询、读管道 EOF、解码均可产生同一公开码。诊断后 -B -m scripts.verify_intent 连续两次通过。未复现原故障，不认定具体根因或解除历史 HOLD。

## 比较参照和证据追查

开发红测初始 4 个方法均未通过。前一版把追问方向直接乘以时间线差额，忽略上一轮比较的主语和参照顺序。backend/discovery/reference.py 与 dialogue.py 现在从服务端计划读取顺序。问前一个月是否比上个月高，之后问“为什么高”，先复述 2025-11 比 2025-12 高 12 次，再标出按时间先后观察到的组别下降。即使上一问问的是“低吗”且答案是否，下一轮也根据已核实的差额判断，不继承“否”。

“反过来呢”交换参照，百分比重新选基数。“按时间顺序看呢”切到后一期相对于前一期。明确主语或“以某月为基准”只能从当前两期选择。更正环比或同比时重算两期，延续早期或晚期作为主语的角色，不把未列明的月份插入当前比较。显式更换基准不沿用旧的是非断言。缺少有效会话、授权变化或过期时不使用先前证据。

backend/discovery/contribution.py 支持“哪个组贡献最大”等追问。次数按组相减。比例按各月组内事件数除以当月总体分母后相减，乘 100 给出百分点。各项有符号差额用分数严格对账，按总体方向选取同向贡献最大的全部并列组。总体持平无净方向。相对百分比不做这种拆分。引用沿用分组回执，比例另绑定总体分母。复用仅限同会话、同份授权证据。视角切换无须读取，缺少分组证据时按需补读，换时间或分母时清空旧分组并重新授权。没有新增写入、模型或跨进程状态。

## 冻结结果和限制

候选两层分别用 -B -m scripts.reference_eval run 加层名和临时目录锁定预测，再运行 grade。结果见[参照](../eval/datasets/reference-v5/reference/results.json)和[贡献](../eval/datasets/reference-v5/contribution/results.json)。旧对照 5bd8887。单臂参照 684 轮，贡献 216 轮。

|分层与策略|完整会话通过|稳定|额外澄清|聚合数|中位微秒|
|---|---:|---:|---:|---:|---:|
|参照旧版|36/216|72/72|162|540|1079|
|参照分组|216/216|72/72|0|594|1094|
|参照构成|216/216|72/72|0|594|1032|
|贡献旧版|0/72|24/24|126|252|1499.5|
|贡献分组|72/72|24/24|0|324|1660.5|
|贡献构成|72/72|24/24|0|324|1768.5|

重复失败也计入可重复性。旧版先失败的项目包括读取轨迹、否定判断、可见月份及拒答，不能将全部失败归为错误否定。新组读取增加伴随完成度变化，不能直接推断实际延迟或节省成本。此处只验证有界汉语、两个完整月份和封存的合成任务，未验证自由指代、客户环境、业务因果或人类偏好。

原始脚本原样存档，预注册哈希、预测摘要、控制输出和失败不更新。各代 CLI 保留 replay；封存的一次性生成和评分入口保留在对应历史版本或 archive。当前执行器另有[重放散列](../eval/datasets/reference-v5/replay.json)。命令均使用 analytics-agent-env/bin/python -B -m scripts.模块名。

- replay_intent 756/756、504/504。roles_eval replay 各 396/396。time_eval replay 各 360/360。trail_eval replay 原始与修复各两组 360/360，包含原失败。trail_next replay 各 360/360。
- reference_eval replay reference 两组各 216/216，reference_eval replay contribution 各 72/72。旧 v4 门槛仍为 342/360 HOLD，不用新版代替。
- 原语义及参照、贡献定向测试 62/62。扩展 verify_intent 的真实隔离 PostgreSQL 检查通过，包括正反方向、贡献 ±125/11 个百分点、重复追问零新增聚合、发布前与复用前撤权。-B -m unittest tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery tests.db.test_dynamic_worker_runtime 串行 28/28，65.588 秒。未重跑全数据库套件。
- -m unittest discover -s tests 完整离线 742/742，16.927 秒，含独立评审材料检查。历史实验 FAIL、PV2-05c 真实长链待办及 USD 0.245 预留不变。
