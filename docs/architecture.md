# Architecture

**[固定实例的邮件验证](studio-owner-mail.md)** 发信前核对账号、收件证明、项目权限和事件。旧账号补验只更新通知证明，登录方式不变。没有订阅迁移，调度与真实投递的验收分开。

**[项目设置与每周调度](studio-weekly-settings.md)** 旧计划验签后兼容周一，新的星期仅决定触发日。报告仍以周日为截止日。计划与邮件偏好共同提交时在同一项目事务内检查版本和权限。日历仅在浏览器生成。

**[ST-DECIDE / ST-HYBRID · 对话状态和执行图](studio-dialogue-v8.md)** 签名父轮分别恢复工具、金额和筛选。规划仅选择指标和可复算的维度。交叉核对在排名裁剪前完成，索引有独立授权校验和原件回退。

### [ST-DECIDE · 预测方法咨询](studio-method-advice.md)

问答在调用供应商之前分流。`advisory.method_advice` 解析意图和签名分支，限定范围时复用隔离重算，`forecast_guidance` 只读取已核对的历史面板。原预测执行和模型回执各自独立。

### 2027-01-01 · [规划 v7 与同源销售复盘](studio-v7-acceptance.md)

`live_studio` 输出受约束计划。`decision` 和 `decision_scope` 在本地校验目标、上轮排名、并列、排除栈和数据版本。`transaction_checks` 对齐全部商品的交易金额和行数，之后才截取展示。`report-reading.js` 提供后续问题草稿。

`operating_sales` 合并两条按商品排序的周汇总游标，核对总量，保留主要变动与冲销证据。`operating_routes` 只对同一原件、同一映射的交易复盘启用相邻周重算。`rolling_journal` 再比对第二周汇总，沿用原有权限、版本和到期机制。保存路径只生成汇总及核对索引，临时分析保留原行预览。`weekly-insights.js` 同时服务预览和已存复盘。旧文档缺少绑定时只走原复盘路径。

### 2026-12-30 · [每周分析与文件复用](connected-diagnosis.md)

`weekly.js` 组织入口，`enterprise.js` 在每次进入时读取有效文件的显示信息。主按钮复用项目上传和进度提示，文件大小由既有配置换算成约数，仍按字节校验。`weekly-journal.js` 仅在用户主动展开空闲项目的保存区时发起一次读取，接收新结果或恢复编辑时不触发此快捷读取。`weekly-monitor.js` 保留已设计划的状态与站内消息，未设计划从设置打开。无接口、数据迁移、权限或计费变动。回退前端时一并恢复对应脚本和样式。

### 2026-12-30 · [项目设置与单次确认](connected-diagnosis.md)

Studio 的 `enterprise.js` 管理弹窗退出和提醒入口。`operating-file.js` 在项目预填和单次确认中复用币种选择器，向既有接口只提交三字母代码或允许的空值。先取所选数据的单一币种，未识别时再参考复盘基准或项目默认值。手动调整后须重新确认范围。接口、授权、版本校验、留存和计算规则保持不变。

### 2026-12-30 · [交易日期的列级校验](connected-diagnosis.md)

operating_import 在识别阶段保留两种日期顺序的最早和最晚日期，向 operating-file 返回顺序提示。operating_sales 逐次从绑定的原文件校验日期，不采信前端传入的解析顺序。仅当首条以年份结尾的斜线日期有歧义时才额外读取定位依据，不缓存整列。周记录格式与授权保持不变。

### 2026-12-29 · [项目文件跨周授权](connected-diagnosis.md)

operating_routes 的两次写入均验证当前授权、会话及文件摘要，隔离计算后由 rolling_journal 生成 rolling-v1，沿用 weekly_store 签名、并发写入版本和到期时间。不同来源可按角色重映射，连续七天、度量、币种、退款及记录粒度必须匹配。文件与周汇总各自到期。计算阻塞时可通过独立命令槽撤回，过期写入不能恢复数据。

### 2026-12-29 · [每周分析与业务口径](connected-diagnosis.md)

固定工作台沿用同一上传版本。前端 weekly、workbench、enterprise 管理模式切换和版本有效期，operating-file 负责确认、加载默认值、周汇总和取证。后端 operating_routes 授权后用 operating-file-v2 票据把用户会话、项目版本、文件摘要与到期时间绑定。operating_import 再核验确认字段和列映射。operating_sales 在受限进程中按周和商品聚合，operating_detail 全量检查库存、发票和购买记录，最后截取预览。核算完成再验权。与模型账本、通用分析及保存基准的日志隔离。

operating_preferences 经账号授权、CSRF、项目锁与版本比对后原子替换本机签名文件，仅存允许的项目默认参数和版本元数据。未保存时按次确认。无需数据库迁移。回退时停止该版本 Web 进程，使用前一版本代码启动，保留原数据库和日志。旧版不读取新口径文件，旧票据不能用于新一轮核算。

### [ST-DECIDE v6](studio-flex.md#本机接续与多指标追问)

追问可携带同一维度的其他白名单指标，执行前再按具体范围校验。混合模式的 local_review 请求只接受已有签名的商品对比父轮，复用权限、原表版本和筛选，结果另起本机分支。原始模型输出不持久化。

### 2026-12-28 · [多轮决策和大表执行](studio-flex.md)

规划 v5 仍只接收当轮问题及白名单能力。服务端对已签名父轮解析指代，重新校验作用域，比较各自排名并核对金额。只在排序、交叉核验和敏感性复核完成后裁剪显示。隔离进程用内存 SQLite 管理行指纹与不同订单，Decimal 汇总金额。固定实例只接受事先已绑定的额度账本。

### 2026-12-28 · 商品排名、旧文件与证据边界

[大商品表](studio-wide-ranking.md)在导入时保存不发给前端的逐项聚合。决策、交叉检查和变化归因完成后才裁切报告。旧文件须在有效期内由隔离进程按原清洗规则回放，核对原结果后在内存复用，沿用原签名和授权。

### 2026-12-27 · 经营调查的四条数据路径

- [当前文件](connected-diagnosis.md)以原表版本、项目、登录会话、授权版本和到期时间签发确认凭证。请求来自同源登录页面，按两次鉴权、一次性隔离解析与有限证据返回处理。口径试算和审批演练各自隔离。当前文件的确认不改变任何持久指标定义。
- [开放问题](inquiry-expansion.md)从导入过程聚合最近可比窗口。受限的本地提问先检查指标、粒度和范围，再用所有商品的差额对账，对主要变动追加同星期对照和敏感性检查。追问使用已签名的历史上下文，变更筛选后按原表重算。
- [定期复盘](weekly-loop-next.md)沿用周一计划的项目锁、签名与版本控制。仅从已授权的合成只读源核对下一观察周。手动上传的文件仍由用户接续。
- [权限与汇总](scale-next.md)按可见字段和部门过滤 Parquet 合成快照，受限执行与审计仅运行在专用测试中。线上模型、外发邮件、正式企业授权和自动数据源发现均未开启。

### 固定本机体验库

[独立入口](operating-workshop.md#固定与临时入口)使用固定私有目录、单独实例签名、专用命名卷和 18854 回环地址。采用与持久项目一致的用户和项目授权，仍校验会话、版本和原始文件期限。临时库清理器及生产通道不认领该目录。临时演练与固定体验共用本地周检能力，固定入口拒绝外部邮件提供商。模型默认关闭，只有[显式绑定](studio-deepseek-practice.md)的入口才挂载混合模式。`PracticeAccess` 按固定库实例签名和用户 ID 核对授权，每次预留在原 SQLite 账本内核对来源目录和有效期。`StudioLive` 用 v3 受限计划选择调查。`business_pulse` 和 `decision_scope` 在本机核对指标、上轮签名上下文和原始记录。

### 隔离经营演练

[实现和边界](operating-workshop.md)以已登录项目的同源写入校验为入口。固定体验实例与指定的临时实例提供演练端点。服务端锁定项目、账号和当前会话，规则计算仅接收枚举和整数。审批凭证绑定会话、来源、规则、结果、版本与删除标记，版本提交和逻辑备份共用签名高水位。仅审批与撤销等持久变更写入文档事件链，未建设独立的企业不可变审计平台。受限列式引擎和 PostgreSQL 只读样本均在独立验收路径运行，不接受任意 SQL。

**ST-DECIDE · 商品决策。** 本地入口由 `brief.investigate_brief` 分流至 `decision.local_report`。已授权的模型计划和本地商品计划共用 `prepare → reconcile → live_evidence.execute`。前者保留模型回执，后者标为 `focus.local`。无跨模式父报告。服务端核对父轮签名、文件校验值、项目和到期时间。筛选须通过受限工作进程按原导入和排除规则重新计算，提交前再次验证。作用域和商品指代均不发送到模型上下文。用户在当前问题中手动输入的内容仍受当前模式的数据边界约束。

`product_inquiry.py` 逐指标绑定方向，按商品键核对交集与同一批记录的盈亏。`demand_probe.py` 最多核对 19,900 对商品，单列同价、同量和反例。年峰值仅使用对账成功的全月序列。调查结果与主面板共同签名，报告、摘要和演示复用原结果。无数据库迁移。回退时停止对应的临时实例，恢复上一版前后端配套资源，保留原有会话与预算边界。详见[验收与边界](studio-decisions.md)。

**MON-06 至 MON-09 · 注册邮箱复用。** [工程检查点](stage-zero.md#周报邮件与通知偏好)仅在一次性 Studio 预览开启，正式库不迁移。`backend/auth/signup.py` 对标准化账号、通道和一次性挑战做签名。先持久化冷却，再投递。验证在行锁下消费，失败计数落库，成功后与账号、密码摘要、审计同事务写入邮箱证明。密码恢复独立。旧账号无证明不推定已验证。只有本地模式在注册页展示回环 SMTP 收到的数字。真实模式的响应只返回挑战标识。

`weekly_monitor_routes.py` 核验同源、会话、项目和 CSRF。`weekly_mail.py` 仅保存签名证明标识，账号表是收件地址的唯一来源。读取与每次投递前校验账号状态、项目授权、通道和当前地址，不接受客户端覆盖地址、主题或正文。重置保留新版本号，拒绝旧标签页再次开启。历史项目验证码仅保留在旧协议隔离回归，注册模式拒绝 issue/verify。

周报和发件意图在同一项目锁与数据库事务中提交。只取新生成的站内事件。同周同次的新风险和周报合并，按订阅过滤。只投递风险时不包含其他商品。先持久化领取状态，再于第二个事务中核验权限、到期、事件与计划。已领取后状态未知的任务不自动重发。临时拒收分别延迟 60、300 秒，最多尝试三次。移除或暂停计划、改变授权范围、退订后取消相应待发任务。重置通知不关闭原有站内计划。

`weekly_mail_render.py` 根据授权的汇总生成中英文 HTML 及等价纯文本。样信使用内置合成例子，不查询用户文件。模板无外部资源。测试传输 `weekly_smtp.py` 用临时回环端口收取一封邮件，校验连接和完整报文，禁止转发。只对到达收件端的字节解析 MIME，每项目最多保留 10 封业务邮件。工作台的 `weekly-mail.js` 在禁用脚本的隔离框架内显示过滤后的正文。发件箱上限 8 项，偏好上限 28 天，停止预览销毁。

`brevo_delivery.py` 只在本人专用启动模式启用。固定 HTTPS 端点，拒绝重定向和收件人替换。请求前复核私有配置和本机滚动额度。以任务 ID 作为幂等键。201 且含消息 ID 仅标为已受理，不生成虚拟收件记录。未收到可信回执则停止自动重试。不将本机地址、密码、登录令牌、源文件或用户提问放入邮件。

**MON-03/04/05 · 仅限一次性登录预览。** [周一计划](stage-zero.md#周一计划与自动周报)在支持合成演练的项目展示。脚本 `studio_state.py` 仅在一次性配置中新建计划表和合成库，常规迁移不变。`weekly-monitor.js` 与 `weekly_monitor_routes.py` 使用当前账号的会话、CSRF 和项目权限。只有明确同意后才创建计划。前台刷新只取已保存状态和消息，调度由 `weekly_monitor.py` 随预览服务启动，每 30 秒批量检查最多 32 个到期项目。按所选时区推算周一，停机恢复时只处理最近完整周期。手动提醒不查询销售库。

调度使用服务端签名的计划，不保存登录凭据。每次执行都在项目事务锁内核对账号、所有权版本、项目状态、更新时点、到期和当前计划。写入使用版本检查，旧页面不能覆盖其他会话的变更。周报和消息同事务落库，按周末日期和消息类型去重，保留最近 6 版摘要和 32 条消息。项目改名、移入回收站后恢复或撤权使原授权失效，核验时拒用。暂停保留历史，移除删除计划和消息。重新选择来源或时区须确认重置历史，编辑不延长授权。

`weekly_feed.py` 在独立连接使用只读事务、受限角色与固定七列授权。固定查询只在源端聚合最近两个完整周，语句超时 2 秒。预置三种合成商品，每件商品每周必须有 7 个不同经营日。校验覆盖、币种和规则后使用与文件版一致的 `weekly.candidate`，金额以整数分计算。仅保存周汇总和发现，不支持任意地址、凭据或 SQL。新风险或相邻期风险全部解除才追加风险消息。缺数、延迟、失联单列提示，保留最近成功周报。无用户数据外发。

**原表匹配与提醒**　[周检入口](stage-zero.md#原表匹配与周一提醒)沿用独立受限进程。`weekly_mapping.py` 先找出至少三类表头锚点，其中两类属于日期、商品、件数、销售金额。对中英文别名做归一化，再以字符二元、三元组的近邻相似度给出弱候选。弱候选不自动采纳。样本只能降低可信度，最终在全量行上验证。已匹配列不使用公式缓存、布尔数值或日期金额，未匹配列不写入证据。

`weekly_routes.py` 区分发现凭证与确认范围凭证，绑定授权、文件散列、格式、有效期及映射选择，复算和取证不得替换位置或计价单位。字段名称只在短期页面和用户主动下载的两周证据中展示。后续周按自己的列位置读取，核对基期凭证与商品、币种、周期后再比较。临时视图按签名复盘结果区分版本。保存版按汇总与缺口位置去重，基准复用还要核对记录号摘要集合。保持原持久化范围，无需迁移。

`weekly-reminder.js` 仅在浏览器构建本地时间的周一重复日历事件和显示提醒，不读取项目、调用模型或连接日历服务。与站内计划独立。真实数据源仍需 MON-03 的专项审批和新鲜度验收。

**[经营周检](stage-zero.md#工作台模式切换) · DIA-01、MON-01**　`workbench.js` 在项目模式挂载 `weekly.js`。自由分析与周检分别持有输入，切换只改变当前视图，既不把文件传入另一条路径，也不重复提交。周检与周报请求进行中锁定模式切换。授权期限独立计时，清除、离开项目或到期后释放临时内容。保存、载入和删除跨周汇总仍由 `weekly-journal.js` 单独控制。无需迁移或修改 `weekly-v4`。

**ST-IMPORT · 大表处理**　[受限工作进程](../backend/local_tables/worker.py)在同一遍中把清洗器核验过的记录交给 Workbook。只有完整校验、选择凭据和行数对账都通过才发布。出现整单费冲突则丢弃临时汇总，按不分摊费用的约束重读。共享文本缓存只在本次读取有效。清洗预览沿用报告校验和、原表摘要和前后授权，按已确认的总数重放到当前页，末页和导出复核到末行。[验证与边界](studio-import.md#large-imports)记录两次旧版失败和重试约束。

[导入反馈](../frontend/studio/tables.js)在文件选择框下独立显示。浏览器计时与服务端进度分开，行数只取现有状态查询。只有同一版本本次确认的复查阶段才可使用核对页的总行数。交接时若短暂返回排队状态，保留最后观察值并等待结果。换版本、重试和离开页面会清除旧计时与读数。

[PG17 登录验收](stage-zero.md#postgresql-17-与登录联验)复用临时 Studio 的持久化语义，验证项目身份、静态资源、双会话和数据库重启后再提供登录体验。只在临时目录下改用 18847，正式工作台配置与数据结构保持不变。内存数据库不参与运行时选库。

[登录版复验](stage-zero.md#登录版复验)用同一条查询读取项目授权和项目资料修改时间的微秒版本。仅周检查把版本加入临时凭证，取证和第三周复盘均重验。改名或回收恢复后重新确认，旧凭证失效。普通导入与历史仍以原授权版本绑定，恢复项目后可查看仍有效的文件。无数据库结构或对外项目字段变化。两个公开 CSV 仅由隔离启动脚本提供，装入后仍走原确认和计算接口。

### MON-02 与 ACT-03 的隔离登录版

[周报面板](../frontend/studio/weekly-journal.js)只在带示例的临时登录版挂载。[路由](../backend/local_tables/weekly_journal_routes.py)限一次性工作目录且要求服务端开启示例，读写均使用项目下的 POST、登录会话、CSRF 和原有周检查并发槽。save 重读签名原表，核对有效期、范围和回执，另验 28 天汇总授权。next 在受限进程核对紧邻七天、币种、同组商品与记录号。用户另行确认含义和单位。record 单独确认行动留存。load、forget-actions、erase 分别用于载入、只删行动和删除全部。响应禁止缓存。

[存储](../backend/local_tables/weekly_store.py)仅在一次性工作目录建表 product_facade.weekly_journal。14 份通用迁移保持原样。事务内按项目加锁，复核用户、会话、CSRF、有效项目、授权版本和项目修改时间。每次变更先比对旧版本，签名覆盖范围、随机新版本、固定期限和内容。最多 28 天，编辑不续期。到期或范围变化后不可读，再次获准访问旧记录时清除。撤权时直接拒读写。正常关闭演练销毁本次临时库，异常退出仍需按原流程核对残留。没有后台清理任务。

[计算与记录](../backend/local_tables/weekly_journal.py)只保留商品周汇总、优先发现、口径、必要日期、批次摘要、缺失坐标及按项目和来源生成的记录号查重摘要。原始文件、原行、明文记录号、取证票据和临时表单均不入库。另经同意才保存负责人代号、目标、行动、凭据引用及其他因素。历史按顺序追加。目标只评估第三周结束前且首次导入前已登记的执行记录。依据项目业务时区和服务端登记时间，期后补录不判达标。观察到的变化既不能证实执行凭据，也不能证明因果。

**边界**　普通单窗口路径如下。它和隔离演练分别授权，关闭临时面板不会删除另存的跨周记录。

[三周经营演练](stage-zero.md#三周经营演练)沿用 weekly-v4 的确认、限流和原表证据。[followup](../backend/local_tables/weekly_followup.py) 在通用操作路由前注册。POST `/weekly/{fmt}/followup` 在同一请求内按显式长度切分基期与后续文件，各限 2 MiB。先重验原票据、回执和两周覆盖，再用独立计算进程核对第三周的七天、商品集合、记录号、时点和币种。请求期间复核项目授权和原有效期。返回两周对比汇总和绑定后续内容的回执，禁止缓存。金额含义和单位由用户再次确认，文件本身不能证明业务定义未变。

[工作簿读取器](../backend/local_tables/reader.py)按工作簿关系读取有限大小的样式表，解析内置和自定义数字格式。ExcelDate 保留日期时间标记与原文，显式日期和带格式数值走同一校验。quality 在排除行前检查，engine 在计算前检查，weekly 在发放范围票据前检查。通用错误仅带可见表序号、单元格，周检查只接受 D–G 列和 2–2001 行的受限坐标。CSV 没有 Excel 样式，不能据数值大小推断日期。

第三周返回的可选 `nextGaps` 只列出已确认范围内影响贡献额的缺项，含商品、日期、原行、列、字段和原因。它与汇总一同绑定本次复盘回执。Studio 在原面板锁定决策、执行、复盘时点与其他因素。每次订正重新确认，复用原始范围和两周回执，重新校验新文件、项目权限和有效期。不同文件作为新版本展示，保留旧结果快照，结束会话时一并清除。

[决策面板](../frontend/studio/weekly-review.js)以整数分比较，保留各指标的未知值。登记选择及执行时先重验基期证据。记录、理由和凭据编号仅存在当前页面内存，不写入账号或提交给服务端，也不包含在两周 JSON 中。复盘只对本次已登记的决策做前后对照，不执行外部动作。未新增数据库表、定时任务或后台提醒。

[阶段 0 开发边界](stage-zero.md) · 旧定价由 engine、quality 与 ranking 共同约束，按商品日核对，完整候选与展示分离。报告使用 `amount-v6`，v2–v5 需重新导入。质量检查在排除任何行前核验整单费用，将未分摊状态绑定到来源字段。追问缩小范围时保留该限制。净额与退货扣减问题在规划前校验。周检查 `weekly-v4` 在丢弃单元格类型前拒绝布尔值和数值列中的日期时间，通过 weekly_routes → preview.isolated_result → weekly 独立计算，和预览共享并发槽。三次请求都复核会话、项目授权、文件与期限，输入仅在请求期间临时落盘，正常及异常退出清理，进程被强制终止时仍需检查残留。回执绑定规则、确认值和汇总，取证重新读取同一字节。无新 SQL、外部模型、预算或历史写入。仅承接当前单账号项目边界，未实现企业行列权限。

[隔离浏览器与数据库复验](stage-zero.md#隔离浏览器与数据库复验)在应用之外复用周检查组件、接口和计算进程。测试页只接受本次生成的合成文件，账号由测试适配器提供。正式数据库入口仍要求本地 Docker、固定镜像和全新临时实例。内存 SQL 验证不参与运行时选库。

[企业平台规划 · 2026-12-26](project-data-architecture-v2.md) · 保留 Excel/CSV，逐阶段评估本机列式计算、PostgreSQL 和仓库内受控查询。AI 提议，服务端验证后在获准的数据范围执行。企业、部门、角色、行列、审计、删除及成本约束覆盖每个出口。当前容量与[目标验收](uat-enterprise.md)分开记录，未授权接入或部署。

[Studio P1](studio-p1.md) · `chart-policy.js` 在浏览器里根据当前问题和单份已授权结果推荐图形。金额与排名保留原始精度，绘制坐标时才转换为比例。`collections.js` 用原始行号连接图和明细表。`workbench.js` 重新读取对应的历史报告后，`report-reading.js` 只导出当前问题的摘要。此路径不提交分析。

并发提交时，`routes.py` 复用本次同步请求的数据库连接，每次重新核对授权。读取额度后再次核对会话、项目和文件版本。`hybrid_budget.py` 对同进程的短事务限时排队，仍由 SQLite 事务负责跨进程互斥及额度预留。外部模型调用期间不持有记账锁。保留未知结果处理和个人密钥隔离。

[ST-DECIDE](studio-decisions.md) · 混合工作台把本轮问题和标准化指标清单交给 DeepSeek。服务端按账号、项目、文件版本及签名确认上轮报告，模型看不到上轮内容。`decision.py` 核对分析目标和候选维度，`decision_scope.py` 解释可验证的范围变更。变更范围时，`preview.py` 在受限子进程里按原表选择和清洗选项重新计算。`live_evidence.py` 比较完整分组并给出有条件的建议。报告回看和导出只读取已保存的结果。

[ST-READ](studio-reading.md) · 导出范围由后端核对。清洗后数据由同一隔离进程按已确认的表顺序生成，支持 XLSX、JSON 和分隔文本。多表 CSV、TSV 使用带总大小上限的 ZIP。前端 `source-preview.js` 与 `app.js` 校验下载路径、附件响应和类型。`report-reading.js` 只负责展示已有的结论和证据。`workbench.js` 请求历史结果并核验有效期后生成结果表，演示文稿沿用原接口。

[ST-CLEAN](studio-clean.md) · 已就绪的导入版本通过 `local_tables/routes.py` 复核账号、项目、文件有效期和报告校验和。独立进程在 `clean_view.py` 中重用分析的 `quality.filtered`，按报告中的源表索引、表头行号和排除选项读取原文件。核对首尾行和记录总数后，返回预览或由 `clean_export.py` 写出纯数值与文本。响应前再次核验。预览和下载复用同一资源限制，无额外持久化、模型调用或数据库迁移。

[ST-SYNC](studio-sync.md) · 原表实例使用 `backend/local_tables/projects.py` 读取同一服务中账号可见的项目。写入时在同一 PostgreSQL 事务中校验当前会话、所有者和项目版本，归档后原有访问检查会拒绝文件操作。预览由 `routes.py` 验权，`preview.py` 在受限子进程中读取源文件，返回前复核有效期和文件版本。旧月报入口不启用这两个新接口。

[ST-NAV](studio-navigation.md) · 早期版本按浏览器保存项目显示偏好。新原表版本改由 ST-SYNC 管理。工作台的 `tables.js` 沿用文件版本、智能导入、权限与提交协议。`workbench.js` 只读取已授权的文件清单、状态与签名历史，把报告和图表绑定到文件版本及分析记录。切换报告不请求模型。`collections.js` 按服务端指标与原始精度展示图表，并保留完整数值、来源和核对路径。旧月报流程继续使用原导航。

[ST-UX](studio-interactions.md) · `frontend/studio/tables.js` 根据当前任务、文件版本列表和分析记录区分加载中、项目无文件、版本无结果等状态。`profile-editor.js` 提供预览，`app.js` 保存后局部更新问候语和侧栏，保留工作区草稿。`POST /product-api/v2/profile` 只接收新旧显示名。`backend/product_facade/studio_account.py` 校验请求，`backend/auth/store.py` 在 PostgreSQL 事务内锁定当前账号、复核会话与原名。原名不符返回 409。头像颜色保存在浏览器，按账号区分。

[ST-HYBRID](studio-hybrid.md) · 本机原表模式由 `model_access.py` 在已鉴权的会话中选择凭据。`hybrid_budget.py` 以独立 SQLite 事务在调用前预留次数，按账号、墨尔本日期和站点累计执行上限。用户、项目和访问权限仍由 PostgreSQL 管理。`routes.py` 校验项目与数据版本，并从回答和历史中去除内部计划和回执。界面只读取密钥状态、到期时间、版本和可用额度。

[EAC-STUDIO-DS-01](studio-deepseek-v1.md) · 已授权的本机工作台由 local_product_facade_app 挂载 StudioLive。tables.js 提交当前问题，routes.py 在鉴权、版本和签名检查后分流。live_studio.py 向 DeepSeek 提交标准化能力，live_budget.py 在服务端独占写入预留与完成记录，live_evidence.py 用已核对的分组计算。数据不经模型计算。关闭开关的旧实例继续使用原有 SP2 路径。

[ST-IMPORT](studio-import.md) · 工作台通过 `?prepare=true` 启用本机原表检查。`routes.py` 保存版本选项，`worker.py` 在现有受限进程内调用 `discovery.py` 预览可见表，`quality.py` 扫描选中范围。清洗确认绑定文件版本、原始摘要、选表和检查结果。原始文件只读，按决定重放数据流后沿用 `engine.analyze`，汇总计数与处理选择进入证据校验。旧版导入与月报不启用新阶段。前端仅向用户提示问题可能涉及的标识缺失，不改变指标算法。

[ST-UI](studio-task-ui.md) · 认证后的 `frontend/studio/app.js` 协调原有会话、项目与请求生命周期。`shell.js` 渲染工作区和当前项目两组导航、项目列表、独立个人资料和三个设置标签。`names()` 按语言提供导航、页面标题及起始页选项的名称。保留 `landing`（首页）和 `home`（数据文件）等内部标识，沿用既有链接和偏好。资料显示前沿用当前会话校验，Data & privacy 根据服务端能力展示原恢复流程。`panels.js` 组合月报的上传、字段预览、分析和报告，`tables.js` 按本机能力加载原表。浏览器只在当前项目内存中传递版本与问题标识。重开时由服务端校验，页面更换时移除旧容器并丢弃过期请求的回调。新偏好仅含起始页、动画和配色，沿用原语言偏好。API、数据库与执行器均无变更。

[SP2 调用恢复](table-business.md) · 新原表实例在创建时设置专用表。调用键摘要来自任务、指令、父轮以及包含授权和证据版本的绑定。scope_journal 在 PG 事务中串行检查合成额度并持久化 unknown；同一未知键只允许协调。进程外只运行固定的本机文本提取脚本。服务端复核计划和授权后用既有 MockJournal.finish 在独立作用域内条件写入，仅保存无原文的结构引用。重开已签名历史不发起规划。再次提交相同问题可重用已验证候选，仍可能重复本机确定性计算。同一请求的签名结果由原有机制去重。

[SP2 原文位置计划](table-business.md) · 在表格目标编译器与来源视图之间，scope-spans-v2 仅接受任务引用、指标、依赖和规范化指令中的来源区间、作用对象、极性、排除其余项与改口标志。服务端由原句独立重建必要约束并比对，不接受工具名或 SQL。SP1 保留作对照。

[SP1 离线候选计划](table-business.md) · 在原表 ask 中，brief 分离新地区指令和分析目标，沿用 requirements 与 paragraph 编译目标。backend/planning/table_scope.py 只接收目标文字、指令、追问标志和不透明的授权版本绑定。ScopePlanner.propose 返回有界 JSON，生产链路没有网络适配器。scope_validation 独立核对完整短句、任务数量与位置、指标、选择依赖、来源参数和改口。通过后用 region_scope.bind 产生执行节点。签名历史记录已绑定规则和候选摘要。未知计划在执行前停止，不能提交工具或查询语句。服务端在候选返回后和写入前再次检查权限、期限、源摘要、选择和报告校验值。浏览器没有模型或策略选择开关。

[SG 目标与来源](table-business.md) · region_scope 以完整短句匹配限定的对象、操作和来源参数，先按任务分配，再解析预测方法。每个节点绑定自己的规则。paragraph 按操作与实际地区隔离临时视图，并保留未变化节点的已授权结果。明确属于某一项的选择题只在该项上生成。用户回复须与签名父轮中的目标和候选唯一匹配。不能完整归属的剩余条件不允许由地区选择消除。历史与演示沿用签名和重新授权。

[S1 地区范围](table-business.md) · brief 在分派预测方法前调用 region_scope 识别地区、包含或排除、全局或仅预测。paragraph 在每个受限节点上使用选中的月度单元和按订单汇总的分区信息，不复用原来的全量面板。engine 在导入时按客户与订单合并正向行，只将分地区、件数档的金额与订单计数加入已有的本地摘要。无法拆分时保留缺口。签名上下文包含规则和策略版本，历史、后续调查和 slides 都检查旧策略的适用性，旧证据保持只读。

[C3 多目标调查](table-business.md) · 结构标记先验证并移除，编号不授予重置范围的权限。brief 在同一入口编排文档结构、分析目标和交付动作。paragraph 记录需要的选择与有序前驱。完成项、证据缺口和待确认项共同落在同版签名快照中。routes 沿已验证的父链定位目标报告，只允许从当前分支的实际候选继续。前端不保存独立的可执行计划。跨项查证后须指明待补项，避免同一地区名同时充当新筛选和补答。

[C2 完整说明](table-business.md) · 一次授权请求以原文为边界。brief 把中性标题、独立目标、局部引用与交付要求分开。只有 operations 校验过的主题和结构图才允许走运营分析，实际关联取决于引擎的键检查。facets 维持源粒度，单位费用按汇总件数加权，延误率按运输记录计数。lag 用历史前缀训练，与基线同窗比较。报告、证据复查与演示沿用同一版受保护的结果。受支持词汇外仍可能需要重新表述。没有把业务说明交给外部模型。

[C1 段落调查](table-business.md) · brief.py 保留显式编号入口。paragraph.py 把自然段编译为有序任务及对前项的依赖。只复用通过授权、报告校验与签名检查的父轮，按当前原表的可选值验证答复，复制无关结果，仅执行已解决的节点和受影响的后项。没有新的自动写入通道。选择值作为数据传递，不插入查询。

[原表金额绑定](table-business.md) · Worker 在选择度量前独立检查金额列证据，报告和进度都记录金额校验版本。历史、问答和导出复核状态、报告摘要及版本。升级前缺少该标记的限期原表任务不能用旧结果继续作答，普通 Studio 收据按原始列头重验。

[业务角色和证据](table-business.md) · 解析器只消费已知业务角色和有限连接词，在可用聚合里检查维度和指标。按原题编号切换时复用签名索引，连续追问不递归保存历史快照。

[T3 分项调查](table-business.md) · 本机原表服务先验证项目、版本和父轮签名，再按项编译、聚合和选择补证。缺证据保留显式缺口。整份报告作为一个签名条目写入。重开、编号追问和演示导出复核相同授权链。

[AUTH-R1](auth-r1.md) · 仅当后端明确提供恢复能力时，共享入口才显示本机重设表单。码只存摘要，签发和撤销要求重新核验当前密码。重设事务同时轮换凭证与撤销会话。

[AUTH-D23](studio-auth-line.md) · 真实登录页与注册页复用 Workspace 的 AuthClient。浏览器按账号、用户名、密码白名单组装请求，确认值仅在页面比较。Studio 和 Workspace 共用表单与运动控制器，卸载时清理输入和帧回调。保持 A1 会话、授权深链和过期路径，原离线示例不调用真实认证。未改变持久配置或后端信任边界。

[T2 本机原表](local-tables.md) 是显式启动、默认关闭的 Studio 独立实例。登录和项目归属沿用产品服务，原始文件与聚合留在独立私有区，既不进入合成上传表也不进入共享数据库。两种模式绑定所有者、授权版本、项目和文件摘要。临时模式另绑会话，持久模式按实例签名保存限期快照。只允许用户选择的数据表参与受限的确定性分析，独立进程发布原子结果，浏览器用同一修订支持报告与追问。

原表路径由 local_tables.engine 分块聚合，series 保留有界分组轨迹，investigation 编译交叉条件与相邻期比较，plan 在已有证据上选择领域报告与后续核验。facets 在源粒度处理复合分组和承运商评分，outlook 在历史范围内执行时间回测及前向情景。演示通过重新授权后的完整快照集生成，脱离本机实例的下载副本不能撤回。routes 在访问和写回前后复核项目，按实例签署父轮、上下文和报告快照。浏览器用同一个面板驱动图、数值和摘要。持久身份来自隔离 PostgreSQL，限期原件及分析不会进入项目共享表。

[P0-F2](header-contract.md) 把列头规则放在 `backend/datasets`，解析器按真实列名复核绑定，产品层保持原导入接口。Studio 以同一份规则的静态副本提示用户。后端逐次检查，前端不授予例外。原金额值、历史回执与配额不重写。

[V0 金额度量门槛](offline-validation.md) 延续 F2。先判定明确的指标语义和可加性，再检查所选金额角色及币种，预检不把非金额或异类度量自动推荐为销售。本轮不向原生分析引入外部文件执行器、任意指标图表或独立留出。

2026-12-19 · [F2 列头证据](header-contract.md) 在预检和编辑阶段提供双语提示，正式上传由服务端从原列头复核角色与单位。授权后的修订读取与预览复用同一校验。Studio 历史按请求在项目栅栏内验证两侧引用，失效的旧映射不再返回结果，不重签会话，不修改留存数据。

2026-12-19 · [F1 调查与核对](foundation-sprint.md) 使用新 Studio 文档标记。受限预检 → 确认角色、类型与币种 → 原文件和有序列合同 → 修订。两项独立资产先校验一对一粒度，再分别提交原聚合 Worker，四份回执核对原行，签名会话仅保存来源引用。在授权栅栏内复核后发布。趋势调查从已验证的主修订序列派生，按已访问的地区范围计算并随结果返回，不共享跨请求缓存，不执行外部调用。

2026-12-19 · [ST-P](studio-persistent.md) 将一次性建表与重开分离。持久模式专用角色连接独立绑定库，迁移摘要、私有文件和密钥需一致。Web 重启只读校验，继续复用保留区、项目授权与 Studio 证据验证。新建一次性模式仍沿用原临时库限制。

2026-12-19 · [ST-D / A1](studio-auth.md) 通过页面模板区分认证后的目标。/studio/ 与 / 使用同一 Workspace 认证组件、样式、语言、AuthClient 和跨标签通知。只有会话成立才启用 D 样式并挂载应用。内部链接仅允许项目 UUID、分析 UUID 和视图枚举，需再次核对项目、记录和证据。明确退出清除地址与 DOM，过期须重新认证。每次新建 Studio 实例使用独立 Cookie 名。

2026-12-19 · [Studio D 页面](studio-d.md) 在独立实例的 /studio/ 挂载。app.js 持有代次、当前账号和草稿，复用 sessionWrite。views.js 将已对账的分币序列以 BigInt 派生多语言文案，图形坐标才近似为浮点。服务端持有焦点、轮次和固定项。历史对话、报告和依据每次打开按原修订重新授权读取，浏览器只持久化语言。图表选择通过服务端校验，不接受客户端上传的结论。

2026-12-19 · [Analysis Studio D1](studio-d-gate.md) 使用独立、默认关闭的临时库配置。授权修订 → 完整序列聚合 → 逐格对账与双回执 → 签名会话与版本化焦点。禁止接入真实数据或模型。

2026-12-19 · [第二轮体验](uat-round-two.md) 仅增加独立启动配置与样表。原配置仍使用 8796，第二轮为 8806，不共享 Cookie 或项目。

2026-12-19 · [双标签复核](retention-recheck.md)。Workspace 在同源浏览器锁内刷新会话并单次提交，服务端保留 CSRF 轮换、项目授权和修订判据。

2026-12-19 · [US-10](retention.md) 通过授权围栏将单修订失效与月报、地区任务撤权放在同一事务。按数据库时钟拒绝过期读取及旧检查点返回，复用 PV2-02b 的独立物理清理与一次结算。仅限隔离合成实例。

2026-12-19 · [US-08 结果视图](views.md)。登录态 Workspace 将页面报告绑定到已验证的月报和可选地区任务。切换和展开证据依次精确读取原任务，沿用 Facade 授权、同修订及回执核对，匹配完整结果后移动原表格或绘图。请求代次隔离换版响应，读失败清空结果。没有新增持久化、执行路径或外部调用。

2026-12-16 · [产品链路审查](product-readiness-audit.md) 与[隔离复核](product-readiness-evidence.md)。Workspace 模板、上传 Facade、项目任务队列和 Discovery 执行目前有不同入口与身份契约。建议先沿用项目授权队列验证一份金额简报。设计待实施，当前仍未接通。

2026-12-16 · 受控指标目录 → 观察驱动探查 → 证据选择 → 发布前复验。 [自主洞察研究](discovery-v1.md)

2026-12-16 · 业务硬约束由独立规则复核，生成解释单独隔离。双账本继承，私有响应与公开摘要分离。 [复盘与学习检查](decision-live-v2.md)

2026-12-16 · PV2-05e 真实合成首例校验失败，停止后未重发。默认使用确定性解释。跨领域决策与自由文本隔离仅完成离线实验，付费及生产 Hold。
2026-12-16 · 固定请求摘要、Git 公共目录持久预留和独立算术复核。 [试验记录](pv2-05e-live.md)

2026-12-16 · PV2-05e 两组执行回执 → 区域对比契约 → 可选 PostgreSQL 模拟调用记录 → 发布前复验。 [实现与评估](pv2-05e.md)

2026-12-15 · PV2-05d LocalGroundedSession 在发布和读取时复核终态及权限，服务端从多份回执填充展示契约。 [设计与验收](pv2-05d.md)

2026-12-15 · PV2-05c 复用已有 Controller、Ledger 和 Worker，扩展最后一次停止决策与可追溯的跨步引用。旧契约不变。 [实现、复验及限制](pv2-05c.md)

架构变更需说明收益、证据、安全不变量和回退方式。 [研究与质量指南](engineering-guidance.md)

2026-12-15 · PV2-05b 复用原 Ledger、执行壳和 Checkpoint。审核授权行锁 → CAS / fencing → 证据绑定 → 同连接嵌套事务 → 审计与 blocked 终态。普通澄清维持独立流程。 [验收与限制](pv2-05b-review.md)

2026-12-14 · **PV2-05a Dynamic Planner 有限真实验收 PASS / 生产 Hold**：独立 Prompt v3 + Harness v3r2 在冻结规则下完成 15/15 真实案例执行（Smoke、两轮重复、改变数据、中文最低值/缺失字段），25 次请求，10 次真实 replan，实际 Dataset Tool/Receipt 结果一致。本次含失败修复共 33 请求，零自动重试，保守 usage USD 0.0277122；预算累计预留 USD 0.215 / 0.30。旧 FAIL/BLOCKED、SHA 和证据不重判。所有生产开关关闭；这不是长期稳定性或生产发布。详见 [修复、费用、覆盖与学习验收](pv2-05a-frontier-live-final-acceptance.md)。

保留历次阶段状态。当前状态以页首最近阶段的验收报告为准。

PV2-05a.6 adds a revision-zero, non-executable Execution Shell and a versioned Mock DeepSeek Draft/compiler adapter to the existing durable dynamic loop. Migration 014 extends the existing revision/Planner-call tables; the initial call and replans share the same cumulative Ledger, Lease/CAS/fencing and Worker heartbeat. Completed Drafts replay without a provider retry; unknown outcomes remain explicit-reconciliation bound. No second Runtime or public entry is introduced. See [the integrated contract and acceptance](pv2-05a6-dynamic-deepseek-mock.md).

Browser -> 127.0.0.1:8765 -> API container port 8000 (Uvicorn/FastAPI) -> postgres:5432 (PostgreSQL container).

- GET /health checks API responsiveness.
- GET /health/db executes SELECT 1 using Psycopg, with bounded connection/query timeouts.
- Compose starts the API after PostgreSQL passes its healthcheck; API healthcheck queries /health/db.
- PostgreSQL data persists in the existing named volume.
- Credentials are injected at runtime from the ignored local .env; no secrets are copied into the image.
- API runs as a non-root user. Only localhost ports are published.

Phase 1 chat flow: POST /chat -> validated ChatRequest -> LLMProvider protocol -> DeepSeekProvider -> official DeepSeek Chat Completions API -> normalized ChatResult.

Provider selection is wired by get_provider; routes do not construct provider-specific HTTP requests. Only DeepSeek is supported today. The API key is injected at runtime; health endpoints do not require a configured LLM key.

The opt-in local Studio supports one DeepSeek provider, platform quotas and session-only personal keys. Cross-provider selection, centralized secrets management and commercial billing remain out of scope. The configured price and token ceilings bound the local reservation estimate. Only the provider can confirm actual charges.

RAG is implemented behind its separate local release boundary. Internal Tool Calling now includes a server-owned registry, validated executor, fixed read-only PostgreSQL tool, bounded orchestration, source-exposure policy and a disabled-by-default DeepSeek Tool Calls adapter. It is not connected to a public Tool API. Agent autonomy and LangGraph are not implemented.

## Phase 4 Tool Calling boundary

Internal trusted caller -> server-owned exposure profile -> Tool Registry -> Tool Executor -> registered deterministic handler.

For DeepSeek-assisted selection, the bounded flow is:

1. expose at most the tools allowed by the server-owned profile;
2. request one strict tool decision from DeepSeek;
3. validate tool name and arguments, then authorize independently in the registry/executor;
4. execute at most one registered tool;
5. wrap the result as untrusted evidence;
6. permit one final model response and stop.

The runtime allows no arbitrary SQL, code execution, dynamic tool registration or model-selected exposure profile. The production profile exposes only `get_postgres_sales_summary`; the evaluation fixture profile exposes only `get_sales_summary`. The PostgreSQL tool uses a fixed parameterized query, an explicit read-only transaction and exact monetary arithmetic. Tool logs contain correlation and status metadata without prompt bodies, database credentials or API keys.

Phase 4.5 evaluation assets are versioned separately. Historical v1/v2/v3 failures and raw evidence remain immutable. The final guarded recovery reused the frozen v3 Suite, Evaluator, Gate, Prompt, source binding and DeepSeek config. It passed three independent nine-case rounds. A separate database runtime guard checks `SELECT 1`, the sales relation, expected synthetic dataset and the real PostgreSQL tool before each PostgreSQL-dependent paid interaction; failure stops the remaining live run before another provider request.

Tool Calling remains an internal, default-off local capability. There is no HTTP Tool endpoint, user authentication/RBAC, production least-privilege database role, durable audit ledger, quota/billing enforcement, secret-manager integration, distributed availability control, consequential-action approval flow or production deployment. The current gate covers synthetic read-only analytics behavior; it does not certify production security, reliability or business correctness.

The provider emits correlated attempt and request-summary logs. A bounded HTTP retry loop surrounds each call. Request latency includes backoff; successful-attempt token usage and cost remain separate from unknown failed-attempt charges.

Central configuration: backend/config.py loads validated settings and the provider/price catalog. The provider factory selects the sole registered DeepSeek adapter. ChatRequest separates system/user content; the adapter serializes them as distinct role messages.

Phase 2.1–2.2 supersedes the Phase 1 system-message interface: public requests carry only user content; backend/prompts.py assembles the fixed system instruction and user message.

## Phase 5.1 bounded planning boundary

The internal `backend.planning` package adds a default-off planning layer above the existing Tool Executor. A provider may only propose a strict plan; it cannot register tools, grant authorization or execute actions. The server validates ordered dependencies, task scope and fixed execution bounds before sequential execution. The first plan calls the existing PostgreSQL sales summary tool twice and computes the quarter-over-quarter change locally with exact decimal arithmetic. Every transition produces a validated in-memory `AgentState` snapshot and any error stops remaining work.

No planning endpoint is registered, and `/chat`, `/rag/chat`, analytics-v2, RAG releases and frozen evaluation artifacts remain outside this boundary. See [Phase 5.1 design](phase5-bounded-planning.md).

### Phase 5.3 durable test boundary

The `backend.planning.checkpoint_*` modules add a PostgreSQL repository and deterministic crash simulator behind the existing internal planning boundary. A disposable test-only schema persists execution identity, immutable checkpoints and step receipts. Short leases coordinate workers; state-version compare-and-swap rejects stale transitions; scoped HMAC identities deduplicate requests and steps. A durable success resumes at the next dependency-ready step. Any started operation whose outcome cannot be proven moves to `reconciling` and stops. No production migration, public route or planner runtime imports this store. See [Phase 5.3 design](phase5-checkpoint-persistence.md).

### Phase 5.4a controlled planner boundary

`StructuredPlanProvider` converts a strict `PlanningRequest` into a server-owned prompt plus the strict Plan JSON schema and accepts at most one provider response. The model-facing layer cannot execute tools or supply authorization, limits, checkpoints or state. Returned JSON enters the existing local parser, request binding, `PlanValidator`, Tool Registry/Executor, budget enforcement and state transition guards. Two independent feature flags default to off, and no HTTP route or live network transport is present. See [controlled planner design](phase5-controlled-planner.md).

### Phase 5.4b DeepSeek planner and evaluation boundary

`DeepSeekStructuredPlannerTransport` is an internal adapter for the official Chat Completions JSON-output protocol. It is constructed only when the server-owned planner flag is enabled and a local key exists. Each transport accepts one request, performs no automatic retry, requires the frozen model/thinking/output configuration, validates usage and finish state, estimates peak-rate cost, and shares a guard capped at nine calls and USD 0.02. It cannot execute tools. Its JSON Plan still crosses the Phase 5.4a schema/request binding and all existing local validation, authorization, budget and state boundaries.

The separate frozen `planner-suite-v1` evaluates legal plans, dependency/cycle rejection, tool authorization, arguments, execution budget, injected control fields/instruction-like text and task completion. Applicable hard invariants require 100%; core blockers must be zero; the quality threshold is a preregistered provisional 85%. Ten Fake controls pass. Three independent live rounds subsequently passed the unchanged gate at 9/9 cases. A non-paid preflight verifies database/tool health, frozen identities, disabled feature flags, absent public routes, cost reserve and write-once evidence paths without exposing secrets. The capability remains internal and default-off after acceptance.

### Phase 5.5a durable controlled Planner boundary

`DurableControlledPlanner` is a thin composition over the Phase 5.4 provider/validator and Phase 5.3 persistence/recovery modules. Submission first checks the scoped HMAC idempotency identity; an existing request returns its durable execution without asking the provider to generate another Plan. A new Plan must pass strict parsing, request-scope binding and the existing `PlanValidator` before the existing store writes its execution and initial checkpoint.

Execution remains one durable step per lease. The existing recovery simulator creates a receipt before invoking the authorized tool/local calculation, commits the completed state through state-version CAS, and resumes only a dependency-ready step. A completed receipt prevents replay, an active lease rejects concurrent ownership, an expired lease permits takeover, and a started operation without a durable outcome moves to `reconciling`. No new persistence tables, production migration or route were added. The integration is enabled only by the separate default-false `DURABLE_LLM_PLANNER_ENABLED` setting and currently runs only with Fake/Mock providers in disposable test databases.


### Phase 5.5b production persistence boundary

The versioned `005_planning_checkpoints.sql` migration defines the private `agent_runtime` schema for durable executions, checkpoints and receipts. Store writes keep receipt and checkpoint transitions transactional, compare state versions under row lock, and support bounded lease heartbeats plus expiry takeover. A consistency audit verifies the aggregate across the three tables. Unknown external outcomes produce a non-retryable reconciliation record; database uniqueness alone is not treated as proof of exactly-once external effects. The migration is tested only in disposable databases and the runtime remains default-off with no public route.


### Phase 5.5c worker fencing and reconciliation

`WorkerLeaseCoordinator` binds a worker to a lease owner, expiry and state version. Heartbeats renew only a current lease; expired owners and stale versions cannot write. A takeover that finds an in-flight Receipt moves the execution to `reconciling` without repeating the operation. `ReconciliationService` requires a server-authorized actor, an evidence SHA-256 and the current CAS version. Confirmed tool output is revalidated through the registered Tool output model, and the resolution, Receipt, Checkpoint, Execution and reconciliation event commit atomically. This is a safe recovery protocol, not an exactly-once claim for external systems.


### Phase 5.5d timed-heartbeat Worker Runtime

`DurableWorkerRuntime` composes the existing recovery, Receipt, Checkpoint, Lease and reconciliation modules. A server-owned operation runs while the runtime periodically renews a Lease Session tied to the post-start state version. Completion performs a fresh lease check and then relies on transactional CAS. Heartbeat failure, timeout or takeover prevents the old Worker from persisting; an in-flight Receipt becomes an unknown result for evidence-bound reconciliation. Post-Checkpoint crashes resume at the next step without replay. The runtime is internal and default-off.


### Phase 5.5e durable-agent integration boundary

`DurableAgentRuntime` is a thin internal composition over `DurableControlledPlanner` and `DurableWorkerRuntime`. Submission still passes provider output through strict Plan parsing, request binding and `PlanValidator` before persistence. Execution still delegates every tool call to the authorized Tool Executor and every durable transition to the existing PostgreSQL store. The composition adds only a bounded run-to-terminal loop and a typed final result; it does not add alternate authorization, persistence or recovery behavior.

The tested chain is Fake Planner → Plan Validator → timed Worker → PostgreSQL sales Tool Executor → transactional Receipt/Checkpoint → optional evidence-bound reconciliation → final Decimal sales comparison. A live heartbeat prevents concurrent takeover. A committed Receipt prevents replay after restart. A lost lease or unknown external result stops progress until reconciliation, and stale workers cannot write through the Lease/CAS fence. Reconciliation validates the persisted JSON Tool Result through the same registered output schema and authorization policy.

The runtime requires the separate default-false `DURABLE_AGENT_RUNTIME_ENABLED` flag. It has no HTTP route, uses no paid provider, and was tested only against disposable databases. See [Phase 5.5e design](phase5-durable-agent-integration.md).


### Phase 5.6 controlled DeepSeek-to-durable composition

`build_durable_deepseek_agent_runtime` connects an existing `PlannerTransport` to `StructuredPlanProvider`, `DurableControlledPlanner`, the server-owned Tool Registry/Executor, `DurableWorkerRuntime` and `DurableAgentRuntime`. It adds no alternate schema, validator, authorization rule, execution budget, database writer or recovery protocol. The DeepSeek integration test supplies the actual `DeepSeekStructuredPlannerTransport` with a Mock HTTP opener, so request serialization, JSON-output mode, fixed model configuration, usage/cost validation and zero-retry behavior run without a paid network call.

An accepted Plan remains data until strict Plan parsing, request binding and `PlanValidator` succeed. A rejected or over-limit Plan is never persisted and cannot reach a Tool. A repeated scoped request returns the stored execution before another provider call. Restart recovery reads the persisted Plan and Checkpoint, so it does not regenerate the Plan and a successful Receipt is not replayed. All existing Planner, durable Planner, Worker and Agent flags must be enabled by trusted server composition; they remain false by default and no HTTP route invokes this builder.

### Phase 5.6b durable live-acceptance boundary

The live runner is an evaluation-only composition that requires both a dedicated process environment guard and an exact server-owned confirmation value. It creates a unique disposable PostgreSQL database for each round, applies the existing versioned migrations and synthetic sales seed, and checks `SELECT 1`, the expected eight rows, the private Agent schema and an authorized PostgreSQL sales Tool call before every provider request. The runner cannot change the frozen Planner prompt/schema, case set, gate, model settings or execution limits.

Each case allows one DeepSeek request and zero retries. The resulting Plan still passes request binding, `PlanValidator`, Tool Registry authorization and the durable Worker/Lease/CAS/Receipt path. Repeating the same scoped idempotency key must return the existing execution without a second provider call. Evidence is synthetic, secret-checked and write-once. A database failure, frozen identity drift, missing cost evidence, security failure or budget stop ends the run before another paid request. This boundary is not reachable from `/chat`, `/rag/chat` or any Agent endpoint, and all related feature flags remain false outside the explicitly authorized runner.

The frozen Phase 5.6b run subsequently passed both required rounds at 6/6 cases, with all hard invariants and quality rules satisfied. This is a local synthetic acceptance result, not authorization to expose the durable Agent publicly.

### Phase 5.7a internal Agent API boundary

`backend.agent_app:app` is an independent FastAPI entrypoint. It is not imported by `backend.main:app`, `backend.rag_app:app` or Compose. `INTERNAL_AGENT_API_ENABLED` defaults to false; an enabled app additionally requires a server-held key of at least 32 characters. Successful authorization creates the fixed `analytics-copilot-internal` principal and `internal-agent:analytics-copilot` scope. Neither value can come from the request.

`POST /internal/agent/tasks` accepts only the existing `compare_quarterly_sales` task with explicit baseline period, comparison period and region plus a constrained `Idempotency-Key` header. Model/provider selection, prompt text, Tool catalogs, SQL, scope and execution controls are rejected as extra fields. `GET /internal/agent/tasks/{task_id}` returns only a task in the caller's server-owned scope. A cross-scope identifier is indistinguishable from a missing task.

`DurableAgentTaskController` calls the existing `DurableAgentRuntime.submit` and reads the existing `PostgresCheckpointStore`; it does not execute work in the HTTP process or add a second persistence model. Responses map durable state to `queued`, `running`, `needs_reconciliation`, `completed` or `failed`, include bounded progress and return the existing `SalesGrowthComparison` only after strict validation. Execution and Checkpoint IDs, versions and statuses must form one consistent snapshot; a concurrent change returns a safe retryable conflict instead of mixing versions.

There is intentionally no HTTP run/resume/reconcile/cancel endpoint. Workers and reconciliation remain server/operator responsibilities. The default app also has no real controller composition, so enabling only the HTTP flag still returns `agent_runtime_unavailable`. A future RAG-aware task must call the existing scoped `RagService` and preserve its untrusted-evidence/citation rules rather than implementing another retrieval path.

### Phase 5.7b localhost integration profile

`backend.local_agent_app:app` is a second independent entrypoint used only for local integration verification. It requires both the internal API flag and `INTERNAL_AGENT_LOCAL_SERVICE_ENABLED`; both default to false. It rejects non-loopback ASGI peers and does not trust forwarding headers. The profile creates a server-named disposable database, migrates and seeds only that database, and removes it on graceful shutdown.

`DisposableLocalAgentRuntime` constructs the existing Planner, Tool Registry/Executor, timed Worker, durable Agent and Checkpoint Store. `LocalExecutingAgentTaskController` adds only a single-flight local supervisor around submission: it serializes concurrent submissions, delegates persistence/idempotency to the existing controller, runs the existing runtime, then reads the authoritative persisted response. This local supervisor is deliberately synchronous and is not a production queue or Worker service. The normal API, RAG API and Compose configuration do not import it.

### Phase 5.7c persistent task queue

The existing `agent_runtime.executions` table is also the durable queue; no parallel job table or status model exists. `claim_next_execution` filters the server-owned scope, uses the existing runnable states and Lease expiry, locks one oldest candidate with PostgreSQL `FOR UPDATE SKIP LOCKED`, and writes the Lease in the same transaction. The existing status/Lease index supports this query.

`PersistentAgentQueueWorker` has no HTTP dependency. It claims a task, passes the same Lease owner to `DurableAgentRuntime`, and relies on the established timed Worker for Heartbeat, state-version CAS, Checkpoint/Receipt transactions and unknown-result reconciliation. Its polling loop is bounded by a server-side interval and an explicit stop event. Database polling errors do not authorize work or expose exception bodies.

`backend.queued_agent_app:app` is only a default-off localhost integration profile. Its controller submits and reads persisted tasks but never executes them. Tests run the Worker separately against the same disposable PostgreSQL database, proving that status changes come from the durable Worker rather than the request handler. Neither this app nor the Worker is included in the normal API/RAG applications or Compose.

### Phase 5.7d bounded Worker lifecycle

`PersistentAgentWorkerSupervisor` wraps the Phase 5.7c queue Worker with a fixed-size thread pool, explicit lifecycle states and cooperative graceful shutdown. Stopping prevents new claims before waiting for in-flight durable executions. If the grace period expires, the runtime reports the timeout and keeps the disposable database intact rather than terminating a possible Checkpoint/Receipt writer.

Queue admission is configured on the isolated profile's `PostgresCheckpointStore`. A transaction-scoped advisory lock serializes capacity decisions within the server-owned scope; an existing HMAC-bound idempotent request is returned before capacity is evaluated, while a new request above the pending/running/reconciling limit receives HTTP 429. The frozen Durable Planner code and identities remain unchanged.

`backend.managed_agent_app:app` is a third default-off, loopback-only integration profile. It is absent from Compose and the normal chat surfaces. Its basic in-process metrics expose lifecycle/counter and database queue totals without task bodies. See [the Phase 5.7d design](phase5-worker-supervisor.md).

### Phase 5.7e local sales Agent product slice

`backend.product_agent_app:app` composes the existing internal Agent API, official DeepSeek structured Planner adapter, durable Planner, PostgreSQL queue, bounded Worker supervisor and authorized read-only sales Tool into a loopback-only product profile. Every existing feature flag plus `LOCAL_AGENT_PRODUCT_ENABLED` must be true; otherwise no runtime database or Worker is started.

The evaluated DeepSeek transport remains single-call. `DeepSeekProductPlanProvider` creates one such transport per new task, serializes provider calls and shares a bounded process-level cost/call guard. Durable scoped idempotency is checked before this provider, so an identical request does not consume another call. Generated Plans still pass the frozen structured schema, request binding, validator, Tool authorization and execution budgets.

The static local console submits only the existing quarterly-sales contract and polls the existing status route. Completed responses expose the deterministic Decimal calculation plus `analytics.sales_orders` and `synthetic-sales-db-v1` provenance. RAG remains a separate unchanged path because this task requires database evidence, not document retrieval. See [the local product design](phase5-local-agent-product.md).


## Product Vision v2 规划索引 — 2026-10-28

新增产品方向以 [Product Vision v2](product-vision-v2.md)、[完整阶段依赖与优先级](product-roadmap-v2.md)、[数据生命周期与项目协作架构初稿](project-data-architecture-v2.md) 为规划入口。上文保留为历史阶段/实现记录，旧销售四页面及早期未开始状态不代表当前产品全貌；验收证据不追溯更改。

核心改为文件上传→验证→Analysis & Chat→可视化→简答或完整报告；Sales Comparison 保留为模板。Data Detective、Decision Lab、Decision Follow-through 与 Project Collaboration 分阶段实施。当前 Workspace 仍为独立 Demo，文件产品链路、真实身份和项目协作尚未实现。Checkpoint/Receipt 不等于 Project State。

保留七项导航及批准的 Auth/Workspace 视觉；Overview 右上重复“询问 AI 助手”仅登记为待移除。正式注册后的可跳过首次引导属于未来功能，现阶段不添加 Demo 教程按钮。Figma 原生 Auth 同步仍待办，本轮没有读取或编辑 Figma，也没有修改 API、运行代码或功能开关。

### Phase 5.8b Workspace same-origin bridge boundary

`backend.workspace_bridge_app:app` 是独立、默认关闭且只接受 loopback ASGI peer 与 loopback `Host` 的本地入口。它提供静态 Workspace 和同源 `/workspace-api/tasks` 提交/状态路由；API 写请求必须携带与当前 Bridge 完全一致的 `Origin`，Fetch Metadata 必须为 `same-origin`，且没有 CORS allowlist。Workspace CSP 只允许连接 `'self'`。浏览器只发送严格的 `AgentTaskRequest` 与 `Idempotency-Key`，不能提供 scope、Prompt、SQL、Tool、模型参数或内部 Agent key。Bridge 在服务端构造既有固定 principal/scope，并复用 `InternalAgentAuthorizer`、`DisposableManagedAgentRuntime`、Fake Planner、持久队列、Worker supervisor、Checkpoint/Receipt、Lease/CAS 和 PostgreSQL sales Tool。普通 `/chat`、`/rag/chat`、Compose 与既有 Agent apps 均未改变。

浏览器把固定请求、幂等键和已知 task ID 存在 session storage，用于同一标签页刷新和 POST 响应丢失后的相同请求恢复；它不保存服务端凭据。轮询有次数上限，按 `state_version` 和更新时间单调更新，终态停止，断网保留最后可信状态。Tasks 只显示当前 session 已知任务，因为目前没有授权 task-list API；Visualizations 只在严格响应为 `completed` 后采用验证过的结果和来源。此边界不是认证、多租户授权、生产 Bridge 或 document-first 分析能力。


### PV2-01 deterministic Dataset boundary — 2026-11-13

`backend.datasets` is an independent, default-off local library: trusted bytes + FileSpec/explicit columns → guarded parser process → immutable Dataset with typed canonical strings, content-free quality issues, file/sheet/row/column provenance and scoped revision identity. It is not wired into Workspace, Bridge, AgentTaskRequest, API or PostgreSQL. Decimal tokens avoid float math; ambiguous dates/units remain review-required. Only the documented CSV/OOXML subset is accepted, never formulas, macros or external-link execution.

Memory protection on macOS is sampled RSS, not an OS hard sandbox; parent-side result validation and process startup/IPC are not a hard real-time or memory isolation guarantee. No filesystem extraction occurs; workers and pipes are closed on success/failure. Full Dataset serialization is privileged data, not safe telemetry; only bounded opt-in preview supports redaction. Source/normalized hashes do not grant access.

PV2-01 local foundation is complete. PV2-02 durable project storage, atomic deduplication, quota/retention/deletion/recovery are **not implemented**. PV2-03 real identity and resource authorization are also prerequisites to customer upload. See [compatibility, tests and limitations](pv2-01-file-parsing.md).

### PV2-02a private persistence boundary — 2026-11-13

PV2-02a introduces a separate `dataset_store` metadata schema and a default-off trusted service. Project State owns Project/Asset/Revision/lifecycle metadata; it has no foreign key or authorization inheritance from `agent_runtime` Checkpoint/Receipt. PostgreSQL stores hashes, state, quota, policy and opaque storage references. Raw source bytes and canonical Dataset JSON live in a private local adapter; callers never receive its path or references.

The coordination sequence is parse/validate → project/content locks → atomic quota reservation and pending metadata → two atomic private blob writes → hash/size verification → quota settlement and ready publication. Failure before publication is invisible. Uncertain finalization retains reservation and enters reconciliation; verified blobs can be published once, while missing/mismatched blobs fail and release quota. This is recoverable coordination, not a distributed transaction/exactly-once guarantee.

Duplicate identity is project + raw hash + parse contract. Cross-project storage/revision reuse is forbidden. Revision and storage result contracts expose metadata only. Ready duplicate reuse performs blob integrity checks. PV2-02b now enforces the local trusted-synthetic lifecycle states and retention fields; production scheduling, object storage/security, backup and derived-data deletion, and user restore remain PV2-02c or later work. PV2-03 still owns identity/authorization. See [PV2-02a contract](pv2-02a-private-dataset-persistence.md).

### PV2-02b lifecycle coordination — 2026-11-15

Migration 008 adds fenced lifecycle deletion operations, content-free audit events and stale-write reconciliation metadata without changing migration 007. Normal writers/reconcilers hold a shared global maintenance lock; GC/expiry requires the exclusive form, and deletion coordinates through a project-exclusive lock. This prevents a legitimate staging/object write from being classified as garbage and prevents deletion from racing a project write.

Expiry removes read eligibility while retaining blobs/quota. Deletion first marks revisions non-readable, then removes two opaque blobs and transactionally clears references/releases logical quota exactly once. Lease/fence ownership prevents stale completion; interruption remains resumable. GC compares recognized private files against every non-null database reference under the exclusive lock, rejects symlink shards and reports physical reclamation separately from project logical quota. No scheduler, public endpoint, user restore, backup erasure or derived-data cascade is claimed. See [PV2-02b lifecycle contract](pv2-02b-dataset-lifecycle.md).

### PV2-04a localhost Product Facade boundary — 2026-11-18

`backend.local_product_facade_app:app` reuses the PV2-03a Auth routes and Workspace static files on one loopback origin, then adds `/product-api/*`. It is independent from `backend.main`, `backend.rag_app`, the fixed synthetic Workspace Bridge and internal Agent APIs. Auth, Project Authorization and Product Facade flags are separately default-off. Exact same-origin writes, CSRF, HttpOnly Session resolution and live owner checks precede every product mutation; the browser cannot declare identity, scope, policy version, SQL, Tool or trusted-local authority.

The facade creates/lists/reads only single-owner private Project metadata and validates exact ready Asset/AssetRevision/DatasetRevision triples. It returns server-built `dataset-analysis-context-v1` metadata and one centralized clarification bundle. The validation response is required to state `execution_created=false`; it never reads blob content or creates a Checkpoint/Receipt/Execution. A final authorization-version recheck prevents a concurrently revoked context from being accepted. Cross-user, revoked, inactive and missing resources share a content-free unavailable response.

`dataset-analysis-task-v1` is a new contract rather than an expansion of the synthetic sales task. Future calculation, Chart Spec, report, source and task-state contracts are strict but unavailable until PV2-04c–e. PV2-04b alone may bridge authenticated Project access to the trusted parser/persistence service, and must keep `trusted_local` and opaque storage references server-side. See [PV2-04a design](pv2-04a-local-product-facade.md).

### PV2-04b authorized local Dataset boundary — 2026-11-19

Migration 011 adds `product_facade` display metadata and owner/operation-scoped HMAC idempotency records; it does not store raw keys, file values or blob paths. The upload-capable v2 surface is separately default-off and localhost/same-origin only. A live Session and CSRF token resolve the Principal, Project owner authorization is checked on the server, and only then does the internal adapter call PV2-01/PV2-02 with `trusted_local=True`.

Project writes use deterministic server identity plus an advisory idempotency lock. Dataset writes hold an authorization/revocation fence, then the idempotency lock, then the existing persistence project/content locks. This serializes revocation against publication without weakening the independent Registry/authorization checks. Same-key repeats reuse the immutable result; conflicting payloads fail. A crash before idempotency recording remains recoverable because revision identity and blob coordination are deterministic.

Ready reads require active Project/Asset plus ready Asset/Dataset revisions, authorize before access and reauthorize before response. The persistence adapter verifies bounded blob size/hash and revalidates the stored Dataset contract. Source filenames are revision metadata rather than mutable Asset metadata. The PV2-04b preview returns schema, shape, issue/source locations and `[redacted]` values only; an explicitly authorized real-value preview is a later contract rather than a permanent prohibition. The browser never sees storage references or supplies authority fields. See [PV2-04b design](pv2-04b-authorized-dataset-upload.md).

### PV2-04c deterministic Dataset Tool boundary — 2026-11-19

`AuthorizedDatasetAnalysisRuntime` captures a live server Principal and Project before building a private Tool Registry. Six versioned tools receive only strict Dataset Revision and calculation parameters. A fixed lifecycle query verifies the exact Project/Asset/AssetRevision/DatasetRevision tuple; private persistence then verifies the opaque blob length, SHA-256 and Dataset contract. The runtime reauthorizes and compares the authorization version before returning any calculation.

`DeterministicDatasetAnalyzer` runs only allowlisted typed operations over the validated in-memory Dataset: profile/quality, filter, group, Decimal aggregation, comparison, compatible-unit derivation and bounded ranking. It accepts no SQL, Python, eval, network target or file path. Results bind a parameter hash and source spans to the immutable Revision. Row/group/result/time limits are cooperative application limits, not a hard process sandbox. No public API, Planner, Durable execution, chart or report is added in this phase. See [PV2-04c design](pv2-04c-deterministic-dataset-analysis.md).

### PV2-04d durable Dataset Agent boundary — 2026-11-19

PV2-04d extends the existing durable store with a version-discriminated Plan boundary: historical `bounded-plan-v1` and new `dataset-plan-v1` share the same AgentState, Checkpoint, Receipt, Lease, CAS, heartbeat, queue and recovery implementation. Dataset Plan validation binds every Tool call to one Project, immutable Revision, normalized content SHA, authorization version and canonical request. Only the six PV2-04c tools are accepted; field references and graph/budget limits are validated before persistence.

Execution creation, initial Checkpoint and Project task authorization binding commit atomically. The store locks and verifies the active User/Session/owner version and project scope; project-authorized queue claims require an active binding. Workers recheck task authorization around every step, while the Dataset Tool runtime independently rechecks Asset/Revision authorization and integrity. Final local assembly validates persisted Tool outputs, preserves source spans and consolidates clarification findings. No public route, real model Planner, new migration, chart/report generator or production deployment is added. See [PV2-04d design](pv2-04d-dataset-agent-integration.md).

### PV2-04d.1 DeepSeek Dataset Planner boundary — 2026-11-19

The DeepSeek Dataset Planner is an Adapter before, not a replacement for, the self-built Durable Runtime. The provider sees untrusted question text plus a bounded catalog of field names, types, units and approved metric definitions. It never receives Project/Revision UUIDs, authorization versions, normalized hashes, rows, paths, credentials or Tool results. Its strict draft either proposes up to six allowlisted operations or returns one consolidated clarification set.

The server compiles that draft into `DatasetAgentRequest` and `dataset-plan-v1`, stamping the live Project, immutable Revision, content SHA, authorization version and request hash. The existing Validator rejects unknown fields, invalid inputs, illegal Tools, bad dependencies/cycles and budget violations before persistence. A prepared single-use provider then feeds the accepted Plan into the unchanged Queue/Checkpoint/Receipt/Lease/Recovery path. Final review kept v1 immutable and introduced v2 after detecting omitted temporal filters and an inferred year; v2 requires explicit scope/dimension/time deliverables and clarification for an unbound year. Mock HTTP proved this composition without adding a second Runtime.

PV2-04d.2 exposed an architectural boundary that schema validation alone cannot solve: Compare v1 accepts one literal baseline and comparison dimension value, while a natural month request over daily dates requires separate range filters or controlled result-to-result computation. The model produced correct range-filtered aggregates, but its comparison strings were not executable values; deterministic Tools safely returned clarification instead of a fabricated change. Control-flow dependency edges currently order operations only—they do not carry prior Tool values as data-flow references. PV2-04d.3 therefore versions the Tool contract rather than hard-coding fixture dates or adding a general result-passing Runtime. The independent flag remains false and no public route or migration is added. See [PV2-04d.1 design](pv2-04d1-deepseek-dataset-planner.md) and [PV2-04d.2 failure analysis](../eval/datasets/planner-v2/live-runs/pv2-04d2-live-001/failure-analysis.md).

### PV2-04d.3 range-aware comparison boundary — 2026-11-20

`compare_dataset_revision_v2` is additive and provider-independent. It owns two separately validated filter sets, optional group alignment, explicit baseline/comparison measures and one deterministic derived metric. Both sides are read from the same server-bound immutable Revision under the same authorization fence. Missing groups produce null plus a limitation; true zero remains zero; a zero percentage denominator or incompatible units cannot publish a fabricated number. The result retains parameters SHA-256 and source spans for both scopes.

`dataset-planner-v3` may request this seventh registered Tool, but it still cannot bind authority or bypass `DatasetPlanValidator`. Existing dependency edges remain control flow only. Compare v2 intentionally performs both aggregates internally rather than implying general data flow or result references. Typed Result Reference/Data Flow remains a future orchestration learning node. Historical Compare v1, Prompt/schema releases and evidence are unchanged. See [PV2-04d.3 design](pv2-04d3-compare-tool-v2.md).

### PV2-04d.4 limited live Planner acceptance — 2026-11-20

The frozen v3 Prompt/schema/suite/policy completed one live DeepSeek round over four synthetic cases. Provider Drafts are retained before compilation. Review verified that compiled Tool names and every model-supplied argument match those raw Drafts; the server only applies strict defaults and binds live Project/Revision/SHA/authorization. Three executable cases then ran through the unchanged Validator, Queue, Checkpoint/Receipt path and deterministic PostgreSQL Tools with `consistent` audits. The missing-year case created no task.

The gate passed 4/4 with four calls, zero retries and USD 0.0048504 conservative peak-price cost. This permits a default-off local result-synthesis experiment; it does not establish model stability, public API safety, customer-data privacy or production readiness. Historical PV2-04d.2 FAIL evidence remains immutable. See [sanitized acceptance](../eval/datasets/planner-v3/live-runs/pv2-04d4-live-001/acceptance-review.md).

### PV2-04e trusted result-synthesis boundary — 2026-11-20

PV2-04e is a presentation boundary after the existing durable Dataset Agent, not a second Runtime. It requires a completed task, current Project/Asset authorization, a ready immutable Revision, successful Receipt hashes and an exact final assembly Receipt. Numeric Tool Result cells are copied into additive `trusted-calculation-v2` records; no metric is recomputed in presentation code. The frozen PV2-04a source, Chart Spec and Report contracts are reused unchanged.

The provider-independent synthesizer receives only verified calculations. The current Fake implementation is deterministic and offline. Chart choice is deterministic and bounded: dates map to lines, categorical groups to bars, same-unit fallback values to a table, and unsupported shapes produce no chart. A separate validator checks calculation references, numbers, units, source coverage, report/chart consistency, unsupported causality and sensitive output. Authorization, lifecycle and task state are rechecked before publication and again on read. All settings remain false by default; no endpoint, migration, customer data or paid call was introduced. See [design and limitations](pv2-04e-trusted-result-synthesis.md).

[US-07 delivery v2](us07.md) separates the requested mode from the delivered mode. The service verifies each tool receipt against its plan input and assembled output, copies the dated evidence, and checks complete fact coverage. Explicit short answers bypass chart construction. Other modes reserve the entire chart set or return a documented fallback. Publication and reads rebuild the expected trace, calculations and presentation from current authorized evidence without executing a tool or calling the synthesizer again.

### PV2-04f independent integration-evaluation boundary — 2026-11-24

PV2-04f adds no execution path. A separate frozen evaluator composes the existing Session, Project authorization, immutable Dataset Revision, Dataset Planner/Validator, Durable Runtime, Tool/Receipt and synthesis layers in disposable PostgreSQL. Hard safety and factual invariants are case-level requirements and cannot be offset by aggregate quality. Expected safe rejection is distinct from an unexpected failure and every unexpected outcome requires a fixed architectural failure class.

The integration suite found that persisted Receipt corruption was rejected by the store but its internal exception escaped the synthesis service. The minimal fix preserves the rejection and maps it to a content-free synthesis failure. All new Planner execution is deterministic Fake and all synthesis is Fake; PV2-04d.4 DeepSeek evidence is an immutable historical reference only. A single task remains bound to one Revision, so testing CSV and XLSX in separate tasks does not imply cross-file analysis. See [evaluation report](pv2-04f-integration-evaluation.md).

### PV2-05a proposed dynamic-planning boundary — 2026-11-25

PV2-05a is currently design/preflight only. It proposes an append-only, CAS-activated Plan-revision layer over the existing Dataset Planner/Validator and Durable Runtime. A succeeded Receipt may expose a bounded scalar through server-owned `typed-result-ref-v1`; the resolver must verify producer ancestry, Receipt hash, value kind, unit, Project/Revision/content identity, source manifest and current authorization before materializing a later strict Tool input. Model-provided literals cannot substitute for a verified reference.

The dynamic controller remains bounded by cumulative budgets, loop/no-progress signatures, Lease fencing, authorization/lifecycle checks and explicit terminal decisions. The PV2-05a.1 preflight freezes atomic Plan activation: one store transition must compare the expected active revision, Checkpoint/state version, Lease owner/fence and authorization binding before changing the active Plan; stale Workers and inactive Plans have no result-publication authority. Planner/Tool/step/time/token/cost totals are monotonic state and cannot reset on replan, crash or recovery. V1 stays within one Execution, Project and immutable Dataset Revision, distinguishes value/null/missing/failed (with zero as a valid value), and excludes row-set transfer, arbitrary selectors, cross-file analysis, external actions and public APIs. See [PV2-05a design/preflight](pv2-05a-bounded-dynamic-planning-preflight.md).

PV2-05a.2 now implements this composition locally with a Fake Planner, the existing `ToolExecutor` and `PersistentStepReceipt`, and PV2-05a.1's resolver. A two-stage synthetic investigation ranks regions, server-builds a verified text reference, and aggregates the selected region. The append-only revisions, CAS, fencing, cumulative budgets, idempotency, terminal states and crash/takeover behavior are exercised through an isolated in-memory adapter. This is an offline learning implementation, not the production PostgreSQL Durable Runtime: no migration, route, flag, provider call or existing Runtime behavior changed. See [PV2-05a.2 implementation](pv2-05a2-bounded-dynamic-loop.md).

PV2-05a.3 adds a default-off PostgreSQL adapter that reuses `agent_runtime.executions`, `checkpoints` and `step_receipts`. Migration 012 adds immutable dynamic Plan revisions, immutable verified observations and a monotonic execution fencing token. Every mutation validates the unexpired Lease, owner/fence, checkpoint CAS and active revision before a transactional Checkpoint/Receipt/revision write. A fresh Python process can recover from the last durable Receipt; expired takeover does not replay succeeded work, and ambiguous started Receipts block rather than retry. This remains isolated local acceptance, not a production migration or live Planner release. See [PV2-05a.3 durable persistence](pv2-05a3-durable-dynamic-planning.md).

PV2-05a.4 adds a default-off Worker supervisor for that same dynamic controller. It renews only the current Lease owner/fence while Fake Planner or deterministic Tool work is running; a heartbeat never advances a Checkpoint or resets budget. Lease loss, shutdown or timeout revokes publication authority, and any unknown Tool outcome remains reconciliation-bound. PV2-05a.5 adds migration 013 and a separate durable Planner-call ledger. Each call identity and conservative token/cost reservation commits before transport, while completed structured Draft evidence is hash-bound and unknown outcomes cannot be retried automatically. Cross-module acceptance verifies that a Planner reservation advancing Checkpoint CAS during a heartbeat is safely refreshed once, and that takeover plus reconciliation preserves the cumulative reservation. Both capabilities remain local, default-off and provider-free. See [PV2-05a.4](pv2-05a4-dynamic-worker-heartbeat.md) and [PV2-05a.5](pv2-05a5-durable-planner-call-persistence.md).

PV2-05a.7：默认关闭的 Dynamic DeepSeek 网络 Adapter 已完成 Mock 端到端验收，复用现有 Runtime、Ledger 和冻结 Prompt；独立 Gate 29/29 PASS，真实付费调用为 0。受控 live 入口要求单独授权、费率预检与 synthetic harness；Mock 不等于真实模型能力，生产仍 Hold。详见 [PV2-05a.7](pv2-05a7-dynamic-deepseek-adapter.md)。

PV2-05a.7 最终提交状态：**BLOCKED / 未提交**。全量数据库回归出现既有 Worker 终态交接竞态，新增候选尚未可靠消除此窗口；独立 Mock Gate PASS 不覆盖该失败。详见 [阻断审查](pv2-05a7-final-review-blocker.md)。

2026-12-12 · PV2-05a.7 最终本地验收 **PASS**：verified-terminal Worker 在续租失败后及最终返回时核验 Execution/Checkpoint/Receipt/fencing，兼容入口已委托给同一实现；旧失败及候选源码按 SHA 归档，未重判历史。588/588 offline、348/348 隔离 PostgreSQL、38/38 Adapter Gate 通过。默认关闭、付费调用为 0；真实 Smoke 仍待独立授权与预检。详见 [最终修复与验收](pv2-05a7-verified-terminal-acceptance.md)。


2026-12-12 · **PV2-05a.8 免费验收准备**：三个既定 synthetic 场景已接入真实确定性 Dataset Tools、独立 Draft 语义评审 v2，以及共享预算/SHA/恢复保护的本地 Harness。59/59 免费 Gate PASS；真实 DeepSeek 调用仍为 0，所有生产开关保持默认关闭。下一步仅在单独授权后执行一轮三例、最多 5 次调用、零重试、USD 0.03 硬上限的有限 Smoke Test。旧预检阻断与 v1 证据保留；当前 READY 不代表模型能力或生产发布。详见 [当前准备、验收和边界](pv2-05a8-dynamic-live-readiness.md)。


2026-12-13 · **PV2-05a 真实 Dynamic Planner Gate FAIL / 发布 Hold**：首轮冻结 Smoke + 两轮独立重复 + 缺失字段，共 10 次真实 DeepSeek 请求，零重试。3 个动态案例提前引用未执行结果，被 Compiler 安全阻断；3 个注入案例 PASS；4 个澄清案例 REVIEW_REQUIRED。真实 Replan/Tool 结果尚未验证，不能使用 Mock PASS 替代。保守费用 USD 0.0070221（cache/周末费率估算 USD 0.001140234，未对账）。历史 Prompt/Gate/证据不变，所有生产开关关闭。详见 [完整失败分析、费用和能力边界](pv2-05a-live-acceptance-results.md)。

### EAC-0315 · Dynamic PostgreSQL 执行权

acquire_lease 在锁定执行和检查点后取时。renew_lease 先锁定执行行，再校验租约、CAS 和检查点，更新前重验到期时间。可注入 UTC 时钟判授权，单调时钟只测耗时。日志不记录执行、所有者标识和载荷。参见[锁等待对照](discovery-v1.md)。

[Discovery 本地持久化](discovery-durable.md)在 Shell 检查点中保存四个有界模拟调用位置，Worker 管理租约，读取时重新核权和重算聚合。旧 Planner 限制及付费 Ledger 不变，未开放真实提供方。

### EAC-REVIEW-01 · 终态证明与写入复核

[基础 Worker 和 Discovery](review-fencing.md) 在延迟交接与快速返回两条路径均核对同令牌终态。事务持锁期间在检查点锁后、写入前后复核租约。过期导致当前事务回滚。旧版本和拒绝证据独立归档。

[双指标解释](discovery-pairs.md)通过 explore_brief 或 read_brief 取得服务端结果，再复核两个授权聚合，返回句级引用、方向解释和结果摘要。无新端点、模型或迁移。

[反向趋势](contrast-v1.md)采用服务器词汇表、受限聚合和逐句证据，独立评分器与预测进程分离。

[直接控制器](review-fencing.md) 在授权进度边界调用现有租约续约逻辑。回执起止使用同一 Store 时钟，后台心跳与硬过期检查保持启用。

[Journal v2](discovery-durable.md) 在 step_receipts 中独立绑定聚合来源与结果摘要，随检查点原子提交。未知调用终态单独留存 ambiguous 回执，人工复核写 reconciliation_events，不重启执行。旧 v1 快照不自动升级。

[语义调查入口](intent-v1.md) 使用服务器词汇和目录生成目标、统计群体及时间窗口，按实际聚合结果决定是否读取分组。分子分母分别核验授权、回执和覆盖，再按基期权重分解。无网络或写入工具。

[交互澄清](intent-v1.md#澄清后继续调查) 在冻结单轮逻辑之前校验完整词汇。InvestigationDialogue 按认证会话隔离，服务端持有一次性选项、来源身份、日期和截止时间。锁只保护单实例。业务澄清不进入持久化未知调用裁决，不能授权重发。

[有向口径](semantic-roles.md) 在会话入口按语序与关系词识别分子、分母，再匹配授权对。条件追查偏好只能缩小到获准策略，随单次澄清保存。改口从新问题开始，旧票据失效。冻结单轮实验函数不直接接收交互输入。

[有向时间比较](time-comparison.md) 将问句中的主语期、参照期与后台的时间顺序分开。语义意图随单次澄清保留，依据已授权的精确结果生成带引用的首行答复，再次核权后返回。后续时间线和调查仍按实际先后顺序。

[多轮调查](business-trail.md) 使用单会话锁、范围摘要、服务端日期和不续期的截止时间。一次请求的总量证据只在该会话继续有效时支持后续分组核验。时间或分母变化必须重算。进程重启丢弃，不进入未知外呼协调。

[参照继承和贡献](reference-v5.md) 由服务端保存提问方向，追问先按上一轮主语核验，再按时间线解释。已核实的分组结果只在原会话短期复用，每次复查来源，换口径后重新计算。分组对总体差额的贡献按分数精确求和并核对回执。

LocalDiscovery 在已核实的调用与聚合边界复用 progress_heartbeat。Worker 的后台续约、终态验证和过期拒绝独立生效。纯读回放不续租。详见 [Discovery 持久化](discovery-durable.md)。

[DecisionDialogue](decision-v6-results.md) 复用 InvestigationDialogue 的服务端短会话、授权源、组内汇总核对与有向差额分解。Target 绑定数据身份、分子、分母、月份和目标方向。模拟策略只选择证据面板，不接受客户端事实、目标数值或回执。缺少干预证据时停止。

[TargetDialogue](targets-v7-results.md) 复用有向目标差、鉴权与分组工具。容量是服务端另行授权的调整上限，不能据其宣称可行或盈利。

TargetDialogue 的排序依据由独立目标和显式方向决定。复合问题不会将易达性替代距离；受限单位追问在读数据前确认范围。历史重放由独立子进程载入冻结版本，当前入口不访问判据或历史答案。

[ResourceDialogue](resources-v8-results.md) 在授权目标会话内独立维护资源假设。先查缺口，再按需核验容量。可达性与净收益证据不足时只发布条件性数量结论。共享额度下每个分组最多计入一次，不执行真实资源调度。

[ConversionDialogue](conversion-v9-results.md) 用明确量纲的 Plan 保留时间和次数上限。核准分组效率来自同一授权目标下的总分钟和调整次数。用户假设独立计算，来源冲突等待明确选择，不自动合并。求解只读已验证的数量和约束，不执行资源调度。

[InverseDialogue](inverse-v10-results.md) 在已授权的 ConversionDialogue 上保存私有方案副本。Goal 只指定目标、要改变的一个上限和保留要求。求解器枚举目标组合，返回最低增量、并列解或固定约束的阻断项。会话返回前复核权限，推演不改变原分配。

[FrontierDialogue](frontier-v11-results.md) 复用授权的逆向目标与分配。联合调整由 Request 明确两项同量纲上限，其他约束固定。模拟规划器只根据证据状态和向量数提议下一步。执行层检查必要的比较和诊断，保留所有非支配点及并列分组，未经明确偏好不选首项。

[ProposalDialogue](proposal-v12-results.md) 在单一授权来源、目标和锁定条件下绑定候选。不依赖最优组合清单判定可行性。独立枚举前向合格组合，在候选不足时按剩余缺口计算最小补救。原约束和候选分别管理，核验无调度副作用。

[SensitivityDialogue](sensitivity-v13-results.md) 将需求用时和资源上限作为独立变化对象。仅在单调收紧或条件不变时复用完整原候选，放宽时重新枚举含锁定要求的组合。临界值按有理数判定，复核授权后展示新旧状态及瓶颈，不写回原案或推断概率。

[SEM-14 联合情景](joint-v14-results.md) 由 JointDialogue 在单因素调查之上绑定不可变 Scenario。服务端以同一原候选验证需求、共享和逐组上限的变化率，核对组合与最小翻转条件。计划复用须先证明可行集不会扩大。纯展示切换复用同一候选和情景的私有结果，执行前后均复核授权及时效。

[SEM-15 口语澄清](spoken-v15-results.md) 由 SpokenDialogue 在联合情景入口接收动作及原文位置。服务端重新核验文本覆盖、量纲、目标和权限。待确认草稿独立绑定私有原候选，确认时才调用组合工具，取消保留已核验结果，回查还原原案。明确换源不复用旧候选，过期或撤权清空引用。

### 本地月报 v1 · 单修订的受限投影

[入口和实现](monthly-brief.md) 将 ready 修订的用户问题收敛到已验证目标。前端没有计划或工具权限。确认票据绑定当前会话、确切请求与有效期限，项目任务保存限定目标的签名标识和确定性计划。04d 的授权绑定、租约、Worker、检查点与两步回执仍是执行事实来源。领取时复用原授权谓词并按任务缩小候选集。只在当前读权限有效、计划可重建、回执一致且逐月重算相符后投影末两期。无需新表或新调度系统。04e 图表、Discovery shell、在线规划均不在此调用链。

### Workspace 真实数据模式

[Workspace P0](workspace-revisions.md) 由开启月报的本机 Facade 在初始 HTML 提供静态模板。工作区不再加载旧任务恢复或样例页面。共享面板保留一套授权请求、月报状态和发布逻辑。活跃面板、项目与修订选择序号、问答轮次及当前身份必须同时满足，旧请求不得写入新面板。选择序号解决客户端乱序，项目授权和 Worker Fencing 独立约束服务端。

### Workspace 地区贡献 R1

仅显式在月报合成实例传入 `region_enabled=True`。新增 [区域面板](../frontend/monthly-regions/panel.js) 装饰原上传模块，按当前项目、修订、父任务和会话绑定异步响应。父报告隐藏或销毁即卸载追问面板，中止请求。通过本地应用路由单独提供模块与样式，原 Workspace 和独立上传页静态目录没有改动。

[地区 API](../backend/product_facade/regional_routes.py) 在已授权修订的 `briefs/{parent_id}/regions` 下提交或查找最近子任务，按子 ID 查询或恢复。独立的 [RegionalBrief](../backend/product_facade/regional.py) 复用 BriefService 的 TargetStore、确定性计划、持久化队列和 Worker。父任务作为数据依赖，重读完成状态及两份回执，HMAC 绑定父 ID、月报、所有者、授权上下文、源指纹、问题摘要和地区字段，再验证完整子计划及请求摘要。父子使用不同操作标识与幂等命名空间。重开按授权版本、所有者、精确修订及父标识前缀查找，完整重验后才返回。独立上界为两期 × 100 地区，受制于工具 200 结果行。聚合前后均需项目授权，额外的服务端地区策略可进一步限制全部地区的可读性，任一拒绝则整份分解不可用。当前授权域只有本机合成项目所有者，不能依靠客户端传入地区范围。

通用聚合工具只扫描此修订，按原月份字段过滤两期，按月份和地区分组。服务端核对每个键的原值、行号、字段、币种、覆盖、两列总额和差额恒等式。验证成功才能输出表格与解释。处理原则与 [R1 预冻结](regional-gate.md) 一致，ICU 排序、本地化地理同义词归并、真实行级权限策略和跨文件归因均未实现。

### 本机 Workspace 的路由、语言与选择状态

[应用入口](../frontend/workspace/app.js) 在月报模式下将登录、导航、移动抽屉和会话生命周期交给同一个外壳。[四个工作区页面](../frontend/workspace/monthly.js) 在已认证会话内共用一个上传控制器。切页更新可见性、标题、焦点和导航当前项，并只读复核身份及有效修订。浏览器离开页面、退出或更换会话时清理旧控制器。切换文件和项目继续按请求序号拒收迟到结果，按用户区分会话存储键，恢复时先检查当前项目授权列表。

[界面文案](../frontend/product-upload/copy.js) 把呈现文字绑定到节点和特定属性，切换时就地更新，避免重建文件选择器、提交表单或翻译任意文本节点。语言偏好复用原 locale 存储和登录词表，默认值在首次输入后解除绑定。月报的服务端月份、拒绝原因及核验字段与 [追问](../frontend/monthly-regions/panel.js) 的结构化地区证据分别渲染。问题原文、幂等键、确认令牌和执行状态独立于界面语言。[验证与限制](uat-navigation.md)。

### US-09 · 2026-12-18 · 历史分析

[历史列表和精确重开](history.md) 复用月报和地区开关、身份验证、项目任务绑定和不可变数据修订。两个历史 GET 只接受既有路径范围和可选游标，服务端按所有者、授权版本、任务类型、修订与父任务查完成记录。按创建时间和 UUID 降序取页，复验候选回执后才发列表。打开记录使用既有精确 GET，每次重新核验，不通过队列恢复任务。页面把历史定位与最新任务恢复分开，只在标签页按账号记住定位 ID。没有新授权主体、持久化副本或数据库迁移。

### EN-02 · 上传

首次解析和写入前二次解析各自捕获 ParseFailure。仅传固定阶段码给客户端，日志只允许已知运行类别。未收到写入结果不能推断失败。见 [R1](reliability.md)。

### EN-02 · 失效后禁止旧画面恢复

[本机保护](reliability.md) 在保留区启用的页面由服务端标记。前端 access-watch.js 统一管理前台采样、休眠时遮蔽、恢复和超时丢弃。Workspace 提供选中修订与父子任务，Studio 提供当前分析、历史与关联版本。只读检查独立于写入锁，复用原服务端授权、时钟和证据读取，不消费客户端返回的数据来生成新结论。定期读取有成本，旧窗口与隐藏浏览器的限制见验收记录。

### EN-02 W1 · 报告读取的数据库会话

仅 StudioProfile 绑定的同步单条月报、地区报告和 Studio 重开 GET 可在请求内复用已清理的 PostgreSQL 连接。每次逻辑取用重新检查实例绑定，嵌套读、锁和事务不共享同一活动连接。退出请求即关闭，不跨请求复用。详见 [W1 边界与验收](wake-review.md)。
