# US-09 · 查找与重开历史分析

2026-12-18 · P0 / 5 · [故事](product-backlog.md) · [H1 预注册](history-gate.md) 658539d。基线 3213ee6 能精确读取已有任务，但用户只能从界面找回最近一次月报和该月报的最近一次地区追问。

## 操作

在原仓使用本机 PostgreSQL 测试配置，仅在 8796 空闲时运行 `analytics-agent-env/bin/python -B -m scripts.region_demo --serve-synthetic`。打开[本机 Workspace](http://127.0.0.1:8796/#login)，使用一次性账号与合成文件。停止该演示会清理其临时库。无需改变其他实例或项目归属。

1. 在 Data Library / 资料库选择项目与修订，进入 Analysis & Chat / 分析与对话。可先在同一修订完成多次月报，并在第一份下询问地区贡献。
2. 核对文件名和修订号，点击 Brief history for this version / 此修订的历史月报。按 UTC 创建时间倒序浏览。Show older results / 显示更早的记录 每次追加最多三条。打开月报后可核对两期销售额、原始行、工作表、修订摘要、完整任务号和回执。
3. 在这份月报下点击 Follow-ups for this brief / 此月报的追问记录。选中指定地区追问，核对贡献、父子任务和两对回执。仅打开历史月报不会自动附上最新追问。刷新重新核验原选择。要返回最近任务，可使用原来的重开最近按钮。
4. 如需其他版本，先通过资料库切换。列表只查当前账号、项目、准确修订下的已完成任务。原问句仅存摘要，列表用类型、时间和短任务标识辅助辨认。不提供全文搜索、跨修订混排或跨项目共享。

## 读路径与安全边界

沿用[工程指南](engineering-guidance.md)的服务端授权和结果、执行轨迹分验。浏览器缓存报告需要处理撤权失效，独立历史索引还要协调双写与删除。本次复用原任务及绑定，未建新表或改变授权主体。

- [月报](../backend/product_facade/brief.py)与[地区](../backend/product_facade/regional.py)在原任务集合下分别新增 GET `/briefs/history` 和 `/briefs/{parent_id}/regions/history`。路径前缀仍含当前项目和修订，开关与旧接口相同。列表由服务端按作用域、所有者、有效绑定、授权版本、修订、完成态及计划操作前缀筛选。地区前缀由父任务签名生成，另复核父月报和全地区权限。
- 按创建时间和完整 UUID 共同降序，游标 `before` 先验任务归属，再在同一集合定位。取四条判定有无后页，只返回前三条。逐条走原精确读取，复核签名计划、不可变修订、输出与回执，返回前再检查任务授权。列表仅含范围标识、任务号、时间及下一页游标。重开会读取源数据和写授权审计，不提交任务、不恢复队列、不调用工具重新聚合。
- [历史列表](../frontend/product-upload/history.js)只在已登录 Workspace 挂载。沿用[选版序号、问答轮次和身份复核](../frontend/product-upload/app.js)，[追问](../frontend/monthly-regions/panel.js)同时检查当前父任务、撤销信号、来源摘要及父回执。卸载后不接收旧列表。历史选择仅走精确 GET，不回退至最近任务。标签页按账号记住一组项目、修订和父子定位 ID，不持久化报告正文、用户问句或原始行。恢复时所有标识须重新授权。
- 限制包括逐项验算的开销、损坏记录可能阻断整页、分页没有跨请求事务快照。撤权在请求时复核，已经显示的页面没有实时推送清除。短标识仅供辨认，服务端使用完整 ID。未验大规模历史、读屏体验、真实模型或真实用户查找耗时。

## 验收方法

下列命令在原仓根目录运行，需本机 Chrome、Node、Python 3.12 和回环 PostgreSQL 测试配置。每轮使用新输出目录。8796 由 H1、N1、W2 和地区夹具轮流使用，月报浏览器用 8797。不得复用运行中的服务。

```sh
d=$(mktemp -d)
analytics-agent-env/bin/python -B -m scripts.verify_history db "$d/db.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_history chrome "$d/chrome.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_workspace_revisions "$d/w2.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_regions chrome "$d/regions.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_navigation "$d/nav.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_regions db "$d/rdb.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_monthly_brief --seed-file eval/evidence/monthly-brief-v1/synthetic-seed.txt --out "$d/monthly.jsonl"
analytics-agent-env/bin/python -B -m unittest tests.db.test_monthly_brief tests.db.test_product_dataset_upload tests.db.test_product_facade tests.db.test_project_authorization
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m unittest discover -s tests
```

[H1 驱动](../scripts/verify_history.py)通过本机 API 预建 4 份月报、3 个地区子任务和另一空修订。[Chrome](../scripts/history_browser.cjs)从真实登录开始，禁止产品 API 写入，检查最早父子任务、金额、来源和回执。网络层暂停已经返回的历史响应，切版后再放行。退出换号、回到原账号并撤权后再次读取。每组末尾仍是 7 个任务、7 个绑定、7 次聚合、14 份回执。数据库组额外设置同时间与未完成任务，检查分页及游标、隔离、篡改与撤权。重复读取前后比对任务状态版本、回执摘要和完成时间，并禁止调用聚合工具。

## 实验记录

| H1 独立轮次 | CSV | XLSX | 证据 |
| --- | --- | --- | --- |
| PostgreSQL + HTTP 首轮 | 3/8 | 3/8 | [6/16 HOLD](../eval/evidence/history-v1/db1.jsonl) |
| PostgreSQL + HTTP 修正驱动后 | 8/8，62.451 秒 | 8/8，61.573 秒 | [16/16](../eval/evidence/history-v1/db2.jsonl) |
| Chrome | 英文桌面 8/8，71.292 秒 | 中文窄屏 8/8，68.850 秒 | [16/16](../eval/evidence/history-v1/chrome1.jsonl) |

首轮两格式均在第 4 项中断。复用的注册客户端假设匿名响应带有 Set-Cookie，读取空头时抛出 AttributeError，未完成拒绝内容检查。第 4 至 8 项均未计通过。匿名探针改为不带 Cookie 的直接 GET，仍检查拒绝状态、响应字段及受保护标识。按原判据重跑两格式。耗时含建库、准备数据和清理，不能当作用户查找延迟。各轮分开，未累加为独立样本。

### 中断和补测

原开发会话在导航回归期间中断。复查时 N1 已写出四组共 32 条步骤记录，缺少可核对的进程退出状态。原轮 W2 和地区 Chrome 没有运行记录，均按未跑处理。保留原轮，在新临时目录依次运行 W2、地区 Chrome 和完整 N1。下表只采用有完整证据的轮次。详见[脱敏回归摘要](../eval/evidence/history-v1/regression.json)。

| 回归 | 通过 | 证据归属 |
| --- | --- | --- |
| W2 双向换版 | 16/16 | 中断后补跑 |
| 地区 Chrome | 12/12 | 中断后补跑 |
| N1 双语导航 | 32/32 | 中断后完整重跑 |
| 月报、地区库、授权与上传等 | 52/52、16/16、29/29 | 中断前完整记录，月报指纹重新核对一致 |
| 前端、离线 | 22/22、970/970 | 中断前完整记录 |

本机工程范围通过，待主会话独立复验与用户体验。复验可选择同版不同任务且金额相同的月报，用父子 ID 和回执辨别是否打开了正确记录。历史 FAIL/HOLD、05c 真实长链、人评、累计 USD 0.245 预留与未授权提案保持原状。未接入真实模型、外发客户数据、发布或合并 main。

## 独立复验补记 · 2026-12-19

主会话在 4bc7820 独立复跑 H1 Chrome 16/16、隔离库 16/16、前端 22/22。首轮驱动失败和会话中断记录保留，用户 UAT 未签收。

## US-08 · 2026-12-19

[三种视图](views.md)沿用已打开的月报和指定地区追问。重开默认显示页面报告，切换不会自动查找其他追问或创建任务。
