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
