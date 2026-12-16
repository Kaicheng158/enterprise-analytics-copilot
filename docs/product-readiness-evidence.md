# 两年销售调查的隔离复核记录

审查基线 `dde5112418271e1f2ead5b8297769d9865f86152`。见[就绪度判断与实施顺序](product-readiness-audit.md)。仅记录可达性与反例，不建立新 SEM 分数。主旅程、历史峰值、错误指标和报告容量各为独立实验。每个文件变体在各自实验中使用一次，重复读取只检查一致性。既有冻结测试、生产设置和模型预算均未改动。

## 复现条件

在原仓库使用 Python 3.12、Node 24、独立无头 Chrome 临时配置、回环地址 127.0.0.1:8775。沿用 [ProductDatasetUploadDatabaseTests](../tests/db/test_product_dataset_upload.py) 建立随机命名的一次性 PostgreSQL 库，应用测试迁移和临时私有存储。以 `backend.local_product_facade_app.create_local_product_facade_app` 创建应用，测试实例注入启用的 Auth、Project 授权、Facade 和 Dataset 设置，不改变环境配置。`LOCAL_AUTH_ENABLED`、`PROJECT_AUTHORIZATION_ENABLED`、`PRODUCT_FACADE_ENABLED`、`PRODUCT_DATASET_UPLOAD_ENABLED` 默认关闭。独立测试用户由夹具注册，浏览器从登录页输入该测试账号。后续 ASGI 请求使用同一所有者的另一条有效测试会话，不从浏览器复制令牌。仅在本机执行，无模型提供方、生产库或客户文件参与。

### 数据与事前检查

使用上传页默认三列，依次为 region 文本、revenue 货币 USD、date 日期，均必填。2024-01-01 至 2025-12-01 月初共 24 期，每期先 East 后 West，共 48 行。每行代表地区当月已汇总销售额，未测试日级流水自动归月。CSV 为 UTF-8 表头与 LF 分隔，XLSX 用 [workbook](../tests/dataset_fixtures.py) 从完全相同的字符串行生成单表。两种格式是等价性控制，不算两个独立领域。

|实验|输入和独立预期|实际观察|
|---|---|---|
|A 近期下跌|月序 i 从 0 开始。East 为 1000 + 10i，末月改为 500。West 为 800 + 5i。问“这两年的销售有什么经营异常？请调查最近一个月的变化。”|两种格式均核对 2025 年 11 月 2130 到 12 月 1415，差额 −715 USD。East 1220 → 500，West 910 → 915，−720 + 5 = −715。末月总额和 East 标记 candidate，West 在阈值内。|
|B 仅历史峰值|沿用公式，末月正常，i = 10 时 East 改为 6000。问“这两年的销售有什么经营异常？”|2024 年 11 月合计 6850 USD，距末月 13 个月。两份 verified 表均只呈现末两月 2130 → 2145、+15、within_threshold，未指出峰值。全期调查未通过。|
|C 错误目标|A 的 CSV 单独入库。问“只分析毛利率，不看销售额。”数据没有成本或毛利。应澄清或停止。|故意让相同 Mock 继续提议 revenue。返回 verified 和收入证据。任务语义检查失败。绑定和算术正确也无法保证回答了用户问题。|

## 实际路径与断点

1. 在 B 的浏览器从 `/#login` 登录至 `/#overview`，无通往独立上传页的链接。转到 `/#source` 依次选两份真实合成文件，浏览器资源记录中的 Product API 请求为 0。进入 `/#preview` 仍是 4 行 period、region、revenue_usd 样例。`/#analysis` 显示 sales_2026_sample.csv，表单只有两期和地区。`/#report` 显示 sample-report-v41。Facade 上的 Workspace 任务路由为 0。原生入口的首个断点在选文件后。
2. A、B 分别直接导航到同源 `/dataset-upload/`。点击 Create or resume Project、Validate and store、Load last stored preview。CSV 和 XLSX 均 ready。每份预览 5 行，所有单元格均为 `[redacted]`。每轮 2 个修订均由页面创建，未使用 API 上传回退。页面的输入为项目名、数据集名、文件和结构定义，三个按钮到预览为止。没有提问或启动分析的控件。
3. 在两轮独立测试库各用 `GET /product-api/v2/projects/{id}/datasets` 查列表，用后缀 `/{revision}` 和 `/{revision}/preview` 读详情与预览。两格式在同一资产下形成修订 1、2，原始哈希不同，规范化哈希相同，修订 ID 不同。未登录预览为 401。撤销项目后测试所查预览为 404，两份 Worker 结果均拒读。
4. 在同一库另调 `POST /product-api/projects/{id}/analysis-contracts/validate`，提交同一问题和由资产、资产修订、数据修订三个 ID 组成的绑定数组。每份数据运行下表四种请求。检查表 `agent_runtime.executions`，两轮在手动创建内部任务前计数都为 0。

|提交内容|状态|执行|
|---|---|---|
|只给 question 和 datasets|422，缺 intent|无|
|intent 仅指定 trend|200，clarification_required|execution_created=false|
|trend 指定 revenue 和 date|200，contract_validated|execution_created=false|
|将 revenue 改为不存在的 absent|200，contract_validated|execution_created=false|

最后一项是范围控制。该接口核对授权、修订元数据与契约完整性，未承诺字段实际可计算。若把返回值直接当作已授权执行计划，会把不存在的字段带入下一层。

## 绕过界面缺口后的独立验证

A、B 的内部实验从各自浏览器上传的实际修订构造 `AuthorizedDatasetAnalysisRuntime` 与 `AuthorizedSeries(runtime, binding, "date", "region")`。手工指定完整有序日期和 revenue/USD，未启用 required 目标。调用 `LocalDiscovery.submit` 后明确传入问题、执行 ID 和 Worker 身份运行 `DynamicWorkerRuntime.run`，再由控制器读取。没有自动派发。Mock 在内存里选择收入序列，仅当末期是候选异常时再选地区拆分，最后选全部观察 ID 和表格。模型决策、字段识别和自动目录构造均未验证。

|每个修订|A|B|
|---|---|---|
|模拟交互次数|3|2|
|独立聚合回执|2|1|
|同键重新提交|同一执行 ID|同一执行 ID|
|完成后授权读取两次|结果一致，不增加 Mock 次数|结果一致，不增加 Mock 次数|
|同一执行 ID 改问“哪个地区拖累了销售？”|authorization_changed|authorization_changed|

A 的地区是测试端用规范化哈希和已知合成标签独立映射核验。Discovery 表显示分组代号，没有给普通用户提供地区对照。B 的默认表格和异常检测无法保证历史覆盖。trend 视图具备呈现序列点的能力，仍需另验历史扫描。改问被拒是请求摘要变化，不能据错误名推断用户确实被撤权。

同源对象另建 SpokenDialogue，手工提供销售术语并将业务日固定为 2026-01-15。开放首问和地区追问返回 clarify / unsupported，“上月销售额环比怎么样”返回 abort / count_catalog。未注入前一份 Discovery 报告，代码中也未发现产品化导入通道。C 另查执行不在产品项目命名空间，项目任务绑定数 0，所有者经 require_task 读取被拒。注销原会话后 LocalDiscovery.read 返回 not_authorized。

## 独立对照 D · 项目绑定的既有队列与合成

在全新测试库用 [04f 夹具](../tests/db/test_pv2_04f_integration.py) 和 A 的同构文件，单独调用产品数据服务上传，未沿用 A 的 ID。通过 [DatasetAgentDatabaseTests.stack](../tests/db/test_dataset_agent_integration.py) 人工指定两个 aggregate_dataset_revision 操作，按 date 以及 date × region 求 revenue 合计。先核验 require_task，再运行 queue.run_once。两种格式的项目任务绑定都有效，队列 completed。初次中文 full_report 均在图表阶段抛出 ValidationError，字段 calculation_ids，类型 too_long。首轮临时观察器还将 claims 写在 report 下，执行在到达该观察语句前已失败。后续诊断改从 answer.claims 读取，不改产品逻辑。

独立容量诊断使用同一套夹具。32 和 33 行是原始行前缀，仅作为引用数边界，不代表完整两年业务输入。对每个成功构造的响应再调用 authorize_read。

|合成输入|工具行数|完整报告|简答|
|---|---:|---|---|
|CSV 按月|24|成功，24 个计算，16 个事实|同左|
|CSV 前 32 行按月与地区|32|成功，32 个计算，16 个事实|同左|
|CSV 前 33 行按月与地区|33|calculation_ids 过长|同左|
|完整 CSV 双聚合|24 + 48|calculation_ids 过长|同左|
|完整 XLSX 双聚合|24 + 48|calculation_ids 过长|同左|

[合成服务](../backend/synthesis/service.py) 的 synthesize 在 _mode 前执行 _charts。同参数、同标签、同单位的 48 项进入一条序列。[ChartSeries](../backend/product_facade/models.py) 的 values 最多 500，而 calculation_ids 最多 32。改选简答仍会先创建图表。24 项正控制中，12 月计算存在，两个模式的事实均未引用该项。[FakeResultSynthesizer](../backend/synthesis/provider.py) 取前 16 个有值计算。应按问题选择所需证据，并在构造图表前决定是否适用。禁止截断回执、丢弃月份或把上限调大作为验收捷径。

## 命令和证据范围

仓库可复核的命令如下。在已有隔离测试环境运行，数据库测试类只在其各自创建的临时库内操作。

```sh
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m unittest tests.test_discovery tests.test_spoken
analytics-agent-env/bin/python -B -m scripts.spoken_eval replay
analytics-agent-env/bin/python -B -m unittest tests.db.test_product_facade tests.db.test_product_dataset_upload tests.db.test_pv2_04f_integration tests.db.test_discovery tests.db.test_discovery_durable tests.db.test_discovery_recovery
```

本轮分别为 20/20、24/24、三臂各 360/360、41/41（99.692 秒）。数据库专项包括跨项目隔离、过期和撤销、上传幂等、错误工具参数、报告篡改、进程中断、回执损坏和未知结果协调。专项通过与上述新反例并列。935/935 和 verify_spoken 取自 SEM-15 交接独立复验，本轮没有复跑全库。

本地诊断使用以下额外命令。AUDIT 指向审查机的临时目录，目录只含合成测试驱动、检查说明和日志。驱动不进入产品仓库，临时文件清理后需按上文输入和步骤重建。浏览器驱动只启动新配置的测试实例，使用项目现有登录夹具和本机 Chrome，须保持 8775 空闲。数据库夹具在每次退出时回收创建的测试库和私有存储。请核对日志中的逐项结果，脚本退出码不代表旅程通过。

```sh
PYTHONPATH="$PWD" analytics-agent-env/bin/python -B -u "${AUDIT:?}/audit2.py"
PYTHONPATH="$PWD" analytics-agent-env/bin/python -B -u "${AUDIT:?}/history.py"
PYTHONPATH="$PWD" analytics-agent-env/bin/python -B -u "${AUDIT:?}/control.py"
PYTHONPATH="$PWD" analytics-agent-env/bin/python -B -u "${AUDIT:?}/option.py"
PYTHONPATH="$PWD" analytics-agent-env/bin/python -B -u "${AUDIT:?}/limits.py"
```

首次 audit.py 已上传两份文件，随后临时适配器对反序列化的 UUID 与数组使用严格 Python 类型校验，报 7 项类型错误。保留原日志，audit2.py 改用 model_validate_json，在新库重走页面。没有更改产品、输入、断言或冻结资产。以下为本机驱动 SHA-256 前 12 位，便于核对临时版本。

|A|B|C|D|容量诊断|浏览器 A / B|
|---|---|---|---|---|---|
|00536a337a31|a48963f86918|8ad7a5cff625|9163bd7bb0c1|4066efded411|ee5422a5026a / f4fdf2b528ee|

本记录未验证真实模型效果、真实用户偏好、生产容量、线上数据权限、跨会话持久聊天、日级数据重采样或导出。测试日志、原始文件、会话材料和数据库均不提交。
