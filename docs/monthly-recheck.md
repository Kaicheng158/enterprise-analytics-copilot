# 月报独立复验 HOLD · 预注册 R1

2026-12-17，基线 ba16f92，原 [Gate](monthly-brief-gate.md)、样本、时限、独立判据、52/52 开发记录均保留。[独立重放脱敏记录](../eval/evidence/monthly-brief-v1/independent-hold.json) 为 51/52，业务 35/36，安全 16/16。xlsx-1-0 的终态 JSONDecodeError 只说明驱动未收到可解码结果。独立复验者同时报告 UI_FAIL not ready、并跑另库 33 月 XLSX 缺 task_id、48 月双格式 401，后续 Chrome 3/3 和库 6/6 为单独记录。原件没有这几项的底层响应。受限环境 memory_probe/os 与本机 943/943 分列。

原件创建到末次写入相隔 4411.2 秒，原驱动 wall 字段实际为 monotonic 差 396.3059 秒。差值约 4014.9 秒。该窗口的本机电源、内核与时间服务事件跨日相邻两条的日历时间差约 4015 秒，machTimestamp 增量 49938893，时基 10⁹ Hz。缺口前约 183 秒，前 21 条业务单调用时累计 172.1519 秒，另有建库与会话准备。与 300 秒会话到期相容，不证明具体请求、休眠原因或历史 401 路径。只保留差值，不收集用户活动、原日志、标识、路径或认证材料。

## 先冻结后复验

1. 诊断分离浏览器阶段、空或畸形驱动协议、HTTP 状态、登录失效、上传、解析阶段及原因。测试端记录单调时间与日历差值，保留原 public code。会话仍为 300 秒，解析防护、任务租约、队列和原评分器不改。独立临时库的受控时钟在创建项目后前跳 4015 秒，Chrome 对同一 XLSX 应明确报鉴权失败，无任务或工具。另复现 33 月提交前过期与随后 48 月拒绝。解析探测拒绝须保持失败，不能自动重试。
2. 同机受控并发一次。独立进程、独立一次性库，一侧新 Chrome 会话连跑原 xlsx-1-0 三次，另一侧原 tests.db.test_monthly_brief 六项全跑，记录重叠时间，要求重叠、3/3 和 6/6，包含双格式 24/32/33/48 共八个边界。每次独立原判，不重试。
3. 结束并发后串行一次原始 36+16 全量，随后同一套六项库测试一次。原冻结 120 秒不变，另要求业务和安全每例真实日历耗时也不超过 120 秒。所有缺行、超时、异常、不符、时钟异常均原位留档，禁止补抽替换。整个命令可用进程级防空闲睡眠，不改机器设置。另跑离线与前端回归。
4. 仅当受控失效确实拒绝且能分层识别、并发和完整串行全部通过、有真实时钟间断或根因证据，才准入 Workspace。仍不得将未捕获的历史 HTTP 或解析错误标为已查实。任何缺项维持 HOLD。Workspace 另冻结用户旅程，整体不上 main。

## R1 执行与归因

[逐条脱敏证据](../eval/evidence/monthly-brief-v1/recheck-r1.json)。起止代码摘要一致。保留上一轮 wall 字段的单调时间含义，新增 calendar 为日历耗时。逐例两者均须在 120 秒内且差值小于 1 秒。参照 [Python 3.12 时钟属性](https://docs.python.org/3.12/library/time.html#time.get_clock_info)，实测本机 monotonic 为 mach_absolute_time，time 为 CLOCK_REALTIME。系统日志查询同时报告了时钟调整。未取得当次上传响应，不能追认历史 xlsx-1-0 的唯一根因。

- 驱动原先在未 ready 或表单不可见时直接退出，父进程把空 stdout 当作 JSON。现区分驱动 EOF、坏帧、上传未就绪、表单未显示及浏览器阶段。测试端记录白名单 HTTP 阶段、状态、相对计时、鉴权时钟偏移，以及校验和入库两次解析的固定分类。边界测试先检查状态再取 task_id，避免 KeyError 遮盖 HTTP 错误。首次登录前 session.401 属预期探测。
- 仅在隔离夹具中把鉴权 UTC 前移 4015 秒，未调整系统时间。Chrome 在项目创建后上传得到 401，未进入解析，零任务。另在 33 月 XLSX 上传成功后跳变，提交得到 401，随后 48 月两种格式走到的项目请求均 401，零任务。入口在 401 时清空当前状态并要求重新登录，禁止隐式重提。验证的是同类症状与失效保护。
- 另外，解析第二遍在持久化服务内，之前的 ParseFailure 可越过 Facade 变为未分类异常。现在保留失败并转为 422。注入第二遍探测拒绝，得到 validate.ok、persist.worker_failure / memory_probe / os 和 datasets.422。真实受限环境由独立复验者报告，注入仅为负控。本机没有关闭探测、延长会话或放宽租约。
- 并发时每轮 Chrome 启动均断言另一测试进程仍在运行。三次原 xlsx-1-0 各 10.2948、10.9420、10.9971 秒，另一库 6/6，45.069 秒。串行随后 36/36 和 16/16，单调总耗时 376.7647 秒，日历 376.7476 秒，最大单例 16.5869 秒，两钟单例最大差 0.0132 秒。原失败样本在此轮为上传 201、聚合一次、成功回执两条。随后边界套件 6/6，34.855 秒。两组边界均为双格式 24、32、33、48 各一次。以上保留历史 HOLD，不能推断任意调度下的稳定率。

复验命令在原仓本机测试配置运行，控制组和串行批次不并跑，输出位置须新建。

```sh
d=$(mktemp -d)
analytics-agent-env/bin/python -B -m scripts.monthly_recheck "$d/controls"
analytics-agent-env/bin/python -B -m scripts.verify_monthly_brief --seed-file eval/evidence/monthly-brief-v1/synthetic-seed.txt --out "$d/serial.jsonl"
analytics-agent-env/bin/python -B -m unittest -v tests.db.test_monthly_brief
analytics-agent-env/bin/python -B -m unittest discover -s tests
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m unittest tests.db.test_product_dataset_upload tests.db.test_product_facade
```

离线 945/945、Workspace 20/20、授权上传及 Facade 17/17。依据时钟间断、注入对照和两组完整回归，准入 P0 Workspace。真实模型、人工盲评和产品发布未验证。
