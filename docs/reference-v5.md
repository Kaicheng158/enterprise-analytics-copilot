# EAC-SEM-05 比较参照继承

5bd8887 的 fresh() 先问前一个月修复总量是否比上个月高，得到 2025-11 比 2025-12 高 12 次。追问“为什么高”却按自然时间下降否定前提，追问“为什么低”反而给出分组解释。“反过来呢”未识别。这组开发反例和原 v4 HOLD 均保留。

先封存[判据](../eval/datasets/reference-v5/gate.json)、[独立评分器](../eval/datasets/reference-v5/judge.py)和[设计摘要](../eval/datasets/reference-v5/design.json)。analytics-agent-env/bin/python -B -m scripts.reference_sample 分离合成输入与本机私有标签。-m scripts.reference_eval run old 加本机目录，修复前封存两个分层原始输出。首次预检误用旧 360 条专用执行器，216 条在条数校验失败，未落盘预测、未接触标签。原执行脚本和运行锁移入 preflight 保留，适配器按已锁定的交错序列严格核对条数，沿用同一批输入、同一应用、相同判据、同一评分器，执行器纳入新版运行锁。

候选 run 分别锁定代码和两组输出，再 grade，独占写入。每层六套合成词表、三次乱序重复。分组优先和构成优先各要求参照 216/216、贡献 72/72，分别 72、24 个不同问题链。生成规则作者可见，标签不进入预测进程，独立人工价值未验收。

参照以主语期减参照期核验。显式时间线和反向比较可切换方向，改分母需重算，视角切换不重读。贡献按各组对总体差额的带符号贡献核验，必须与总体严格对账。机器结构性指标与独立用户偏好分开。学习题：为什么时间线下降可以同时支持前一个月更高？组内变化最大的组一定是总体差额贡献最大的组吗？

## verify_intent 子进程复查

收到原 worker_failure 报告，未找到可核实该次底层异常的日志。原版 -B -m scripts.verify_intent 隔离库合成复测 1 次通过。backend/datasets/service.py 的 worker_failure 是本地解析父进程对未分类异常的统一错误码，与分析任务 Worker 的租约状态分开。保留公开码，增加固定阶段和类别，不包含异常文本、源数据、路径、标识或凭据。scripts/verify_intent.py 仅在原码出现时补充打印这两项，仍抛出原失败。无重试，未更改时限、资源防护或授权。

以 analytics-agent-env/bin/python -B -m unittest discover -s tests -p 分别运行 test_parse_worker_diagnostics.py 和 test_dataset_parsing.py。六种父进程故障注入 1/1 方法、解析套件 26/26。启动、内存查询超时、空内存样本、轮询、读管道 EOF、解码均可产生同一公开码。诊断后 -B -m scripts.verify_intent 连续两次通过。未复现原故障，不认定具体根因或解除历史 HOLD。
