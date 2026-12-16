# 首份可信简报 · 月度销售额 v1

本机合成演示，默认关闭。对应 [db090ee 审查的下一项任务](product-readiness-audit.md) 和 [c34a36c 预注册](monthly-brief-gate.md)。入口是已登录的独立上传页，解决从 ready 修订到一份可核验的月报。后续[Workspace P0](workspace-revisions.md) 复用本入口。地区追查和全期异常发现仍待开发。没有新增 SEM 版本、在线模型或发布授权。

## 从空库试用

在仓库根目录使用项目 Python 环境和指向本机隔离 PostgreSQL 的原有测试配置。数据库角色须能创建一次性库。以下命令仅监听回环，创建并迁移随机命名的测试库，临时生成会话密钥、私有存储和双格式示例。请勿使用客户文件、真实账号或生产库。

```sh
analytics-agent-env/bin/python -B -m scripts.demo_monthly_brief --serve-synthetic
```

1. 在 [本机登录页](http://127.0.0.1:8775/#login) 注册一次性账号并登录。点击首页的“上传文件或选择已有修订”，也可使用 [独立上传页](http://127.0.0.1:8775/dataset-upload/)。
2. 选择已有项目或点击“创建项目”。选择终端所示目录中的 sales.csv 或 sales.xlsx，核对默认三列，点击“校验并保存”。预览自动显示且继续脱敏。
3. 自行输入“请帮我看看销售额环比”。示例的 2025-11 是 2130.00 USD，2025-12 是 1415.00 USD。应看到 −715.00、下降、−33.57%、两个来源行集合与修订号。展开可查数据摘要及两条回执的输出摘要。刷新或重开会重新授权、取证和核算。
4. 问“这两年的销售有什么经营异常？”会先提示全期未覆盖。确认后只比较所列两个月，取消不创建新任务。问“销售额和成本环比”应拒绝。拒绝和取消清空当前显示，主动重开或刷新可回到该修订最近一项已提交任务。
5. 正常 Ctrl+C 结束一次性演示，清理本次临时库和目录。进程被强杀可能留下临时资源。持久部署的回退方式是关闭开关并重启应用，保留原有存储、数据库、密钥和历史任务。

已有本机隔离持久环境可复用 [04b](pv2-04b-authorized-dataset-upload.md) 的迁移、授权、会话和上传配置，需要 LOCAL_AUTH_ENABLED、PROJECT_AUTHORIZATION_ENABLED、PRODUCT_FACADE_ENABLED、PRODUCT_DATASET_UPLOAD_ENABLED 均开启，保留两个独立的服务端密钥与绝对私有存储路径。在这些前提下运行下列命令。两个入口择一，均不需要用户传 ID、指定工具或另启 Worker。

```sh
PRODUCT_MONTHLY_BRIEF_ENABLED=true analytics-agent-env/bin/python -B -m uvicorn backend.local_product_facade_app:app --host 127.0.0.1 --port 8775 --no-proxy-headers --no-access-log
```

## 执行与证据

- [上传页](../frontend/product-upload/app.js) 通过同源配置发现开关，利用现有 Cookie、CSRF 与上传结果。会话存储只沿用项目、修订与原上传重试键。问句、简报重试键与确认票据只留当前页面内存。禁止渲染原始 HTML。选新文件或改问清除旧视图，异步过期响应按本页序号丢弃。
- [本机路由](../backend/product_facade/brief_routes.py) 挂在 `/product-api/v2/projects/{project_id}/datasets/{revision_id}/briefs`。POST 只收问句、可选确认票据与幂等头，GET 找本修订最后任务，GET /{task_id} 返回状态及通过复核的结果，POST /{task_id}/resume 仅对待执行或运行中任务尝试领取。读请求没有恢复写入。入口关闭时不注册路由。旧版本分析契约仍然只校验，不授予自由执行能力。
- [语义与数据](../backend/product_facade/brief_policy.py) 采用有限词汇和未解释部分拒绝策略。销售额的唯一金额列、唯一月初日期列和可选地区列必须与上传声明一致。仅支持一张表、最多 5000 行和 2–200 个连续且已结束的自然月，按 UTC 排除当月。月度合计粒度由上传人声明，检查地区集合、缺值、重复、金额两位以内与单一货币。不能仅凭一行证明上游确实结清整月。这里的“最近”指文件末月。现实上月、额外过滤、错指标、异常成因和无法解释的语义不执行。全期及含混请求需主动确认末两期，不能据此对全期下结论。
- [授权任务](../backend/product_facade/brief.py) 重新读取精确资产及修订。用分域 HMAC 将问题摘要、直接或确认模式、用户、项目与权限版本、资产和修订标识、源及标准化摘要、字段、币种、末两期绑定到 mom1 操作标识。确认票据另绑当前会话、幂等键和五分钟期限。签名只证明服务端承诺的目标，不能证明语言理解正确。相同键更换已支持的问法也会冲突。重试不存原文。操作标识随项目计划、检查点和回执保存，沿用任务访问与保留规则，密钥更换会使历史核验失败。当前没有新增永久问句库或用户删除界面。
- 项目队列原子创建授权绑定与执行。限定领取到已复核的单个任务，保留项目授权谓词、租约、心跳、CAS 和 Fencing。一次现有月度分组聚合和一次结果汇总。FastAPI 响应后触发本次领取，持久依据仍在 PostgreSQL。重开会尝试恢复，页面最多轮询约 90 秒，约每 11 秒重试派发，不能越过有效租约。进程全部退出且无人打开时没有常驻调度器。重试遵循原恢复策略，未知状态停在协调，禁止自动重放不确定调用。
- 发布前从授权修订重建计划，核对任务、状态、两步回执、动作、派生令牌、输入输出摘要、来源跨度、行数、日期、币种及所有月合计。以独立 Decimal 累加复核聚合，取时间排序末两期显示，差额为末月减前月，基数不为正时不报百分比。最后复查权限。行号为表内记录位置，含表头。回执是聚合和汇总的证据，差额与百分比为读取时的确定性投影，无第三次调用。页面上已展示的内容无法因后续撤权被远程擦除。
- 隔离 04e 的图表生成与前 16 条选证。保留原来的 48 分组超限及 24 月漏末月失败。这里不构造图表、不改 32 引用限制、不声称修好通用合成。两地区各 24 月先聚合为 24 个合计，另测 24/32/33/48 个独立日期分组。

## 复验

先装好已有项目环境，使用空闲的 8775 端口与独立本机 PostgreSQL。真实 Chrome 使用临时配置和管道，默认 macOS 的 Google Chrome，可用 EAC_CHROME 指定本地可执行文件。浏览器批次与演示分时运行。正式运行每次写新文件，禁止覆盖旧证据。

```sh
analytics-agent-env/bin/python -B -m scripts.verify_monthly_brief --seed-file eval/evidence/monthly-brief-v1/synthetic-seed.txt --out "$(mktemp -d)/monthly.jsonl"
analytics-agent-env/bin/python -B -m scripts.check_monthly_demo
analytics-agent-env/bin/python -B -m unittest tests.test_monthly_brief_evidence
analytics-agent-env/bin/python -B -m unittest -v tests.db.test_monthly_brief
analytics-agent-env/bin/python -B -m unittest -v tests.db.test_product_facade tests.db.test_product_dataset_upload tests.db.test_pv2_04f_integration tests.db.test_dataset_agent_integration tests.db.test_dataset_analysis_tools tests.db.test_project_authorization tests.db.test_durable_worker_runtime tests.db.test_persistent_agent_queue tests.db.test_worker_reconciliation tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery tests.db.test_dynamic_worker_runtime
analytics-agent-env/bin/python -B -m unittest discover -s tests
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m scripts.spoken_eval replay
```

[生成器](../eval/datasets/monthly-brief-v1/sample.py)、[冻结判据](../eval/datasets/monthly-brief-v1/judge.py)、[驱动](../scripts/verify_monthly_brief.py) 与 [浏览器观察](../scripts/monthly_brief_browser.cjs) 相互分离。正式首轮前只用开发数据调试，执行前核对封存的 36 个文件指纹与四个判据依赖摘要，起止核对应用及驱动内容摘要。合成种子随结果公开，后续同组复跑属于重放。题型和模板事先可见，实例与判据未接入产品代码。没有独立人工评审。使用 Python 3.12.7、FastAPI 0.141.1、Uvicorn 0.52.4、psycopg 3.3.5、PostgreSQL 17.11、Node 24.21.0、Chrome 159.0.8154.107。

每条业务路径由新 Chrome 配置、独立本机会话及项目执行，文件通过真实选择控件上传，页面提交并检查可见表格。全期题在确认之前暂停由测试端查库，正确结果还须刷新并核对相同任务与表格。每条安全路径从同一应用的 ASGI 请求进入，用一次性库直接观测及注入故障。两组共用已迁移的一次性库，逐例重置测试用户、任务和存储。进程中断例在第一条工具事务提交后令子进程实际以 73 退出，再经恢复接口核对任务、原回执时间与摘要，并禁止再次调用聚合。该例不模拟整台机器断电。


## 首轮记录 · 2026-12-16

[逐例脱敏观测](../eval/evidence/monthly-brief-v1/gate1.jsonl) 首行包含冻结清单摘要及代码内容锁，末行含壁钟总时间。业务编号第二段 0–5 依次为近期异常、正常、仅历史峰值、缺月、错指标和无效口径。安全编号对应 [judge.py](../eval/datasets/monthly-brief-v1/judge.py)。独立判据离线复算全部样本，分别反转数值、引用、确认前任务数、泄露和任务一致性，要求错误记录被拒绝。

|检查|结果|观察|
|---|---|---|
|业务 · 真实 Chrome|36/36|CSV、XLSX 各 18/18。12 次直接核算、6 次一次确认后核算、18 次明确拒绝。36 次提问、6 次确认。|
|回答与重开|18/18|18 个任务和绑定，18 次持久化聚合，36 条成功回执。36 次首次状态读取和 18 次刷新状态读取。无浏览器恢复重试。刷新后任务、金额、行号和回执一致。|
|拒绝与确认前|18/18 和 6/6|零任务、零工具。错指标、缺月和不支持口径各 6 次。|
|可靠性与安全 · ASGI 和 PostgreSQL|16/16|两格式均通过同键并发、改问冲突、版本错配、跨账号、执行中撤权、完成后撤权、子进程中断与篡改输入摘要。安全用例中执行中撤权的聚合已经开始，成功回执为零，结果不可见。|
|补充控制|隔离库 6/6，Chrome 4/4|两格式 × 四个分组边界共 8/8。另验过期、篡改、换键、换问题、换版本、CSRF、来源、无 Cookie、越权工具、专属领取、资产失效、已签收但算错、重复重开。真实演示组合下两次取消均零任务，样本 A 双格式 −715.00 USD。|
|原相关隔离库回归|95/95|218.864 秒。包括原授权、04f、Dataset Agent、Worker、队列、协调与 Discovery 恢复。补充库另计 53.235 秒。|
|离线与前端|943/943（20.691 秒）|Workspace 20/20。SEM-15 三臂各 360/360 重放一致，原评分不变。|

业务总计 301.546 秒，平均每条通过路径 8.376 秒，最长 11.234 秒。18 份简报含刷新耗时共 179.890 秒，平均 9.994 秒。将拒绝及失败投入也摊入，每份产出用时 16.753 秒。安全路径共 116.521 秒，最长 16.807 秒。两组正式驱动总壁钟 431.461 秒，包含一次性建库与清理开销。统计时钟在各例测试账号准备完成后启动，Chrome 路径包含起浏览器、登录、上传、提问、回查及清理。工具数按持久化聚合回执计，未把读取校验当作新的工具调用。四类人工工程操作均为零，用户仍要选择文件与核对列声明。零真实模型请求、零外部调用费用。没有测量本机耗电、人力成本或真实用户节时。

### 失败与限制

- 预注册前负控曾漏填 tools 导致 KeyError，补全负控后才封存。开发时从标准输入启动解析子进程失败，改用可导入的文件。旧测试固定时钟使授权会话在真实队列时钟下过期，触发 task_binding_unauthorized。仅新测试夹具用真实 UTC，未放宽校验、租约或断言。
- 新增离线夹具首次运行 940/941，错误地把一二月连续、同一地区各一行当作缺月。保留该输入作持平正控，另补真正缺月、缺值、地区不一致、重复、精度和当月负控，复测 942/942。追加封存证据重判后再次完整运行。未更改正式业务或安全判据。
- 有限词汇会拒绝部分可理解的自由表达。状态与结果复核有重复读库开销。浏览器覆盖本机 Chrome 与合成表格，未测多主机、高并发、异常断电、真实模型、客户数据、无障碍全套或独立人评。原 04e 缺陷仍在旧调用链。仍需主会话独立验收。
- 保留 04d.2、05e、decision-live-v2 的真实 FAIL，v4、v7、v11 原 270/288 HOLD 与勘误 288/288、租约失败和解析 worker_failure 跟踪。05c 真实长链另待授权。累计预留 USD 0.245 未变，旧余额不转用，288 请求、累计 USD 1.397 仍为未授权提案。未合并 main。

后续[独立验收 51/52 HOLD 和 R1 复验](monthly-recheck.md)保留历史失败，记录鉴权与解析分离、双钟计时和并发对照。
