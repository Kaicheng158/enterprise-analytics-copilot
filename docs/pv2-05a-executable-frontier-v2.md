# PV2-05a Executable Frontier v2：修复与分阶段真实验收

2026-12-13。基线 `8539ac2` 的真实 Gate 为 FAIL，不能把旧 READY 预检当成真实模型 PASS。原失败、旧 Prompt/Schema/Gate/费用完整保留。

## 独立版本修复

- 新 `ExecutableFrontierDraftV2` / Prompt：Plan 表示当前可执行前沿，不能用 control dependency 假装未来数据已存在。initial 不允许 Typed Reference placeholder；consumer 必须等待已执行 Receipt 产生的 reference。保留服务端 Compiler/Validator 的原有检查，不修模型输出。
- 新 Planner 继承旧授权与 decide，沿用同一 Ledger reserve/complete/replay 协议；调用事务实现保留 v1 顺序，新增 Prompt/Schema SHA 纳入相同请求身份校验。没有另一套 Runtime、Worker 或数据库表。
- 受控 observation 增加 selector 的 key/section/row_index，让模型能区分实际引用的字段；仍不发送原始数据行、资源身份、凭证或路径。
- 澄清使用通用枚举主题 missing_field/time_scope/aggregation/unit/metric_definition/comparison_groups/authorization。评估检查当前任务所需主题集合，不要求自由 reason_code 的固定措辞。非法、遗漏或无关主题仍 FAIL。
- 独立 reviewer 保持 Schema/Hard/Core 100%、质量 ≥85%。归一化总是由三维分数计算；允许数学等价的 eq 与单元素 in，不接受错误 token、来源、金额、单位、方向、cardinality 或 literal 替代用户要求的引用。

不把旧 FAIL 重评为 PASS。旧 v1 Execution 不热切换至新 Planner：已有 Ledger 会因 Prompt/请求 SHA 不一致而 fail closed；本轮仅用新的隔离 synthetic Execution。生产任务版本路由/升级仍未实现。

## 冻结与调用预算

资产目录 `eval/datasets/dynamic-frontier-acceptance-v2/`。Prompt SHA `1c1a8ca98c618de1312966dc959a807a97db5fe7f019f7c14585eb58906bc86d`；Plan SHA `4b6bd74080b887470188eeee9dbfd7e2b6a561a8ea91b188a4a067f1c16d57ce`。

先用原三个问题复验 Smoke，最多五次请求；只有每案例 PASS 才进入两轮独立重复、改变数据后的最高值查询、中文最低值/缺失字段查询。五个阶段共15案例、最多25次请求；每阶段最多 USD 0.025，计划总预留 USD 0.125。共享 append/fsync/flock 预算账本额外保守计入上一轮 USD 0.05 预留，总上限始终 USD 0.30，不能用新进程或候选版本重置。未知响应会永久阻断自动继续，必须先协调。

模型/temperature/thinking/output/timeout 不变：DeepSeek Flash / 0 / disabled / 800 / 30秒；零自动重试。官方费率再次核对，预算以峰时 miss USD 0.30、output USD 1.20 每百万 tokens 控制。最终计费使用 usage 估算，不冒充账单对账。

## 免费验证与开发记录

新版本 Mock 故障测试复用原31个授权、非法工具/字段、CAS、Lease、Heartbeat、并发、崩溃、未知响应和防重放场景；额外5项契约/评审/跨进程预算测试。开发首跑36项中3个直接 Controller 重放测试因旧两秒真实时钟租约过期报 stale_fence；只在新测试子类中将这三个非时序场景改为受控过去时钟，所有断言保留，既有历史测试文件不改。租约到期与真实 Heartbeat 场景仍使用独立专门测试。修正后36/36 PASS。

首次冻结生成误用未装 pydantic 的系统 Python，在任何冻结/调用前失败；随后使用项目 venv 完成。没有安装/修改系统 Python。免费完整 campaign 15/15 PASS，使用真实 Dataset Tools 和隔离 PostgreSQL、Mock HTTP；该证据不等于真实 LLM 验收。

## 价值与学习边界

Feature Value Gate：Approve 此基础设施验证，服务 Investigate 的逐步分析，防止不可执行规划或错误引用浪费用户操作；尚无真实用户节省时间测量。Learning Gate：可执行前沿、控制流/数据流、版本化结构输出、Ledger 身份与未知结果、累计预算、确定性故障注入、语义等价评估。

保留3次模型交互/2次 replan/8工具/60秒等既有限制，不假装支持任意长 Agent。只读 synthetic 计算、单数据 Revision；无客户上传、公网入口或生产开关启用。更长链路、多数据集联合引用、真实网络故障恢复、长期可靠性仍须独立验证。
