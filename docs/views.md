# US-08 · 同一份分析的简答、图表和页面报告

2026-12-19 · P1 / 5 · [故事](product-backlog.md) · [预冻结 V1](views-gate.md) 74c2a1f · 基线 4bc7820。原先只能查看页面报告。本步沿用登录后的本地 Workspace，保持默认关闭。

## 如何复验

使用独立的本机 PostgreSQL 测试配置，确认 8796 空闲后在仓库根目录运行 `analytics-agent-env/bin/python -B -m scripts.region_demo --serve-synthetic`。打开[本机登录页](http://127.0.0.1:8796/#login)，用一次性账号和终端提示的合成文件，勿连接其他实例。正常退出会清理本次演示临时库。

1. 在 Data Library / 资料库选择项目、上传并选定修订，在 Analysis & Chat / 分析与对话问 “How did sales change month over month?” 或“销售额环比”。也可从[历史](history.md)打开早期月报，再选择该月报的地区追问。
2. 先核对两个月、文件及修订。用 Tab 定位格式按钮，用 Enter 或空格切换。页面报告默认展开金额明细。简答保留方向、变化率、金额算式和范围，图表对比两期金额。按 Enter 打开口径与回执，查完整原行号、金额、摘要和任务号。
3. 追问 “Which region dragged down sales?” 或“哪个地区拖累了销售”。已有追问可直接重开。图表还会显示各地区后期减前期的差额、两期金额和行号。负贡献不证明原因。切换只复查当前已打开的任务，不会替用户发起追问。设置里切换 English / 简体中文，数据和文件名保留原文。
4. 若地区超过 32 个，选图表会明确解释并切回完整页面报告。此时仍可选简答、查证所有地区。上游地区报告本身仍有原 100 地区限制。刷新重开沿用 H1 的任务选择，格式回到页面报告。

## 为什么沿用原读路径

- [月报入口](../frontend/product-upload/app.js)绑定已核验的父任务和准确修订。[地区面板](../frontend/monthly-regions/panel.js)只在核对父任务、来源、会话与父回执后追加子结果。没有地区结果时切换只核对父任务。无新增后端接口、存储、图表服务或权限。
- [三种视图](../frontend/product-upload/views.js)切换或展开证据时暂时收起内容。对原任务路径作同源无缓存 GET，复核登录会话、修订与摘要。[月报](../backend/product_facade/brief.py)与[地区](../backend/product_facade/regional.py)读路径复核访问、执行绑定、回执与来源，地区结果另与父任务对账。前端逐字段比对完整返回值，包括金额字符串、行序、任务和回执。拒绝、证据变化或断网时清空结果并要求重开。序号与选择代次隔离换版前的迟到响应。权限在读取时检查，静置页面没有实时撤权推送。
- 移动原表格到原生折叠区，避免复制两套证据。按钮用选中状态，图形用可读文字和条形方向，窄屏地区明细保留可聚焦的横向滚动区。金额沿用原十进制文本，整数分仅用于缩放，每幅图独立定标。极小值的条形可能不足一个像素，以数值为准。没有调用 04e 另建分析，沿用 US-07 容量上限，超限或绘制能力不支持时保留完整报告。授权失败禁止降级读取旧内容。
- 纯前端缓存切换会错过撤权。逐次核验增加读延迟，尤其同时显示父子时。读取会核算来源与回执，不重新提交分析、恢复任务或执行工具。回退可移除视图挂接并保留原报告和历史路径，无数据迁移。

## 验收与重现

仅本机合成，使用独立回环 PostgreSQL 17 临时实例和临时 Chrome 配置。测试进程通过项目原有 PostgreSQL 环境变量指向测试库，勿使用个人库或 UAT。按顺序运行，输出路径必须未使用。

```sh
d=$(mktemp -d)
analytics-agent-env/bin/python -B -m scripts.verify_views "$d/views.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_history db "$d/db.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_history chrome "$d/history.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_navigation "$d/nav.jsonl"
analytics-agent-env/bin/python -B -m unittest tests.db.test_monthly_brief tests.db.test_product_dataset_upload tests.db.test_product_facade tests.db.test_project_authorization
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m unittest discover -s tests
```

[隔离库夹具](../scripts/verify_views.py)通过本机 API 预建任务。独立按输入行计算预期并读取持久化回执。[浏览器](../scripts/views_browser.cjs)从真实登录开始，对照每个地区、金额、方向、行号和父子回执，检查精确请求、键盘、超限、跨版迟到和两级撤权。每种格式固定 7 个任务、7 个绑定、7 次工具聚合、14 条回执。禁止调用聚合工具并比对前后执行版本、回执摘要和时间。按[工程指南](engineering-guidance.md)把最终结果、过程和使用价值分开。离线另测零基数、负值、持平、大额精度、容量与相同金额下的错任务、币种、修订或回执。

### 失败和诊断

1. V1 第一轮 0/16。两格式第一项都未完成，CSV 驱动失败，XLSX 驱动失败后临时浏览器目录清理又报 OSError。仅后者的最终异常被计入原记录。空白 Chrome 原生按钮对照，只有键码的 Enter 未触发点击，补回车字符后触发一次，空格两种均触发。修正 CDP 事件，等待子进程退出再清理。首轮没有足够的阶段日志，无法把每次异常都唯一归因到键盘。
2. 第二轮 4/16。两格式都在第 3 项 compact 断言失败。空白 Chrome 的折叠表格仍有 33 像素布局宽度，实际不可见。改用 checkVisibility 和 details.open 核对收起与展开。修正按钮组的可访问名称属性为 ariaLabel，加入实际名称、精确 GET、原行和父回执核对。判据、分母和超时不变。

### 工程复跑结果

[脱敏记录](../eval/evidence/views-v1/)保留三个独立轮次，v1、v2、v3 分别为 0/16、4/16、16/16。失败项及后续未跑项均未计通过。三轮合计 20/48 个步骤通过，完整旅程 2/6。包含失败轮、造数和清理的耗时合计 464.0 秒左右，每成功旅程约 232 秒，不能用来估算用户切换延迟。

| 项目 | 结果 | 可核验边界 |
| --- | --- | --- |
| V1 第三轮 · v3.jsonl | 英文 CSV 8/8，简中 XLSX 8/8 | 390×844，80.731 秒和 81.435 秒。旧父子、键盘展开、32 全量和 33 降级、迟到换版、撤地区和项目、无新增聚合及写入 |
| H1 · hc / hdb | Chrome 16/16，隔离库 16/16 | 原历史重开、刷新、换号、授权和数据隔离 |
| N1 · nav | 32/32 | 英中各含桌面及窄屏，原有导航和提交次数 |
| 配套 · checks | 隔离库 29/29，前端 26/26，离线 970/970 | 月报、上传、Facade、项目授权、前端计算和原离线集 |

### Learning Gate

为什么两个报告同为 −715.00 USD 仍不能互换？先找出账号、项目、修订、父子任务和回执，再从原行复算 −720.00 + 5.00。解释为何第 33 个地区触发全表降级，但撤权必须清空。用任务与回执快照、聚合调用守卫和网络记录分别证明持久化、工具与界面行为。

下一步由主会话独立复验并安排用户使用同一组结果找出变化最大的地区、核对行号。未测真实用户节时、屏幕阅读器、跨浏览器或生产负载，未做用户签收或真实模型评估。US-09 早期中断及失败、历史 FAIL/HOLD、PV2-05c 长链待办与累计预留 USD 0.245 不变。本步无新增模型调用及预留。

## 独立复验 · 2026-12-19

主会话在 0b8afaf 独立复验前端 26/26。首轮普通 PostgreSQL 缺少 vector 扩展，测试建库初始化失败，V1 0/16，未进入视图验收。换用 Compose 锁定镜像后 CSV 8/8、XLSX 8/8。保留首轮与原工程失败，尚未完成用户 UAT。
