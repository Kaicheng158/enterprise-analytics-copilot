# EN-02 · R1 本机可靠性与故障恢复

2026-12-19 · 7f06925 预注册。旧实例 8816 和 8826 不重启、不演练。新建独立合成库、临时目录和真实 Chrome 配置，串行跑。浏览器用 8836 的临时 Studio 同源入口，接口注入用 8796 临时库。每格一次，超时、中断、例外和未到项计失败。红测先跑 CSV 两入口的静置反例及上传映射。修复后跑全套，硬错保留重跑对应矩阵。记录格式、入口、阶段、单调耗时、状态码、脱敏类别、重复数，不存用户数据或标识。主会话复验与用户价值单列。

## 真实浏览器 24/24

Workspace 与 D × CSV 与 XLSX × 以下六项。每组最多 240 秒。Workspace 选中含预览与父子简报的修订，D 打开同源有签名、已固定的分析。每组用自己的合成数据。对照独立的数据库计数及 HTTP 拒读。可用性目标仅限本机前台可调度页面，浏览器冻结期间无法承诺推送、准点清屏或抹去截图。

1. 先读取已知父子或 D 报告，验证修订、内容与证据。重开期间禁止新增业务 POST。
2. 模拟恢复时阻塞验证响应，复查完成前旧内容不可见或操作。放行后授权有效可读。每次恢复 10 秒内通过或安全停止。
3. 使用 Chrome 网络离线，1 秒内遮蔽或清空。联网后只能重验或明确要求重新打开，不可直接恢复旧页。验证有效原件可重开。
4. 保持页面静置，设置 PostgreSQL 短期未来期限，先确认可读。到期后 12 秒内移除旧预览、报告和证据。此界限留给一次 6 秒采样、4 秒检查与 2 秒调度余量。隐藏或睡眠期间不计空转时长，以恢复事件重新核验。
5. 核对新请求拒绝、刷新后不恢复旧内容，不能仅靠 CSS。D 按关联来源失效，Workspace 同时检查预览和父子。未过期兄弟修订不受影响。
6. 重查与故障期间产品写请求增量、数据库新增任务、任务绑定、聚合与成功回执增量均为零。保留最终用时和清屏时延，分入口报告，不推断线上可用率。

## 接口与安全 10/10

每格式 5 项，每组最多 120 秒。1）无效文件拒绝，2）校验 Worker 故障，3）持久化解析超时，4）错误来源拒绝，5）丢失成功响应后显式以相同键重放，只有一个版本和一次占额，同键异内容拒绝。前四项不能生成可读修订。安全诊断分别辨认内容、阶段及运行失败，不能从 422 猜具体底层原因，不暴露原始异常或密钥。保留原鉴权、解析沙箱、文件大小、资源预算与幂等保护。模拟故障不能宣称历史 H1 根因解决。

## 补充与退出

单测模拟挂起、迟到、时钟跳变和身份变化，真实休眠、断电、真人体验单列。跑既有离线、前端、相关隔离库、L2、H1 Chrome 与 P1。失败保留，禁止放宽旧标准。代码回退只能在隔离实例进行，出现越权、误执行或不能安全复核则关闭受影响页面、保留证据，停止进入体验。无自动写重试。保留所有历史 FAIL/HOLD、PV2-05c 真实长链和 USD 0.245 预留。

## 预检与上传修复

- 新建独立临时 PG17，用原虚拟环境执行 `python -B -m scripts.verify_upload_faults <新日志>`。[修复前](../eval/evidence/en-02/upload-before.jsonl) 6/10。两格式均把校验 Worker 故障、落库解析超时和无效文件合并成 product_file_invalid。[修复后](../eval/evidence/en-02/upload-after.jsonl) 10/10，CSV 9.144 秒、XLSX 7.483 秒。成功响应体丢失后显式同键重试仅一份版本与占额，同键不同内容 409。原上传、认证、项目授权隔离库 24/24，Workspace 与 Studio 前端 38/38。
- backend/product_facade/datasets.py 区分解析阶段。运行失败按固定类别记本机日志，HTTP 503 区分校验与入库复核。格式错误仍拒绝，跨来源仍 403。两个界面通过 upload-failure.js 给出对应提示。传输结果未知先核对已保存版本，禁止自动重发。D 手动重选属于新操作，接口同键验证不代表跨操作自动去重。解析预算与权限保持。未复现历史 H1 422。
- `python -B -m scripts.verify_reliability <新日志> --baseline` 为静置红测。[初轮](../eval/evidence/en-02/idle-before.jsonl) 控制信号编码错误和 D 视图未就绪，不能判定产品。[次轮](../eval/evidence/en-02/idle-red.jsonl) 两者未出现清除提示，不能单凭提示判定是否残留。[补充直接观测](../eval/evidence/en-02/visible-red.jsonl) 独立检查旧节点和报告可见性，Workspace 和 D 分别在 PG 到期后 11.673、11.637 秒仍显示旧报告。仅 CSV，未跑正式 24 项。双入口恢复待修复。

## 浏览器工程复验

[首轮](../eval/evidence/en-02/r1-watch.jsonl) 20/24。D 两格式各 6/6。Workspace 两格式各 4/6，刷新后检查器误把固定的空白 `<article id="report" hidden>` 模板当作报告，后面的副作用项也没有计通过。保留原轮。改查非空表格、来源、凭据、查证对话框、具体任务、报告可见性及任何旧回执残留。未改判据、限时或分母。增加恢复耗时和产品读计数，另对迟到拒绝、切换版本和断网遮蔽加保护。

[完整复跑](../eval/evidence/en-02/r1-recheck.jsonl) 24/24。每行一个新库和新 Chrome 配置。唤醒为真实 Chrome 收到注入的 resume 事件，暂停身份复核 HTTP 响应时检查遮蔽与不可操作，再放行。离线为 Chrome 网络模拟，联网后点击重验。到期依据真实数据库时钟，记录从到期到观察到旧内容清除的时间。产品 GET 覆盖整个旅程，排除认证和静态资源。

| 入口 | 格式 | 唤醒复核 ms | 离线清除 ms | 重开 ms | 到期后清除 ms | 产品 GET | 全程秒 |
|---|---|---:|---:|---:|---:|---:|---:|
| Workspace | CSV | 3061 | 6 | 5168 | 1234 | 32 | 41.539 |
| Workspace | XLSX | 2639 | 4 | 4690 | 699 | 32 | 47.261 |
| D | CSV | 1356 | 3 | 1864 | 2758 | 18 | 33.769 |
| D | XLSX | 1129 | 2 | 1351 | 2991 | 16 | 29.058 |

每组业务 POST、新增执行、绑定、聚合、成功回执均为零。现有任务状态版本、回执散列和完成时间不变。旧读请求被拒，同名兄弟修订仍可读。Workspace 的父子简报与 D 的固定分析属于不同工作量，无速度排名。样本不足以推断线上分位数。

[L2](../eval/evidence/en-02/reg-l2.jsonl) 12/12。旧门槛在刚过截止时取样，两个 idlePreview 仍为 true，此时新读已拒绝。R1 等待的是有界清除。两者观察点不同。[H1](../eval/evidence/en-02/reg-h1.jsonl) 16/16，CSV 65.239 秒、XLSX 62.476 秒，每格式诊断事件 97，未复现上传 422。历史根因未知。

### 机制和范围

- 新进程的保留区 Workspace 和 Studio 页面由服务端标记启用。旧实例不重启，未把本次结果算到正在使用的 8816 或 8826。独立上传页、旧样例模式、生产和机器实际休眠不在本轮范围。
- [共享前端复核](../frontend/workspace/access-watch.js) 在可调度前台每 6 秒发起一次只读探测，4 秒内未完成即停止。使用同源、禁缓存 GET，不调用旋转 CSRF 的恢复接口。先核对会话与用户，再检查项目内可用修订。Workspace 依据已选修订与父子任务核对结果。D 依据当前分析的全部来源和历史记录核对。已有服务端授权、期限、签名、回执和事务控制保持。未增加后台写入或服务器推送。
- 切回、恢复事件、重新聚焦与时钟跳变先遮蔽并阻止交互。只允许当前探测解除遮蔽，选择变更需另行核验。断网事件、运行超时、无法核验与授权失败清除页面，提示用户主动重验，重新走原授权链。正常读取无旧数据回填。恢复过程中断的未知写入需先查已有版本或任务。既有队列中的未完成任务仍有原来的按任务恢复协议，本轮浏览器零写结论限已完成记录。
- 设计依据为 [Chrome 页面生命周期](https://developer.chrome.com/docs/web-platform/page-lifecycle-api)、[MDN 联网状态](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/onLine) 和 [计时暂停行为](https://developer.mozilla.org/en-US/docs/Web/API/AbortSignal/timeout_static)。页面信号仅用于提前收起和要求复核。浏览器被冻结时无法执行脚本。切换页面和采样都会增加请求，慢库可能触发安全停止。未承诺实时清屏或高并发服务水平。
- 回退须先停止隔离演练并关闭相关页面，保留失败行。在全新隔离库对照旧版本，不能把过期数据重新开放给用户。主会话需独立复跑 R1。第三轮真人反馈和 PM-01 决策仍缺，禁止把工程数据计作 UAT。

### 复现和计数

原仓根目录，使用 analytics-agent-env/bin/python。每个输出路径必须尚不存在。上传与 8796 旧回归需要单独新建、随机口令、仅回环高端口、Compose 锁定的 pgvector/PG17 容器。仅对该临时容器配置 POSTGRES_HOST、POSTGRES_PORT、POSTGRES_DB、POSTGRES_USER 和 POSTGRES_PASSWORD。勿连接体验库。8836 自动创建独立短期实例，需本机 Docker 已有固定镜像，均要求 Chrome 和 Node。按顺序运行，不并发占用端口。

```sh
py=analytics-agent-env/bin/python
d=$(mktemp -d)
"$py" -B -m scripts.verify_upload_faults "$d/upload.jsonl"
"$py" -B -m scripts.verify_reliability "$d/browser.jsonl"
"$py" -B -m scripts.verify_retention_recheck "$d/l2.jsonl"
EAC_LOCAL_TRACE=1 "$py" -B -m scripts.verify_history chrome "$d/h1.jsonl"
"$py" -B -m scripts.verify_retention database "$d/l1db.jsonl"
"$py" -B -m scripts.verify_retention chrome "$d/l1chrome.jsonl"
"$py" -B -m scripts.verify_navigation "$d/navigation.jsonl"
"$py" -B -m unittest tests.db.test_local_auth tests.db.test_project_authorization tests.db.test_retention tests.db.test_round_two_uat tests.db.test_product_dataset_upload tests.db.test_monthly_brief
"$py" -B -m scripts.studio_uat verify "$d/p1.jsonl"
"$py" -B -m unittest discover -s tests
node --test frontend/workspace/tests/*.test.js frontend/studio/tests/*.mjs
```

- 启用保留区的 [L1 库](../eval/evidence/en-02/reg-l1db.jsonl) 与 [Chrome](../eval/evidence/en-02/reg-l1chrome.jsonl) 各 16/16。[导航](../eval/evidence/en-02/reg-navigation.jsonl) 双语宽窄屏 32/32。H1 和导航沿用原未开保留区的配置，只计兼容性。前端 44/44，包含未知上传、计时、迟到、换源、身份与父子关联反例。
- 鉴权、项目、保留区、第二轮配置、产品上传与月报隔离库共 32/32，65.825 秒，含事务竞态 1/1。[P1](../eval/evidence/en-02/reg-p1.jsonl) 16/16，61.796 秒。离线 975/975，20.755 秒。

独立复验补充 · 8629f10 为 HOLD 19/24，见 [W1 诊断与重验](wake-review.md)。此前工程通过记录保留。

2026-12-19 · [W1](wake-review.md) 已按原时限完成双轮 48/48 与隔离控制。工程结论待独立复验。独立首错仍缺当时的浏览器与请求分段证据。
