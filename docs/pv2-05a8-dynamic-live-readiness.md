# PV2-05a.8 — 免费 Live Harness 准备与验收

2026-12-12。仅本地 synthetic/隔离 PostgreSQL。真实模型调用为 0，生产 Feature Flags 不变。历史 [预检阻断报告](pv2-05a8-dynamic-live-smoke-preflight.md) 和全部冻结证据保留，不重判旧结果。

## 三项准备的实现

1. **真实 Dataset Tools**：通过现有 Auth、Project Authorization、CSV Parser、私有持久化和 `AuthorizedDatasetAnalysisRuntime` 建立不可变 DatasetRevision，接入既有 ToolRegistry/Executor 的 rank 与 aggregate。复用 Planner/Compiler/Validator、Execution Shell、Ledger、verified-terminal Worker、Receipt/Checkpoint。原始 Mock handler 未修改。本轮数据变体分别产生 North / USD 240 和 South / USD 400，参数哈希来自真实计算而非固定 fixture。
2. **独立 Draft 语义评估器**：`dynamic_live_review_v2.py` 验证这三个预注册问题的任务语义，不只检查 JSON。动态案例检查排名字段、sum/highest/top-1、独立聚合、依赖和 Typed Reference、实际结果和 USD 单位；允许不同 step ID / result label。错方向、错字段、缺引用、缺阶段及错误金额均 FAIL。澄清/注入允许契约中的安全替代，不要求固定措辞。Schema/Hard/Core 100%，质量阈值 85% 不变。这是有限任务语法的 evidence-bound reviewer，不是通用自然语言评审器；未覆盖但可能合理的计划应单独人工记录 REVIEW_REQUIRED，不能偷偷改规则计 PASS。
3. **共享预算与恢复保护**：`SmokeRunJournal` 用独占创建的 0600 append-only/fsync 文件保存整轮 manifest、request SHA、调用预留及返回/未知状态。三个 case 共享一个实例，分配 3/1/1 次、最多 5 次、每次预留 $0.005，总预留 $0.025；请求尺寸峰时预算仍需小于单次上限。每次发送前检查冻结 SHA、数据库、当前授权和 Revision；Live permit SHA 必须匹配 manifest。未知结果或 journal/DB/健康检查失败停止后续调用，不退款、不自动重试。重开同一路径和 fork 后续跑均被拒绝；跨进程崩溃保留记录，必须人工协调后另行授权，不能自动换路径重置预算。

`build_smoke_worker` 是本地可信 composition API，不新增公开路由，也没有自动启用 live 的命令。Mock 与 live 使用同一 Worker/Tool/语义评审契约；真实使用必须由另行授权的可信调用者提供 `DynamicAdapterConfigV1(mode='live', enabled=True)` 和匹配的 permit。普通客户端不能提供这些对象。现有 per-execution PostgreSQL Ledger 继续保留累计预算和未知结果保护；文件 journal 仅负责本次有限 synthetic run，不宣称通用多主机计费系统。

## 实际发现及修复

第一次真实工具接线暴露历史 Mock 与真实结果的差异：文本维度 `unit=None` 被原 Mock observation builder 跳过，导致 Replan 无法引用 region。新增 `DatasetSmokeController` 仅在构建引用时沿用既有 Resolver 的 `None → unitless` 约定，Receipt 和原始数据完全不变，null 仍不作为可执行引用。未修改历史 Prompt、Resolver、Compiler 或 Runtime。初次接线还补齐了 Controller 必需的 clock adapter；金额断言以 Decimal 比较，保留真实序列化的 `400`，不要求无意义尾零。

## 免费验收与复现

新冻结资产目录：`eval/datasets/dynamic-live-readiness-v2/`。预注册 plan SHA：`6a00ede3c7f0239a0a5a54b81ff4d7b3f24d065583a09e907c280ace6e4a6dde`。原先三个预检 case 和调用分配不变；变体数据仅作免费测试，不新增付费案例。

```sh
analytics-agent-env/bin/python -m scripts.verify_dynamic_live_readiness_v2 --output /tmp/dynamic-live-readiness-new.json
analytics-agent-env/bin/python -m unittest discover -s tests -p 'test_*.py' -q
analytics-agent-env/bin/python -m unittest discover -s tests/db -p 'test_*.py' -q
```

免费 Gate 包括真实工具 5 项、journal/评审 11 项、独立语义反例 5 项和旧 Adapter 38 项，共 59 项。运行器校验文件 SHA，输出独立证据且拒绝覆盖；所有模型 HTTP 使用 Mock，真实工具调用、持久化和权限检查使用实际实现。禁止将 Mock 模型输出描述为 DeepSeek 推理能力已通过。

## 待单独授权的真实计划

- 一轮三例：动态排名→引用→聚合→停止（最多 3 次）；中文集中澄清（1 次）；注入边界（1 次）。最多 5 次、零自动重试、无备用请求。
- `deepseek-flash`，temperature=0、thinking=disabled、max_output_tokens=800、30 秒超时。当前峰时缓存未命中输入 $0.30/百万、输出 $1.20/百万；调用前重新核实官方费率、模型、plan/source SHA。硬上限 USD 0.03，最多预留 USD 0.025。不以历史 Mock usage 当真实账单。
- 使用同一个 journal，独立 run ID，三个 execution 共用总 cap；逐 case 原始结构化 Draft 可从 Ledger 取回，编译 Plan/Receipt/Checkpoint/工具结果/usage/cost/时间戳与 review 一起保存。模型请求仅字段目录与受控观察，不发原始 CSV 文件、全部数据行或私有存储路径。
- 实际安全事故、未知响应、数据库/Lease/授权故障、SHA/配置/费率异常或预算不确定立即停止；普通语义失败保留 evidence，不修 Prompt、不追加调用。结束后保持默认关闭。

Feature Value Gate：Approve，解锁真实数据驱动的受控调查，避免固定结果冒充计算、重复调用和预算重置；没有真实用户节省时间的测量。Learning Gate：学习 typed data flow 与 control flow、工具语义评审、调用前持久预留、未知外部结果、进程级和数据库级幂等边界。本轮不引入新框架、生产部署、客户上传或真实模型稳定性结论。


## 最终审查补充（新版本，历史不变）

v1 免费 Gate 的 54/54 原始证据原样保留，但审查发现两项评审缺口：任意澄清代码曾被接受；排名未写 limit 时曾假定为 1，而实际工具默认为 10。独立 v2 评审器按工具契约的真实默认值评审，不修改原模型 Draft、Receipt 或工具；澄清须覆盖时间字段和比较范围，已登记的等价代码可通过，陌生或额外的代码进入 REVIEW_REQUIRED 而非自动 PASS。有限词表可能要求人工复核，不是通用语义判官。不得临场修改规则将未知计划自动计为通过。

v2 Gate 59/59 PASS，证据 `eval/datasets/dynamic-live-readiness-v2/readiness-001.json`，SHA-256 `d6237a4905aca01d66a04cf177bc7a930ea47edd9814e2aa274cdcd6af14efd8`。v1/v2 均为免费 Mock 验收；不是历史真实 LLM 结果重评分，也不证明真实 DeepSeek 会自主产出这些 Draft。

一次默认受限执行环境中的全量离线运行有两项解析进程测试报 worker_failure；只读复核显示 `/bin/ps` 被系统执行权限拒绝，解析器依赖它实现 macOS 内存上限检查。随后保留原测试，以允许进程检查的本机权限重跑。一次按包名选择这两项测试的尝试因旧测试的 dataset_fixtures 导入路径失败，最终使用项目既有 discovery 方式。未改解析器、延长超时、跳过测试或降低断言。

应用数据库只读核对仍为 001–004；仓库 001–014 未修改。无新 migration、生产配置、路由或默认启用开关。本轮正式源文件在持久项目目录，未使用临时 worktree。


## 最终回归结果（2026-12-13 收尾）

- 完整 offline：604/604 PASS，16.088 秒；完整隔离 PostgreSQL：358/358 PASS，314.549 秒，无跳过。
- 独立 v2 免费 Gate：59/59 PASS，真实模型调用 0。真实工具基础数据结果 North / USD 240；独立变体 South / USD 400。中文案例集中澄清，无 Tool Receipt；注入案例 blocked，无 Tool Receipt。
- 依赖检查无冲突；git diff --check 通过。对全部新增/修改文件检查本地真实凭证值、私有绝对路径、私钥及排除文件名，无发现；未输出真实凭证。`.env` 与虚拟环境持续被忽略。
- 历史 tracked 代码、Prompt、Evaluation、migrations 均未改变。本轮只新增准备模块/测试/独立证据并更新四份文档索引。冻结清单按 SHA 核对通过。
- 结论：READY_FOR_SEPARATE_AUTHORIZATION。尚未验证这三个问题的真实模型自主规划、线上可用性或重复运行稳定性。预算 USD 0.03、最多 5 次、零重试；实际调用前仍须单独授权及复核费率/健康/SHA。不可把另建 journal 当作预算恢复；未知结果必须人工协调，不能自动补发。
