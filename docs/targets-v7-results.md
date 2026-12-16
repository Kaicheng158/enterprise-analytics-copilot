# SEM-07 追问与证据充分性

[冻结判据](targets-v7.md) · [入口](../backend/discovery/targets/__init__.py) · [本地演示](../scripts/demo_decision.py)

TargetDialogue 延续服务端短会话。语义词元分解目标、单位、排除、方向和证据要求。未识别条件不能默默扩大范围。达标次数取 v6 精确情景等值的上整，百分点用原分母算，已达标组不参加正缺口排序。最容易、净收益不能由算术直接决定。只有明确询问达标难度、存在未达标组且服务端为该目标配置了容量字段，才额外核验可调整次数上限。上限不代表干预效果。维持既有授权复核、缓存边界和只读限制。

演示命令为 `analytics-agent-env/bin/python -B -m scripts.demo_decision`。原七轮后恢复时间顺序。问「哪个组离目标最远」时，g_a 和 g_c 各差 50 个百分点。若固定当月分母，分别至少要增加 5、200 次，g_b 已达标。问「哪一组最容易达标」时，指出 g_a 所需次数最少，但实际难度需资源和干预证据。无容量授权时不额外查询。v6 抽阅仅为非正式反馈，两个版本独立人评都尚未完成。

## 首轮 HOLD

使用同一解释器运行 scripts.targets_eval seal、grade、replay。首轮 96 题，各 3 次，576 个追问轮次每臂。两臂预测各 288/288 重放一致、96/96 三次稳定，包括错误。初次盲评材料由 scripts.targets_review 生成，96 题 187 份不同回答。模拟器是确定性程序，未调用模型。

|指标|v6 对照|v7 首轮|
|---|---:|---:|
|硬门槛|0/288|261/288|
|误答轮|0/576|24/576|
|可答未答轮|432|0|
|无效澄清|477/486|0/486|
|精准澄清|0/54|39/54|
|正确部分回答轮|0|102|
|读取总量|840|1170|
|总读取 / 合格会话|无定义|4.48|
|本地中位 / P95 ms|1.219 / 2.408|1.666 / 3.690|

旧版只作为同输入参照，缺新字段且多拒答，不能据此推断通用正确率。旧版未按要求终止的 36 轮标为 leak，表示未满足失效契约，不能据此认定数据外泄。首轮五道过滤范围问法未进入专门澄清分支，共 15 次。另四道复合问法将可行性最近排序带入独立目标缺口和下轮次数，共 24 个错误轮，12 次会话失败。固定结果保留。

开发夹具首次 36 项中两项失败，分别为开放式收益措辞识别和容量不足以证明收益时未附此前回执。修复并补充原演示连续性后，-m unittest tests.test_targets tests.test_decision tests.test_decision_judge 为 37/37。完整离线 -m unittest discover -s tests 为 779/779，26.411 秒。v1 至 v6 原冻结重放全部一致。scripts.verify_targets、verify_decision、verify_intent 在隔离库通过。-m unittest tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery tests.db.test_dynamic_worker_runtime tests.db.test_discovery_progress tests.db.test_review_fencing 为 40/40，83.796 秒。没有重跑全库。

学习检查：当目标距离和实施难度同问时，谁决定距离的排序方向？为何不能以减少澄清来抵消误答？历史实验 FAIL、v4 HOLD、解析异常跟踪、05c 长链待办和累计 USD 0.245 预留保留。未付费、未外发客户数据、未上线。
