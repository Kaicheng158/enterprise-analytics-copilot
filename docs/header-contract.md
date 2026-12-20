# F2 · 显式列头、金额方向与历史复核

2026-12-21 · 主会话复验原 20/20 通过，保留原始 9 组漏拒。原表与映射美元别名一致性另见 [C1](table-business.md)。

后续 [V0 通用金额角色修正](offline-validation.md) 增加异类度量校验。原 F2 分母、历史结果和独立复验状态不改变。

2026-12-19，原分支 26c2a28。主会话独立 F1 依次通过 mapping 6/6、browser 16/16、pairs 10/10、pair-ui 4/4、revoked 4/4、period 10/10、review 18/18。离线 990/990，前端 49/49。E1 两臂硬判各 24/24，完整覆盖固定 6/24、自适应 24/24。合成例应结 17.00、实付 15.99、差 −1.01。US-13 仅为受限确定性工程验证，独立留出、真人与模型价值未验。

附加独立反例触发 US-06、US-12 HOLD。前端和真实 CSV 链路都允许手动把 AUD 指定为 USD，发布 USD −0.01；也允许互换 paid 与 due，发布 +0.01，正确应为 −0.01。原 F1 通过与这两项失败并存。未经证明不能把旧回执当作口径正确的证明。

## US-11 契约增补与冻结

1. [F1](foundation-sprint.md) 的粒度、同月、同币、唯一键、分精度、零容差和实付减应结不变。角色、类型、单位须与原列名的明确证据同时一致。中英文别名、大小写、全半角和常见分隔符归一只用于识别，不重写原列名、文件、键或修订。金额角色没有互换或改作销售额的权限。
2. 支持 USD、CNY、EUR。明确但不支持的币种、互斥币种、矛盾角色或单位绑定到非金额字段一律不发布，提示核对来源。不把未知币种当成未标单位，不自动换算。含混的货币符号需明确确认，缺少单位不得默认。未知且无矛盾的列可由用户映射。原有无角色合同保留原摘要与读取边界，不据此自动授予核对角色。旧错误合同不迁移、不改写，不得通过重开、幂等重放或换问法恢复错误结果。
3. 判据适用于新建隔离实例。按原先实现先在前端及新 8836 CSV 真实发布两项红例。旧 Web 停止后只在本次合成夹具上换新 Web，核对两条失效历史以及正常旧记录可读。真实旧 UAT 不登录、不重启。缺任何现场证据单列。

## 执行顺序与门槛

- 前后端共用对照覆盖明确角色、支持与不支持的货币、冲突、歧义、未知列和旧合同。直接调用 mapping 时不可依赖服务端提示完整。两条原红例必须转绿。CSV 与 XLSX 各用英文和中文列头，直接 API 每组至少验证不支持币种、受支持币种错选、角色互换两个方向、冲突、未知列合法映射及正确差额。非法请求前后核对版本、配额、写入账本、任务、绑定、聚合、回执和会话无新增。禁止只靠禁用按钮。
- Chrome 英文桌面 CSV、简中窄屏 XLSX，各自检查显式错选、币种阻断、提示、未知列手动确认和合法核对。错误映射不得发正式上传。原 F1 七组全跑。离线、前端全量，相关隔离库与上传、持久化、U1 复核保持原门槛。所有预定项一次，失败、中断、未到保留原分母；修正后重跑受影响矩阵，不用补格抵扣。
- 未解决的业务错误、错误绑定重开、越权或副作用均保持 HOLD。工程通过交独立复验，不替用户签收。UX-01、PM-01 暂缓，MVP HOLD。保留历史 FAIL/HOLD、05c 与累计预留 USD 0.245。

## F2 原版复现 HOLD

冻结后只增加测试。前端 node --test frontend/studio/tests/header_contract.mjs 使用 [共享向量](../tests/header_contract.json)，在没有服务端提示的情况下按真实列名显式调用 mapping，原版 8/30，22 个漏拒，含前三个独立反例方向。原产品代码经 [verify_header_upgrade](../scripts/verify_header_upgrade.py) 的新建 8836 库真实 CSV 上传。两侧均为键 001，订单和结算各一行，原金额分别为 10.00、9.99。错误接受 AUD 后差额为 −1 分，互换列后为 +1 分。另建未知列合法映射与无角色旧销售合同两份正常历史。以上都在独立库执行，产品代码未改时即已复现。保留 7 项任务与原回执作为后续不新增、不改写的对照。

## F2 映射修正与历史复核

后端 [列头策略](../backend/product_facade/column_roles.py) 以原列名独立提取角色、单位与冲突。只对匹配副本作 NFKC、驼峰和大小写归一。前端 [确认表单](../frontend/studio/mapping.js) 使用相同规则，在变更和提交两处检查。策略文件由服务端持有，静态副本有一致性测试。明确的列义是约束，未识别的列义要求用户指定。单独的 $ 或 ¥ 不自动选币种，用户须明确确认兼容的支持币种。冲突或不支持时要求核对原表，不能强行覆盖或换汇。

服务端在 DatasetUploadMetadata 的合同校验时拒绝，仍需解析器验证实际列头与顺序。旧修订在授权后按已保存的列复查，Studio 列表在项目授权栅栏内按请求去重检查修订，重新执行、重开及幂等返回均走修订复核。保留原文件、会话与回执，不改旧摘要，不授予无角色旧表核对能力。错误历史隐藏，原授权用户需核对来源后重新上传。历史列表可能增加首次读取开销，大规模历史未压测。

- [同库升级](../eval/evidence/header-contract/upgrade.jsonl) 在 253ee47 的原产品上执行虚拟环境 `python -B -m scripts.verify_header_upgrade <新日志>`，仅在两版代码之间暂停一次，停本次临时 Web 后加载修复。错误历史 2/2 不可列出、直接重开、原号重放或新号提交。合法 2/2 原样返回，含正常未知列与无角色旧销售记录。原 7 项任务和对应绑定、聚合、回执计数不变，版本、存储操作、配额、写入账本和会话计数相同。此命令专用于跨版本，不能在已修复版单独运行来声称复现。
- [API 首轮](../eval/evidence/header-contract/headers.a.jsonl) 8/8，[浏览器首轮](../eval/evidence/header-contract/header-ui.a.jsonl) 6/6。每种格式用两种语言各直接提交 5 项冲突和 1 项旧合同省略角色，均 422，零新增。Chrome 在英文桌面 CSV、简中窄屏 XLSX 手选 5 项冲突并触发提交事件，均无正式上传。每种语言合法未知列明确选择后可对账，实付减应结 −0.01。
- 首轮后探测发现 PLN 前置、USD/PLN 和 CZK 后缀漏拒，中文“应结算金额”被识别为冲突。扩展静态排除表至本机 Node ICU 78.3 的 Intl.supportedValuesOf("currency") 除三种支持码外的代码，补复合词边界，旧预览同样复核。旧预览使用服务层单测，未再次进行跨版本切换。该词表有限，普通词与缩写重名可能保守拒绝，未标注、非标准缩写或错误源文件的真实含义仍需人工核对。
- `python -B -m unittest tests.test_header_contract tests.test_studio_mapping` 10/10，`node --test frontend/studio/tests/header_contract.mjs frontend/studio/tests/mapping.mjs` 33/33。共享原 30 条向量两端均通过。补强后执行 `python -B -m scripts.verify_foundation <模式> <新日志>`，[headers](../eval/evidence/header-contract/headers.b.jsonl) 8/8，[header-ui](../eval/evidence/header-contract/header-ui.b.jsonl) 6/6。原 F1 与其他回归另列。

## F2 关联回归与独立复验交接

开发分支 d452a2f 的工程回归，全部在本轮新建的本机合成环境完成。原 F1 和独立反例的历史结果保留。以下数字逐项从脱敏日志复核，不把首轮与补强后的成功相加。

| 验证 | 通过 | 证据与边界 |
| --- | --- | --- |
| 原 F1 七组 | 68/68 | [mapping](../eval/evidence/header-contract/mapping.a.jsonl) 6、[browser](../eval/evidence/header-contract/browser.a.jsonl) 16、[pairs](../eval/evidence/header-contract/pairs.a.jsonl) 10、[pair-ui](../eval/evidence/header-contract/pair-ui.a.jsonl) 4、[revoked](../eval/evidence/header-contract/revoked.a.jsonl) 4、[period](../eval/evidence/header-contract/period.a.jsonl) 10、[review](../eval/evidence/header-contract/review.a.jsonl) 18 |
| 全量前端、离线 | 80/80、997/997 | Node 无跳过，虚拟环境 unittest 20.939 秒 |
| 关联隔离 PostgreSQL | 85/85 | Compose 锁定 pgvector 镜像，随机回环端口，123.227 秒 |
| 上传故障、持久化重启 | 10/10、16/16 | [双格式分类](../eval/evidence/header-contract/upload.a.jsonl)、[P1](../eval/evidence/header-contract/p1.a.jsonl) |
| U1 | 4/4、1/1、48/48 | 连接专项 12.621 秒，[超时清屏](../eval/evidence/header-contract/control.jsonl) 4021 毫秒，[首轮](../eval/evidence/header-contract/first.jsonl) 和 [次轮](../eval/evidence/header-contract/second.jsonl) 各 24/24。16 次上传双端 201，32 次解析成功，零重复写入、任务、聚合和回执。唤醒 514–1184 毫秒 |

复验用本地虚拟环境和已安装 Chrome，按 [F1 隔离要求](foundation-sprint.md) 使用全新临时目录与独立 PG，禁止连接现有用户配置。每个模式输出新文件，保留失败，禁止自动重试。跨版本验证见上节，仅修复后新建夹具不含错误旧历史。

```sh
py=analytics-agent-env/bin/python
d=$(mktemp -d)
for gate in headers header-ui mapping browser pairs pair-ui revoked period review; do
  "$py" -B -m scripts.verify_foundation "$gate" "$d/$gate.jsonl" || break
done
node --test frontend/workspace/tests/*.test.js frontend/studio/tests/*.mjs
"$py" -B -m unittest discover -s tests
# Run the database suite only with a fresh, isolated PostgreSQL environment.
"$py" -B -m unittest tests.db.test_{local_auth,project_authorization,retention,round_two_uat,product_dataset_upload,monthly_brief,private_dataset_persistence,private_dataset_lifecycle,dataset_analysis_tools,dataset_agent_integration}
"$py" -B -m scripts.verify_upload_faults "$d/upload.jsonl"
"$py" -B -m scripts.studio_uat verify "$d/p1.jsonl"
"$py" -B -m unittest -v scripts.verify_report_reads
"$py" -B -m scripts.verify_reliability "$d/control.jsonl" --deadline-control
"$py" -B -m scripts.verify_reliability "$d/first.jsonl"
"$py" -B -m scripts.verify_reliability "$d/second.jsonl"
```

US-06、12 工程通过，独立 HOLD 待主会话复验，不代签。US-11 补充契约已执行。US-13 仍限 F1 受限确定性场景，未触碰独立留出，未验证真人或模型增益。原端口 8816、8826 监听进程和原五个容器未变，未切换旧实例，本轮临时端口已释放。保留 19/24、42/48、历史 422 未定因、真实休眠未测、既有 FAIL/HOLD、PV2-05c 与预留 USD 0.245。UX-01、PM-01 继续暂缓，MVP HOLD，未合 main。

## P0-F2 金额量纲及方向冻结

主会话在 9f251ca 独立复核原前端 31/31、相关后端 10/10，额外 20 组中 9 组前端、契约与双格式解析均漏拒，未验发布。a2e0f6b 与该版在这些路径没有增量。具体独立用例不作为开发输入。以下为另外构造的工程集，不能自签原 20 组。

- [80 个新增合成向量](../tests/money_headers.json)，56 拒绝、24 合法。前端不传服务提示直接映射，后端真实上传契约和带列定义的 CSV、XLSX 内存解析，各 80/80。无绑定的检查只读列头以便提示，不能发布。金额量级、分币及未确认的换算关系不绑定为基础货币，原币与角色独立检查。不能把未知金额列、正常中文含“分”的词、已付与应付或合法复合币种互相混淆。
- 同库跨版实验，仅新建临时 8836。修复前每种格式尝试三项错误及一个合法配对，记录实际发布。停本次临时 Web，再以修复后的 Web 复核这批历史，错项不得列出、直读、重放或换号再算，合法对照原样可重开。旧版本、额度、写账、会话、任务、绑定、聚合和回执不变。若未发布绝不伪造旧历史。
- 修复后双格式 API 对新增拒绝集逐项检查 422 和零副作用。另测真实字节与申报列名不符。英桌面 CSV、简中窄屏 XLSX 通过真实 Chrome 检查三类冲突、强制触发提交和合法未知列，错误零正式上传。原 headers、header-ui、measures、F1 七组、前端离线、相关 PG、上传故障、持久重启与 U1 原门槛不变。每版一轮，保留失败，实质修正后复跑影响路径。另检本机原表复用边界，T3 继续 P0，MVP HOLD，旧体验及原库不操作。

## P0-F2 修复前发布复现

以 4678712 未修改的产品运行 `node --test frontend/studio/tests/money_headers.mjs`、`python -B -m unittest tests.test_money_headers`，映射和契约各 27/80（各错放 53，合法 24 全部接受）。内存 parse_core 只检查列名和类型，CSV、XLSX 各 24/80，均错放 56。以 USD 作单位的千美元金额、紧连复合词的 AUD 金额与已支付错选应结在两种格式下都真实发布错误结果。这一结论只针对本轮合成数据。

[首次升级演练](../eval/evidence/money-headers/upgrade.jsonl) 产生 6 份错误和 2 份合法历史，夹具各格式都复用相同的结算内容，实测任务、绑定、聚合各 10，成功回执 20，未达 16/16/16/32，未进入升级。改用逐配对唯一的合成键，不降低门槛，第二次原版真实发布结果相同且达到任务分母。仅停本次临时 Web，待加载修复。跨版本测试为 `python -B -m scripts.verify_money_upgrade <新日志>`，在旧产品上启动，按提示在临时 Web 已停止时切换实现。

## P0-F2 量级、币种及方向修复检查点

将[列头证据](../backend/datasets/column_roles.py)下沉到数据集层。以完整货币术语和驼峰边界识别前后缀，避免拆开普通单词。先拒绝倍数及次级币值，再辨别已支付、应支付和未确认，最后复核币种及角色。网页和服务端使用同一规则，提交时不能依靠预选值。无绑定的检查仍可供查看；绑定解析须匹配实际列名、顺序和合同。未知中性列仍需用户给定角色与单位，程序不折算。

- 首修原 80 组通过，追加[12 项组合](../tests/money_combinations.json)后合计 86/92。前置缩写加复合词、未知前缀、拼音分币共 6 个漏拒，补边界后无提示映射、契约及两种内存解析各 92/92。原后端加新增金额模块 14/14，前端全量 205/205，离线 1069/1069。
- [同库升级](../eval/evidence/money-headers/recheck.jsonl)前真实发布 8/8，独立内容任务、绑定、聚合各 16，成功回执 32。升级后 6 份错项从列表排除，直读、原键及新键均拒绝。2 份合法对照逐项相等。每次核对前后快照相同，无新任务、回执、占用或历史改写。
- 在前述命令循环加入 [amounts](../eval/evidence/money-headers/amounts.a.jsonl) 和 [money-ui](../eval/evidence/money-headers/money-ui.a.jsonl)。每格式 56 个无效请求和 1 个文件与合同不符均为 422，持久化计数不变。各 3 币种合法对照的实付减应结均为负 25 个最小单位，重开相等。Chrome 英文桌面 CSV、简中窄屏 XLSX 各 4/4，含强制提交和合法未知列。新增组合只计单元层，未替代主会话独立 20 组。
- 开放式词汇、错误标注或与列头相矛盾的实际业务含义不能由语法保证。原回归另列，US-06/12 独立 HOLD，T3 业务和 MVP HOLD。未切换在用 Web。

## P0-F2 原门槛回归完成

本轮脱敏分项与[旧列头接口记录](../eval/evidence/money-headers/headers.a.jsonl)同目录，以脚本输出原行保存。执行上方原命令，循环顺序为 amounts、money-ui、headers、header-ui、measures、mapping、browser、pairs、pair-ui、revoked、period、review，每种格式及每个步骤均到达。新门槛和历史发布见前节。仅使用独立临时实例。

| 门槛 | 工程结果 |
| --- | --- |
| 旧列头接口、Chrome、异类度量 | 8/8、6/6、28/28 |
| F1 七组（按原顺序） | 6/6、16/16、10/10、4/4、4/4、10/10、18/18 |
| 关联 PostgreSQL | 锁定镜像新库，85/85 |
| 上传故障 | [首次](../eval/evidence/money-headers/upload.jsonl) 0/10。未传入临时 PG 连接，夹具 setUpClass 在建库前 OperationalError，未发业务请求。配置独立回环 PG 后[原门槛](../eval/evidence/money-headers/upload.pg.jsonl) 10/10 |
| 持久重启、连接隔离、超时控制 | 16/16、4/4、1/1（4026 ms 清屏） |
| U1 原双轮 | [第一轮](../eval/evidence/money-headers/first.jsonl) 24/24，[第二轮](../eval/evidence/money-headers/second.jsonl) 24/24。唤醒 569–1535 ms，16 次上传均 201、32 次解析成功，重复写入、任务、聚合、回执均零 |

重验时使用项目虚拟环境和 compose 锁定的本地镜像，DB 测试和上传故障脚本都需要指向本轮临时库的 POSTGRES_HOST、POSTGRES_PORT、POSTGRES_DB、POSTGRES_USER 和 POSTGRES_PASSWORD，不接入原 UAT。8836 各脚本顺序运行，原超时和解析上限保持。T3 追加后离线 1072/1072、前端 205/205。未补签独立留出，不能用公开工程集抵消主会话的 9 项漏拒。历史 19/24、42/48、422 未定因和真实休眠未测继续保留。UX-01、PM-01、第三轮 UAT 暂缓。PV2-05c 待办，USD 0.245 预留不变。
