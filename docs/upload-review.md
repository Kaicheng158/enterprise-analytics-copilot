# EN-02 · U1 第二份上传诊断与退出标准

## 现场与分母（先冻结）

主会话在 f3e3268 的独立专项 4/4、跨时限清屏 1/1（4048 ms）。只读核对其本机 control、first、second 三份脱敏记录。[W1](wake-review.md) 独立首轮 18/24，第二轮 24/24，合计 **42/48 HOLD**。Workspace CSV 两轮均 6/6，唤醒 1406、1465 ms。首轮 Studio CSV 组共 17.724 秒，六项均未到。主会话栈 verify_reliability 145→25、verify_regions 98→88 与该版第二份修订 POST 非 200/201 断言吻合。无状态码、响应码或解析资源记录。耗时包含建库等准备，不能判作 422、浏览器错误、解析超时或 W1 唤醒失败。两入口此时走同一 HTTP 夹具，还没启动 Chrome。H1 的历史 422 和更早 19/24 独立保留。

## 有限方案

1. 只加隔离测试观测。记录每组两次真实上传的顺序、客户端状态与服务端响应头状态、封闭错误类别、总耗时和连接开销。分别测量校验、持久化解析，包含进程入口 CPU、峰值驻留量、退出与父端回收、耗时及已知失败阶段。未到、未知、传输中断分列，未知值不得转储。禁止路径、标识、正文、异常消息、凭据、业务数据。先测白名单与传输缺失。所有 POST 单次发送。
2. 新 8836 合成实例，轻入口一次正常 CSV 连续 V1/V2，另四个新项目分别在成功 V1 后尝试一次 V2。真实错误 Origin 403、非法字节 422，分别注入校验 worker_failure 和持久化 parse_timeout，预期两种不同 503。客户端和服务端状态、分类、阶段均匹配，V1 可读、版本和用量不增、无新分析。正常 1/1、负例 4/4 分列。注入只验证诊断，不指认事故。
3. 修正前仅一次带观测的原 R1，全四组 24 项，记录八次准备上传，先前中断导致未到的照计。对照 [D1](studio-d-gate.md) 已知的 spawn 重入风险，用新解释器交替导入 verify_reliability 和 studio_uat 各两次，随后导入同一解析服务，记模块数、CPU、耗时和峰值。独立入口探针不代替实际子进程测量。若两对 CPU 均至少两倍且额外至少 200 ms，并由实际子进程入口开销同向印证，视为可修的夹具开销。两倍用于排除轻微波动，200 ms 约为 CPU 限制的 1/15，均非新增产品 SLO。仅在直接证据指向产品时改产品。未复现仍保留未知，禁止用对照代填首错。
4. 有实质修正才重测入口同样两对、专项 4/4、跨预算 1/1、连续两轮完整 R1 各 24/24 合计 48/48。原 240 秒、2500/4000/7000/10000 ms 各自起点、清屏、重开、无重复副作用、授权、解析与资源限制不变。每组新实例，禁止重试、挑格重测、刷绿。随后按 W1 各一次上传 10、L1 库与 Chrome 各 16、L2 12、H1 16、导航 32、P1 16、相关隔离库 32、离线和前端全量。任何失败或未到保留分母，未达标保持 HOLD。
5. 仅新建回环合成夹具。8816、8826 不参与。独立复验与真人签收分列，PM-01 和 MVP HOLD。历史 FAIL/HOLD、PV2-05c 和 USD 0.245 不变。

## 观测范围和命令

使用项目虚拟环境 Python，-B，独立空目录。每行一组，文件以排他方式新建。所有检查串行，绝不指定旧实例。仅 [R1 夹具](../scripts/verify_reliability.py) 的两次上传在 [观测范围](../scripts/upload_observer.py) 内临时包装客户端、两个解析调用点及 spawn 进程，使用原目标、原参数和原守卫。局部替换是进程级的，只适合隔离的串行测试进程。服务端用 [测试中间件](../scripts/wake_observer.py) 分开记录准备上传和唤醒。此处只测 HTTP 夹具，未为用户页面增加日志。

- 客户端 status 为实际响应码，未收到为 null。prepare、send、response、contract 分别代表构造、发送、等响应、收到成功头尚未验证返回对象。非成功只从至多 4096 字节中白名单提取 detail.code，拒绝后不重发。server.status 为服务端响应头状态，0 表示未返回，缺条目表示中间件未观察到。耗时可嵌套，不能相加。
- validation / persistence 两次解析各自记录进入目标前的进程累计 CPU、进入与返回时进程峰值 KiB、父端耗时、退出码和父端回收动作。提前退出可能没有子进程采样，峰值只到最后一个采样点。收到有效结果后父端也可能回收尚未退出的进程，不能仅凭负退出码认定崩溃。按阶段与结果联合判断。共享计数有少量观测开销，未延长预算。

```sh
py=analytics-agent-env/bin/python
d=$(mktemp -d)
"$py" -B -m unittest tests.test_upload_observer
"$py" -B -m scripts.verify_upload_observation "$d/negative.jsonl"
for entry in verify_reliability studio_uat verify_reliability studio_uat
do
  "$py" -B -c 'import sys,time,resource,importlib; t=time.monotonic(); importlib.import_module("scripts."+sys.argv[1]); import backend.datasets.service; print(sys.argv[1],len(sys.modules),round(1000*time.process_time()),round(1000*(time.monotonic()-t)),resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)' "$entry"
done
"$py" -B -m scripts.verify_reliability "$d/before-r1.jsonl"
```

修正前观测版单测 2/2，覆盖未知值、异常文本隔离与未收到响应时只发送一次。[轻入口](../eval/evidence/en-02-u1/negative.jsonl) 正常 1/1，CSV V1、V2 均 201。另四个新库的 V2 拒绝 4/4。403 未进解析，422 校验拒绝文件（内部细类记录 other），注入的校验 503 记录 receive/eof，持久化 503 在校验通过后记录 parse_timeout。四例均保留唯一可读 V1、原用量与零分析。

[修正前入口](../eval/evidence/en-02-u1/before-import.jsonl) 663 对 258 模块，CPU 1414 对 301、1394 对 258 ms。[单轮](../eval/evidence/en-02-u1/before-r1.jsonl) 24/24，八次上传均 201，第二份 Studio CSV 3017 ms。16 次解析进程进入目标前累计 CPU 1328–1631 ms，峰值 128944–130220 KiB。轻入口正常组四次为 292–346 ms。16 次均已收到成功结果，退出码 −15 伴随父端 terminate。两对入口和实际进程均满足预定修正条件。只减去验证进程重入时无用的 Web 与数据库依赖，保留每个请求的两次独立解析。未复现独立首错，不能追认其状态、资源触限或产品原因。

## U1 修正与复验

原 [verify_reliability](../scripts/verify_reliability.py) 在模块加载时就导入数据库、服务与浏览器测试依赖。macOS 的 spawn 解析进程也重入该模块。新反例在干净解释器以 __mp_main__ 重入，原版 2/3，命中 fastapi、psycopg、uvicorn 和三个脚本模块。将依赖导入移入父进程驱动方法，三项通过。另按服务实际错误枚举补齐认证、请求、存储与编码白名单，原始 other 保持原记录。无产品代码改动，不改变 V1/V2 样本、两次解析、事务、授权、Chrome 脚本和时限。

按前述相同顺序重做两对入口探针，[新入口](../eval/evidence/en-02-u1/after-import.jsonl) 均为 258 模块，CPU 288 对 267、270 对 252 ms。隔离专项 4/4（14.927 秒）。[跨预算对照](../eval/evidence/en-02-u1/after-control.jsonl) 1/1，4035 ms 安全清屏，迟到响应不恢复。接着 [首轮](../eval/evidence/en-02-u1/after-first.jsonl) 和 [次轮](../eval/evidence/en-02-u1/after-second.jsonl) 各 24/24。以下每格为两轮 ms。

| 入口 | V1 上传 | V2 上传 | 唤醒 | 重开 |
|---|---:|---:|---:|---:|
| Workspace CSV | 1042 / 991 | 1168 / 943 | 1073 / 957 | 3045 / 2413 |
| Studio CSV | 1064 / 1176 | 1069 / 979 | 682 / 566 | 793 / 833 |
| Workspace XLSX | 1140 / 1191 | 1182 / 969 | 1411 / 956 | 2860 / 2424 |
| Studio XLSX | 1167 / 1126 | 1010 / 953 | 511 / 509 | 793 / 738 |

16 次上传的服务端与客户端均为 201，32 次解析均完成、退出码为 0、父端无强制回收。进入解析前 CPU 272–392 ms，峰值 32212–34028 KiB，单次解析 343–579 ms。离线清屏 2–4 ms，过期后 2525–4077 ms 观察到清除。各组任务、回执和业务写入未增加。W1 结果读取仍为 Workspace 一次建连、Studio 三次。测量仅代表本机合成负载，不能推出产品性能分位、消除真实上传风险或补签原独立失败。

### 复验方法

从原仓使用新的空目录，保持旧体验实例。确认 8836 空闲，Docker 本机锁定镜像、Chrome 和原环境可用。运行下列命令各一次。即使第一轮失败也保留首份文件和独立的第二轮，禁止替换任一轮。原始栈只留本机。若再失败，先按 uploads 的 revision 对齐服务端与客户端、校验与持久化、退出与清理，再查唤醒请求。禁止推断缺失状态或自动重发。

```sh
py=analytics-agent-env/bin/python
d=$(mktemp -d)
"$py" -B -m unittest tests.test_upload_observer
"$py" -B -m unittest -v scripts.verify_report_reads
"$py" -B -m scripts.verify_reliability "$d/control.jsonl" --deadline-control
"$py" -B -m scripts.verify_reliability "$d/first.jsonl"
"$py" -B -m scripts.verify_reliability "$d/second.jsonl"
```

### 旧回归与交接

按 [R1 原隔离与命令](reliability.md#复现和计数) 串行运行其余回归各一次，浏览器 R1 使用上面的连续双轮，不再单跑。只用新建临时库和合成数据。结束时 8796、8836 已释放，8816 与 8826 监听进程和原五个容器保持。

- [上传](../eval/evidence/en-02-u1/ureg-upload.jsonl) 10/10。[L2](../eval/evidence/en-02-u1/ureg-l2.jsonl) 12/12，两格式刚过截止仍可见旧预览，主动读取已拒绝。与 R1 限时清除区分。浏览器冻结或真实整机睡眠时的行为未测。
- [H1](../eval/evidence/en-02-u1/ureg-h1.jsonl) 16/16，CSV 59.618 秒、XLSX 59.368 秒，各 97 个事件，无诊断失败。L1 [库](../eval/evidence/en-02-u1/ureg-l1db.jsonl) 和 [Chrome](../eval/evidence/en-02-u1/ureg-l1chrome.jsonl) 各 16/16，[导航](../eval/evidence/en-02-u1/ureg-navigation.jsonl) 32/32，[P1](../eval/evidence/en-02-u1/ureg-p1.jsonl) 16/16（45.230 秒）。相关隔离库 32/32（含竞态，64.771 秒），离线 978/978（含新增三项，20.104 秒），前端 44/44。
- 工程门槛已达，交主会话独立复验。W1 独立 42/48 HOLD 和历史 19/24、H1 上传 422 未定因均保留。该修正仅消除已测得的夹具开销，不能证明首轮上传故障已解决。真人 UAT 未签收，PM-01 与 MVP HOLD。

## 主会话独立复验

2026-12-19 · 6379a37。以下是主会话提供的独立复验汇总，与前述工程日志分列。未收录独立原始日志，也未用工程日志替代。

| 判据 | 独立结果 |
|---|---|
| 上传观测、连接专项、超时清屏 | 3/3、4/4、1/1（4015 ms） |
| R1 原双轮 | 24/24、24/24，共 48/48 |
| 上传和解析 | 16 次上传双端均 201，32 次解析成功 |
| 重复副作用 | 重复写入、任务、聚合、回执均为零 |
| 分段耗时 | Workspace CSV 唤醒 1186 / 1469 ms，Studio CSV 第二份上传 1022 / 999 ms |

U1 工程与独立复验均通过。主会话在空闲时仅切换 8826 Web，核对原配置、版本数和历史摘要一致，两个入口均确认新标记。该交接不包含用户库内容。原 19/24、42/48 HOLD 原样保留，首轮缺失的 HTTP 状态未补推，历史 422 未定因，真实整机休眠未测。真人体验见 [第三轮](uat-round-three.md)。
