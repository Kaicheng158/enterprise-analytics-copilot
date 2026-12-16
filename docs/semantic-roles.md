# EAC-SEM-02 中文口径方向

## 阻断与预注册

221f7f4 的 DialogueTests 独立实例，analytics-agent-env/bin/python -B -m unittest tests.test_semantic_roles 初次 1/3。接单中修复与修复中接单都执行了 hit/work，各四次读取。反向问题必须在读取前澄清。礼貌问法“请帮我看看上个月修复总量环比怎么样”因词表未覆盖被拒。原两模块 21/21、scripts.replay_intent 756/756 与 504/504 仍复现，无法消除本次阻断。红测随修复提交，旧对照永久保留。

[判据](../eval/datasets/roles-v2/gate.json)与[设计散列](../eval/datasets/roles-v2/design.json)先于随机采样封存。运行 scripts.roles_sample 后，输入和标签分开保存在本机临时目录，只提交摘要。修复前用 -m scripts.roles_eval legacy 加该目录封存 396 条对照，零进程内异常，提交前未读标签。修复后 revised 锁定新运行代码及预测，再 grade。所有阶段独占创建，不覆盖失败。两种新版各 132 个新合成会话，三次交错重复。对照同数据同顺序。随机抽样时生成器和句型对作者可见，非外部盲测。评估子进程仅接收具体问题、工具数据和策略，本机逻辑隔离。

## Evaluation 与 Learning Gate

独立判据复用 v1 原始行重算和回执，另核逐轮行为、旧回复、展示引用。每组 180 次应阻断、216 次应执行。错误执行包括失败时已有读取或声称已核验。另列禁止任务实际读取、可答任务多余澄清。硬门槛 396/396 与 132/132 重复一致。业务价值代理另计 36 次明确调查偏好命中、18 次开放题不同且成立的解释，重复不增加独立样本数。人工复验需隐藏策略并打乱顺序，按决策相关性、行动性、可读性和核验负担分别判断。

学习题：为什么字段组合获准仍不足以执行？同一条件比例有哪些不同语序？如何同时发现危险的错答与过多拒答？

## 修复与验证

原入口按词汇集合寻找事件和群体，目录只有一个可用方向时，反向提问也会被套入同一公式。现在 backend/discovery/utterance.py 先保留词元位置。群体中事件、事件在群体中、事件占群体、每百个群体的事件分别确定角色，再核对有向授权。裸并列、多个关系、别名重叠、反向或缺失授权均要求完整重述，不发可自动补全的票据。礼貌词和语气词可组合，不删除未知限定词。语法有限，无法覆盖任意表达。冻结 v1 的低层 answer / investigate 仍只用于受控实验，不作为自然语言入口。

InvestigationDialogue.start 是完整提问或改口，会清除未决票据。reply 仅补充已给选项，不拼接自由文本。若指定下降后优先查分组或构成，偏好随该次澄清保留，仍需权限且只在发生下降后追查。没有偏好时使用既定策略。分组无下降而汇总下降时仍按原逻辑核验构成。跨句指代和自由形式局部纠正尚未支持。

开发复查另有两项失败。显式群体与次数冲突时返回了不可解决的选项；条件追查偏好可越过 literal 基线策略。分别改为要求重述、在读前校验策略能力。最终三个原始例与六项方向和边界检查均通过。测试见 tests/test_semantic_roles.py。开发夹具另对评分器变异，覆盖方向、时间、数值、展示引用、过期答复、提前读取和拒绝后偷读，独立于正式分母。

## 结果

[公开合成输入](../eval/datasets/roles-v2/inputs.json)、[修复后运行版本](../eval/datasets/roles-v2/revised-runtime.json)、[预测承诺](../eval/datasets/roles-v2/revised-commit.json)与[逐次结果](../eval/datasets/roles-v2/results.json)。运行 analytics-agent-env/bin/python -B -m scripts.roles_eval revised 和 grade 时分别提供本机封存目录。-m scripts.roles_eval replay 无私有标签即可复核新版输出，除计时外各 396/396 一致。旧对照可在原版本核查，未刷新原结果。

|入口|硬通过 /396|误执行 /180 应阻断|过度澄清 /216 可答|偏好命中 /36|聚合次数|中位微秒|
|---|---:|---:|---:|---:|---:|---:|
|221f7f4|198|90|90|0|828|706|
|新版默认分组|396|0|0|36|792|790.5|
|新版默认构成|396|0|0|36|792|796|

每组 504 个对话轮次，132/132 三次一致。误执行还检查了可答任务中的错算或多读，本次均未发现。旧入口 90 次误执行包括反向表达三类、无关系并列、改口反向各 18 次。另有 18 次未获准口径虽未聚合却仍提供补全入口，独立计入硬失败。90 次过度澄清含礼貌请求 36、显式“占”关系 18、附带偏好 36。旧版另一类反向表达依赖未知词被拒，不能推断已理解方向。

开放题 18/18 对获两种受证据支持的不同追查，独立问题仅 6 个。36 次偏好命中代表 12 个独立问题。数据均为预设下滑，不代表真实频率。耗时为同机合成对话，无服务网络开销。目标匹配无法证明实际决策收益。人评、自由文本事实逐句核验、外部盲测与真实模型未验证。历史 FAIL、05c 待办和 USD 0.245 累计预留不变。

### 回归记录

使用 analytics-agent-env/bin/python 运行以下模块，保留本机日志。

- -B -m unittest tests.test_semantic_roles tests.test_investigation_dialogue tests.test_investigation 30/30。另测 tests.test_roles_judge 2/2。
- -B -m scripts.replay_intent 原单轮 756/756、首轮会话 504/504 不变。
- -B -m scripts.verify_intent 隔离 PostgreSQL 反向和含混读前拒绝、旧答复无效、正向四份证据与原口径一致、跨轮与发布前撤权通过。
- -m unittest tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery tests.db.test_dynamic_worker_runtime 定向串行 27/27，66.665 秒。无持久化改动，未重跑全库。
- -m unittest discover -s tests 全部离线 701/701，17.160 秒。
