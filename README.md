# Enterprise Analytics Copilot

**[固定工作台的每周邮件](docs/studio-owner-mail.md)** 可显式切换至本人 Brevo 通道。仅向通过真实验证并主动订阅的邮箱投递。原本机测试证明不能直接用于外发。

**[工作台文件与每周提醒](docs/studio-weekly-settings.md)** 自由分析中可查看文件和报告的访问截止时间。在「每周分析 → 分析设置」切换分析规则和每周提醒。可选择一周中的任一天、时间、时区，按需订阅测试邮件或单独下载日历。

**[自由分析 · 连续追问](docs/studio-dialogue-v8.md)** 商品比较、预测咨询和回到排名时沿用同一组筛选。查看不同目标的取舍和可核实的依据。旧记录保持原样。

**2027-01-01 · [自由分析中的预测方法咨询](docs/studio-method-advice.md)** 可以直接问该怎么预测销售额，继续比较方法、期限和净额。本机展示现有回测，区分短期误差和长期可验证性。识别为咨询的轮次不调用模型。

**2027-01-01 · [自由分析与跨周复盘 v7](docs/studio-v7-acceptance.md)。** 在商品交易表上先问该关注什么，再换目标、追问风险或撤销排除。每周分析会同时显示全部商品和剔除主要冲销商品后的净额变化。缺成本不推断利润，缺日期时先核对范围。仅开发环境验收。

[每周分析的交易日期](docs/connected-diagnosis.md)支持月/日/年和日/月/年文本。只有整列支持唯一顺序时才推荐日期范围。请核对识别的顺序、截止日和币种。

**[大表跨周复盘](docs/connected-diagnosis.md)**　在「每周分析」上传或打开当前项目文件。单张销售表覆盖至少 21 天时，可用「同文件三周复盘」看前 14 天，确认保存后再对照最后 7 天。也可先存两周，再上传下一周。支持日汇总与带正负号的交易流水。保存、决策登记和提醒各自独立。

**[每周分析与项目口径](docs/connected-diagnosis.md)**　分析工作台保留「自由分析」和「每周分析」。进入每周分析，上传原始表或使用项目中有效的当前文件，点「选择分析范围」核实匹配和日期，无需先提问。也可点「查看示例报告」先看内置数据的结果。「已保存的分析」用于查看已存销售对比并跟进下一周。右上角「分析设置」可预选币种和销售额是否已扣退款。不确定时保留「分析时确认」即可。库存、复购和每周提醒按需展开。可选近 7 天、近 14 天或两个完整自然周。大表先按已确认范围核算，再展示重点。原来的两周行动复盘、提醒和邮件仍需单独确认。

在混合模式的商品对比报告中，如果追问方案未通过校验或额度用尽，可选「在本机继续 · 不扣次数」。本机复核沿用该报告的范围，另存为本机结果。[查看验证范围](docs/studio-flex.md#本机接续与多指标追问)。

**[多轮商品决策与百万行导入](docs/studio-flex.md)**　报告下方可直接改目标、追问风险或排除上轮领先项。工作台对照净交易额、正向销量和冲销，说明证据不足之处。自由分析已用 300 万行合成 CSV 验证导入，具体耗时和文件边界见记录。

**[商品全量比较](docs/studio-wide-ranking.md)**　自由分析先比较保留范围内的全部商品，再显示榜单。支持追问最低、改按销量、排除上一名。订单缺成本时用净交易额筛选候选，盈利仍待核实。

**[固定工作台的 DeepSeek 调查](docs/studio-deepseek-practice.md)**　已绑定平台试用的本机账号可在[自由分析](http://127.0.0.1:18854/studio/#login)导入合成工作簿，单选 Pricing，查看剩余次数后主动选择「用 DeepSeek 分析」。只发送本轮问题和标准化能力。工具在本机核对原表、复算和接续上下文。普通启动仍为本机模式。

**[同一份 Excel 的五项本地演练](docs/connected-diagnosis.md)**　固定工作台启动后，下载[合成工作簿](http://127.0.0.1:18854/studio/operating-trial.xlsx)，在自由分析上传一次。先在「每周分析」打开「选择分析范围」检查原表，再单选 Pricing 调查变化，追问「是偶发还是持续的？」或「如果优先考虑利润呢？」。另可用本机演示数据设置[周报与行动复盘](docs/weekly-loop-next.md)。[限权百万行汇总](docs/scale-next.md)为独立工程验证。

**固定体验账号**　推荐用项目 Python 运行 `python -B -m scripts.studio_practice --serve`，打开[本机固定登录页](http://127.0.0.1:18854/studio/#login)。首次使用虚构邮箱注册，以后登录即可。独立保存账号和项目，原文件仍按原期限清理。固定版与旧一次性商品预览共用端口，启动时只选一种。详见[固定与临时入口](docs/operating-workshop.md#固定与临时入口)。

**[经营诊断与口径演练](docs/operating-workshop.md)**　用项目 Python 执行 `python -B -m scripts.studio_preview --enterprise-preview --serve`，打开 [本机工作台](http://127.0.0.1:18856/studio/)。新建合成账号与项目，在分析工作台试算退款归属、复购周期与库龄，核对变更的周次、原行和历史。请仅使用合成资料，审批为模拟流程，保留自由分析和两周对比。邮件留在本机，无模型费。

**产品定位 · 面向不同规模企业的 AI 自主经营分析与决策支持平台。** 小企业借助主动诊断弥补分析资源不足，中型企业统一指标口径、持续监控并减少重复工作，大企业的分析师、业务团队和管理层按权限开展大规模跨部门分析与决策复盘。

[五项产品战略](docs/product-vision-v2.md) · [路线图](docs/product-roadmap-v2.md) · [任务与估点](docs/product-backlog.md) · [产品管理](docs/product-management.md) · [首轮对照](docs/uat-operations.md) · [企业规模与权限验收](docs/uat-enterprise.md)

**[本机商品调查](docs/studio-decisions.md)**　用项目 Python 运行 `python -B -m scripts.studio_practice --serve`，打开 http://127.0.0.1:18854/studio/ 。使用虚构邮箱和页面上的本地验证码注册。在「自由分析」上传合成明细，问“哪个产品最受欢迎？越便宜卖得越好吗？和季节有关吗？”。点击「继续探索」缩小年份，再问“如果优先看利润呢？”和“为什么？”。此入口不调用模型，不外发邮件。

**大表导入与恢复**　[合成验证](docs/studio-import.md#large-imports)覆盖 50 万行 XLSX 的检查、确认排除、汇总和清洗后预览。选好文件就能看到导入阶段和本轮用时，同时可以起草问题。首次检查显示已读行数，确认清洗后有可靠总数才显示进度条。状态暂时不明时点“查看进度”，确认中断后可在原版本有效期内“按原文件重试”。试用独立登录版可运行 `analytics-agent-env/bin/python -B -m scripts.studio_preview --import-preview --serve`，使用空闲回环端口 18849、新临时账号与合成数据。请勿把 64 MiB 的上传上限当成所有文件均能完成计算的保证。

**阶段 0 开发检查点 · 尚未部署。** 在已登录项目的 Analysis studio 中选择「自由分析」提问，或切到「经营周检」核对两周商品明细。周检可直接拖入 2 MiB 以内的原始 CSV 或 XLSX，按商品日明细核对两周。本机识别工作表与中英文表头，只追问有歧义或缺少的必要字段。CSV 模板可选，隔离体验版也可点「体验合成示例」。核对销售额口径、时区与决策时点后确认。无需输入问题，最多展示三项。点击原始记录复算，按需下载两周证据 JSON。可将[每周提醒](docs/studio-weekly-settings.md)导入个人日历，仍需补充新数据。独立于通用 Agent、模型额度与历史。详见[规则、证据与 R01–R15](docs/stage-zero.md)。通用价表需按 `amount-v6` 重新导入，未分摊订单费时仅查非成本指标。净额问题须先核实退款口径。周检查 `weekly-v4` 拒收 Excel 布尔值，数量和金额列遇到 Excel 日期或时间会指出单元格，须核对后重选。旧范围需重新确认。第三周缺少成本或应扣退款时，可在原授权内补传订正文件，决策和各版结果仅在本次面板保留。

**[周报邮件](docs/stage-zero.md#周报邮件与通知偏好) · 注册时一次验证。** 用项目 Python 执行 `python -B -m scripts.studio_preview --registration-preview --serve`，打开本机 18852，用虚构邮箱注册。验证码在注册页面的本地测试收件箱显示。项目「设置 → 通知」直接使用注册邮箱，默认不订阅。可勾选「附上经营数据摘要」，保存并试收周报。定期收信还需启用「每周分析 → 分析设置 → 每周提醒」。本地模式不会外发。独立的 [Brevo 本人试收配置](docs/stage-zero.md#brevo-本人试收)默认关闭。

**每周提醒 · 登录版合成演练。** 选择「提醒我复核数据」自行更新文件，或同意只读查询 PostgreSQL 17 合成销售库并选择风险提醒。按需勾选本机测试邮件。启用后可点「立即运行」预览。关闭浏览器后，仍需本机服务运行。计划默认关闭，最多 28 天，停止临时预览后清除。下载日历不启用计划。

[阶段 0 的浏览器与数据库检查](docs/stage-zero.md#隔离浏览器与数据库复验)可单独打开合成周检查页，或显式选择含 Docker 预检的隔离回归。[登录与 PostgreSQL 17 联验](docs/stage-zero.md#postgresql-17-与登录联验)使用 `analytics-agent-env/bin/python -B -m scripts.studio_preview --serve`。通过后仅在本机 18847 提供隔离体验。已用本机 Docker 验证 14 份迁移、登录和重启恢复。在隔离体验版的周检查中可直接载入两周和第三周合成数据，仍需逐次确认口径。

**登录后接续第三周 · MON-02、ACT-03 合成试用。** 在临时登录版确认两周样例后，展开“保存基准，下周接续”，单独确认保存。可登记决策和行动，重登后点“载入已存记录”，导入第三周复盘。未授权时沿用单窗口流程。每项目一份基准，最多 28 天，正常关闭临时实例时清除。项目改名或移入回收站会使旧基准失效。仅供合成演练，未向普通工作台开放。若 18847 正在试用，另起一套临时登录版可用 `python -B -m scripts.studio_preview --serve --secondary`，仅监听本机 18848。两套账号与数据分离。[验收步骤](docs/uat-operations.md#跨周登录演练)

**体验三周经营演练。** 在仓库根目录运行 `analytics-agent-env/bin/python -B -m scripts.weekly_browser`，打开输出的本机地址。载入两周数据、确认口径，查看周报，分别记录选择和实际行动，再载入第三周复盘。只接受开发样例。点击「清除本次检查」、刷新或到期后清除临时结果。[操作步骤与核对数字](docs/stage-zero.md#三周经营演练) · [独立验证与计时](docs/uat-operations.md#6-val-01-与-val-02-开发交接)。

**2026-12-26 产品方向。** 首批面向中小企业验证「畅销商品是否在亏损」。对照 ChatGPT 普通提问与熟练工作流，尚未实测。保留现有 Excel/CSV 分析。数据库、数据仓库、跨部门权限、预警、长期复盘及更大规模均为规划目标。下列条目按各自版本记录已有能力和限制。

## 现有开发版与历史验收

[Studio P1 开发版 · 选图、报告与并发复核](docs/studio-p1.md) · 报告和图表库根据问题和有效数据推荐图形。比较高低用条形图，按月看变化用折线图，核实总数后可以看占比。点图中数据查看表格，点检查提示直达计算假设。DeepSeek 对比报告可单独下载当前问题的 TXT 摘要。更换图形和下载已有报告均不产生新的模型请求。已通过隔离测试，尚未部署。

[围绕一份报告继续分析 · ST-DECIDE](docs/studio-decisions.md) · 本机混合工作台支持在 DeepSeek 对比报告里点「继续探索」。可以先问“哪款商品最受欢迎，为什么，适合做主打吗？”，再改成“利润优先呢？”，或限定原表覆盖的年份。每次提交会标明使用的额度。只想查看旧结论时打开历史报告即可。

[读报告与选择导出格式 · ST-READ](docs/studio-reading.md) · 在「分析报告」打开已保存的问题。先读结论和可用的建议，再看图表。展开「查看依据」核对对比项、计算假设和来源。右上角「导出报告」可下载本次结果表（CSV、TSV、JSON），或将当前文件版本的全部已保存问题导出为 PPTX。

[清洗后预览与导出 · ST-CLEAN](docs/studio-clean.md) · 导入完成后，在「预览数据」中切换「原始数据」与「清洗后」。也可以从「数据检查」直接查看用于分析的记录。点击「导出」可选当前表或全部已导入表，并指定 Excel、CSV、TSV 或 JSON。多表 CSV 和 TSV 会打包为 ZIP。清洗结果沿用已确认的选择，原文件保持不变。下载到本机的副本由用户保管。

[原始数据预览与项目同步](docs/studio-sync.md) · 在选表、确认清洗或导入完成时点击「预览数据」，查看原始 CSV 记录和 Excel 可见工作表。输入行号并按回车可以定位到原行。空值、重复和空行按源文件保留。预览不调用模型，分析仍使用确认后的范围。

[Studio 项目与个人资料](docs/studio-interactions.md) · 在原表工作台的「分析工作台」上传表格，多表工作簿可核对选表后点击深蓝色「导入所选表」。在「分析工作台」可以先写问题，数据就绪后再运行。左下角账户 → My profile 可修改显示名，预览并选择六种头像颜色。显示名随账号保存，颜色仅在当前浏览器按账号保存。登录邮箱只读。

[Studio 混合模式](docs/studio-hybrid.md) · 在已启用的本机工作台，上传并检查数据后直接用 DeepSeek 分析。默认使用平台额度，每个账号每天最多 5 次，受共享上限限制。左下角账户 → Settings → Model & API 可查看余额、启用或移除自己的 DeepSeek API 密钥（BYOK）。个人密钥仅限当前登录会话，最多保留一小时。请求发出后即使失败也计次，查看历史不计次。请勿将密钥或其他敏感信息写入分析问题。仓库不包含有效授权。

[旧版单账号 DeepSeek 规划试用](docs/studio-deepseek-v1.md) · 仅已单独授权的本机实例和账号可用。导入完成后选择 DeepSeek，每次写完整问题。仅问题原文和标准化分析能力发送到模型，上传文件、单元格和历史留在本机。问题中不要写敏感数据。服务端验证计划并按导入范围计算结果。可主动选择本地工具，付费失败不会自动改用离线规划。其他实例继续沿用下方原有逻辑。

[Studio 导航与项目管理](docs/studio-navigation.md) · 登录本机原表实例的 `/studio/`。在首页或「全部项目」中点击项目右侧的 ⋮，可以重命名或移入回收站。在「全部项目 → 回收站」中恢复。登录同一实例的同一账号后，名称和回收状态跨浏览器同步。旧版本的浏览器设置可以从「全部项目」中核对后单独应用。文件和报告的有效期仍为上传后一小时。打开项目后直接上传文件，数据就绪后点击文件名即可切换版本、另传文件或删除当前版本。首次生成结果后「分析工作台」展开「提问分析」「分析报告」「图表库」。报告可按问题或文件标识搜索。点击图表回到对应版本的分析，再点柱形查看汇总和计算依据。支持导出当前报告的结果表 CSV，或当前文件版本所有报告的 PPTX。旧版月报仍沿用[任务导航](docs/studio-task-ui.md)。

左下角账户菜单提供个人资料、设置与退出登录。进入 Settings 后，在 General 切换语言，在 Data & privacy 管理已启用的恢复码。偏好即时生效，用右上角 × 或 Esc 返回。原表与月报入口共用前端，能力、账户和数据仍按各自实例隔离。原表体验可使用[合成订单](docs/mvp-orders.csv)询问 “Calculate average order value”。

[原表智能导入](docs/studio-import.md) · 新启动的原表实例会自动检查 CSV 和可明确识别的单表 Excel。多表文件在「数据来源」中推荐工作表，点开详情可调整。只读检查先统计缺失和重复，跳过空行并去掉字段首尾空格。排除不完整记录或重复副本前需确认。选择仅用于这个文件版本，原文件不变。可在「数据检查」核对扫描行数、排除行数和实际分析行数。

[SP2 离线语义规划](docs/table-business.md) · 新建的本机原表实例使用独立 PostgreSQL 模拟额度与离线子进程。可在预测 GMV 和计算客单价后说明两项都只看某地区、其他地区不算，或在英文中把限定对象放在句末。地区必须来自当前数据。状态未决时停止，勿反复提交。旧配置不自动建表或迁移。

[SP1 离线范围规划](docs/table-business.md) · 原表实例支持在预测和客单价问题后补充全局或单项目地区限制，例如“这两项都只算某地区。”需要替换为数据中的实际地区。候选来自本机规则模拟器，服务端按原句和已授权版本验证。未接入在线模型。

[只计算指定地区](docs/table-business.md) · 可以把范围放在问题末尾。比如“预测2023年至2024年的GMV。计算平均订单金额。以上两项均只使用海岬地区。”如果只想限制预测，将最后一句换成“本次预测仅使用海岬地区。”地区名要能在上传的表内找到。遇到某一项的地区选择框，选好并提交即可继续，其他已完成结果保留。

[预测与客单价的地区范围](docs/table-business.md) · 新版本独立原表入口支持“预测2023年至2024年的GMV。所有计算排除南岭。计算平均订单金额。”将中间一句换成“仅预测排除南岭”，客单价就覆盖全部地区。请换用表内唯一地区名，核对每项的行数和订单数。旧报告提示范围无法核实时，请重提完整问题。旧表缺少分地区的订单证据时需重新导入。

[金额映射](docs/header-contract.md) · 订单与结算须使用核实的基础金额。分币或倍数需在来源处确认，程序不换算。已保存的冲突结果不能再用于核对。

[多目标与补答](docs/table-business.md) · 编号、换行、句子或分号都可表达多个目标。若需连续确认年份和地区，按提示逐项回复。查证其他条目后可用「#2 西部」继续补答第 2 项。明确改变范围时可写「另外看总体销售额」。

[自然段调查](docs/table-business.md) · 在新版本独立原表实例上传后，可直接输入“查看某个地区的销售额。再看该地区的月度趋势。另外看总体销售额。”从列表选择地区并提交，或直接回复地区。当前为离线确定性分析，有范围与词汇限制。

[原表金额口径](docs/table-business.md) · 请核对基础币种和金额单位。新版本拒绝冲突来源。旧版限时原表报告缺少校验标记时，请从原始文件重新导入。普通 Studio 的合法核对记录无需重新导入。

[原表整份调查](docs/table-business.md) · 仅新版本独立原表实例可用。可以直接描述多个目标，也支持按行写独立主题，例如「仓储：比较旺淡季存储成本和利用率」「配送：比较 Prime 配送时效和满意度，评估承运商」。不必自己编号，生成后可用「#2 展开」查证。缺少条件时按提示补选，导出前请核对缺口。也可询问 “Calculate average order value” 等单问，缺少正向订单明细时需补证。

[本机密码恢复](docs/auth-r1.md) · 须先在支持恢复的实例凭当前密码预领一次性码。旧实例需另行安排维护，未启用时不提供重设。

[AUTH-D23 登录与注册](docs/studio-auth-line.md) · 持久 Studio 运行时打开 [本机资料库入口](http://127.0.0.1:8826/studio/)，沿用原账号。独立体验环境无需重新初始化。

[原表业务复验与取证](docs/table-business.md) · 独立本机原表入口支持明确范围的预测、交叉分析、限期提问历史和 PPTX 摘要。业务 P0 待独立复验。

2026-12-20 · [本机原表工作区与启动方式](docs/local-tables.md) 支持独立一次性和持久模式，原表可读一小时。业务验收 HOLD。

2026-12-19 · [前期 Sprint 与复验](docs/foundation-sprint.md) · 新 D 版支持按列确认、订单与结算双表核对、全期筛查及反例。仅本机合成，使用离线确定性策略。旧体验 Web 未切换。

2026-12-19 · [持久 Studio UAT](docs/studio-persistent.md) 使用 8826，后续登录保留项目和历史。8816 仍为一次性入口。

2026-12-19 · [Studio 认证与复验](docs/studio-auth.md) 已复用原 Workspace 登录与注册。参见[独立前台启动方法](docs/studio-d.md)，默认英文，语言在 Settings 保存。

2026-12-19 · [Analysis Studio D1 · 启动与复验](docs/studio-d.md) · `bash scripts/studio-local.sh serve` → http://127.0.0.1:8816/studio/ 。[D1 判据](docs/studio-d-gate.md) 使用独立、默认关闭的临时库配置。授权修订 → 完整序列聚合 → 逐格对账与双回执 → 签名会话与版本化焦点。禁止接入真实数据或模型。

2026-12-19 · [第二轮隔离体验](docs/uat-round-two.md) 复用已有 Workspace。仅允许本机合成样表，独立端口、Cookie 和测试库。

2026-12-19 · [US-10 双标签复核](docs/retention-recheck.md)。同账号多标签操作前核对登录会话，区别页面静置与新读。

2026-12-19 · [US-10 数据过期与删除](docs/retention.md)。仅在新建的隔离合成 Workspace 显式启用。资料库按修订确认，先禁读，双文件清理完成后释放配额。普通入口默认关闭。

2026-12-19 · [US-08 结果视图](docs/views.md)。在本机 Workspace 打开月报或指定历史追问，可切换简答、图表与页面报告。切换时复核原任务权限与来源，超过 32 个地区保留完整报告。

2026-12-18 · [US-09 历史分析](docs/history.md)。在资料库选定修订，进入分析与对话，按时间查找历史月报，在选中的月报下打开指定地区追问。沿用本机合成实例和当前项目权限。

2026-12-17 · [首次 UAT 本机体验及复验](docs/uat-navigation.md)。运行 `analytics-agent-env/bin/python -B -m scripts.region_demo --serve-synthetic`，打开 [Workspace](http://127.0.0.1:8796/#login)。仅使用合成数据。默认英文，Settings → Language 切换语言。Data Library 选择版本，Analysis & Chat 核对月报并追问地区。

2026-12-17 · [Workspace 地区追问与独立复验](docs/regional-followup.md) 已在独立本机合成实例打通。月报下可继续问“哪个地区拖累了销售”，按两期原行和回执核对。默认关闭。下列旧审查结论按时间保留。

2026-12-16 · [架构与产品就绪度审查](docs/product-readiness-audit.md) · [两年销售数据实测](docs/product-readiness-evidence.md)。SEM-15 已收尾。Workspace 选文件后仍是样例，独立本机上传页只到预览。用户自助调查、报告和追问尚未贯通。

2026-12-16 · 新增只读自主探查实验，支持多条证据路径，保留历史真实失败。 [自主洞察研究](docs/discovery-v1.md)

2026-12-16 · 真实决策 v2 结构通过 8/9，首错停，未运行 63。确定性默认，未发布模型散文。 [复盘与学习检查](docs/decision-live-v2.md)

2026-12-16 · PV2-05e 真实合成首例校验失败，停止后未重发。默认使用确定性解释。跨领域决策与自由文本隔离仅完成离线实验，付费及生产 Hold。
2026-12-16 · 区域合成真实验收范围与多分支账本保护。 [试验记录](docs/pv2-05e-live.md)

2026-12-16 · PV2-05e 对比两地营收差距与行均值排名，默认确定性解释，可选本地模拟模型。 [实现与评估](docs/pv2-05e.md)

2026-12-15 · PV2-05d 新增区域营收中文报告、英文图表与短答，限本地模拟模型。 [设计与验收](docs/pv2-05d.md)

2026-12-15 · PV2-05c 已完成本地合成验收。三工具链可共享已验证的区域引用。Mock Planner，生产关闭。 [实现、复验及限制](docs/pv2-05c.md)

开发与验收遵循仓库 AGENTS.md。 [研究与质量指南](docs/engineering-guidance.md)

2026-12-15 · PV2-05b 本地人工协调通过隔离验收。未知请求可暂缓，证据充分时安全关闭，禁止自动重发。仅合成场景，未开放生产入口。 [验收与限制](docs/pv2-05b-review.md)

2026-12-14 · **PV2-05a Dynamic Planner 有限真实验收 PASS / 生产 Hold**：独立 Prompt v3 + Harness v3r2 在冻结规则下完成 15/15 真实案例执行（Smoke、两轮重复、改变数据、中文最低值/缺失字段），25 次请求，10 次真实 replan，实际 Dataset Tool/Receipt 结果一致。本次含失败修复共 33 请求，零自动重试，保守 usage USD 0.0277122；预算累计预留 USD 0.215 / 0.30。旧 FAIL/BLOCKED、SHA 和证据不重判。所有生产开关关闭；这不是长期稳定性或生产发布。详见 [修复、费用、覆盖与学习验收](docs/pv2-05a-frontier-live-final-acceptance.md)。

保留历次阶段状态。当前状态以页首最近阶段的验收报告为准。

2026-12-13 · **PV2-05a 真实 Dynamic Planner Gate FAIL / 发布 Hold**：首轮冻结 Smoke + 两轮独立重复 + 缺失字段，共 10 次真实 DeepSeek 请求，零重试。3 个动态案例提前引用未执行结果，被 Compiler 安全阻断；3 个注入案例 PASS；4 个澄清案例 REVIEW_REQUIRED。真实 Replan/Tool 结果尚未验证，不能使用 Mock PASS 替代。保守费用 USD 0.0070221（cache/周末费率估算 USD 0.001140234，未对账）。历史 Prompt/Gate/证据不变，所有生产开关关闭。详见 [完整失败分析、费用和能力边界](docs/pv2-05a-live-acceptance-results.md)。


2026-12-12 · **PV2-05a.8 免费验收准备**：三个既定 synthetic 场景已接入真实确定性 Dataset Tools、独立 Draft 语义评审 v2，以及共享预算/SHA/恢复保护的本地 Harness。59/59 免费 Gate PASS；真实 DeepSeek 调用仍为 0，所有生产开关保持默认关闭。下一步仅在单独授权后执行一轮三例、最多 5 次调用、零重试、USD 0.03 硬上限的有限 Smoke Test。旧预检阻断与 v1 证据保留；当前 READY 不代表模型能力或生产发布。详见 [当前准备、验收和边界](docs/pv2-05a8-dynamic-live-readiness.md)。


Development has completed Phase 5.8b local Fake/Mock acceptance. The repository includes the accepted Phase 3 RAG path, Phase 4 bounded Tool Calling, Phase 5 durable planning/Worker foundations and a bilingual responsive Workspace connected through a default-off localhost Bridge to the fixed synthetic quarterly-sales task. Existing `/chat` remains on analytics-v2, `/rag/chat` remains separately controlled, Agent features remain default-off and no Tool or Agent workflow is publicly deployed. Product Vision v2 defines the document-first direction; real customer CSV/XLSX intake, production identity/project authorization, reports, collaboration and production data lifecycle controls are still planned. This is not a public production release.

PV2-01 now has a **completed local, default-off CSV/XLSX parsing foundation**, with explicit typed contracts, scoped revision identities, bounded process parsing and synthetic validation evidence. This is not an upload feature or real file analysis. See [design, limits and value metrics](docs/pv2-01-file-parsing.md).

PV2-02a adds a **default-off private Dataset persistence foundation for trusted synthetic harnesses**: project-scoped immutable revisions, opaque local blob references, PostgreSQL metadata, project-wide duplicate recognition, atomic logical-byte quota reservation and conservative reconciliation. It adds no upload/API/authentication path and was migrated only in disposable databases. See [design and limitations](docs/pv2-02a-private-dataset-persistence.md).

PV2-02b locally adds **default-off lifecycle enforcement and bounded maintenance** for that trusted synthetic store: expiry blocks reads, deletion is marked before resumable physical cleanup, fenced operations release logical quota once, stale writes reuse verified reconciliation, and GC removes only reference-checked orphan/staging files under an exclusive maintenance lock. It adds no scheduler, public route, customer-data path or user recycle bin. Production object storage, backup/derived-data deletion and real authorization remain future work. See [lifecycle design and limits](docs/pv2-02b-dataset-lifecycle.md).

PV2-02c completed a bounded local reliability acceptance with a frozen synthetic fault matrix; it did not validate production storage. PV2-03a adds an **independent, default-off localhost authentication and session foundation** with Argon2id credentials, opaque HttpOnly sessions, CSRF/origin controls, expiry/revocation and rate limiting. PV2-03b now adds the **default-off local single-owner Project authorization foundation**: live-session project/asset/task checks, cross-user denial, versioned revocation propagation and metadata-only authorization audit. Neither capability is mounted on the normal API or Agent bridge, and neither is a public multi-user release. See [PV2-03a authentication](docs/pv2-03a-local-authentication.md) and [PV2-03b authorization](docs/pv2-03b-project-authorization.md).

PV2-04a adds a **default-off localhost Product Facade and versioned Dataset analysis contract foundation**. It composes the real local Session with private Project authorization, permits creation/read of a single-owner Project and validates an exact ready Dataset Revision plus centralized clarification requirements. Validation explicitly creates no task and performs no upload, blob read, calculation, Tool/model call, chart or report generation. See [PV2-04a design, Feature Value Gate and downstream boundaries](docs/pv2-04a-local-product-facade.md).

PV2-04b now adds a **separate, default-off localhost synthetic upload path**: idempotent named Projects, bounded raw CSV/XLSX requests, deterministic validation, private immutable revisions, owner/revocation enforcement and a schema-visible but value-redacted preview. It is not mounted in the normal API, does not accept customer files, and performs no analysis, Agent, chart or report work. Migration 011 was validated only in disposable PostgreSQL. See [PV2-04b design, API, acceptance and production limits](docs/pv2-04b-authorized-dataset-upload.md).

PV2-04c locally adds **six default-off deterministic Dataset tools** over an exact authorized immutable Revision: profile/quality, typed filter/group/aggregate, comparison, derived metric and bounded ranking. Decimal/unit/source provenance is preserved; ambiguous fields, dates, units and zero denominators fail closed or return explicit limitations. There is no public analysis endpoint, free-form code/SQL, Planner/Agent integration, chart, report or paid model call. See [PV2-04c design, calculations and acceptance](docs/pv2-04c-deterministic-dataset-analysis.md).

PV2-04d locally connects those tools to the **existing self-built durable Agent stack** through a separate `dataset-plan-v1`, exact Project/Revision validation, atomic task authorization binding, persistent queue, Checkpoint/Receipt recovery and structured result assembly. Fake/Mock planning and disposable PostgreSQL are used; all Agent flags remain off, no HTTP route or paid model was added, and the historical sales Agent is unchanged. See [PV2-04d design, learning gate and limits](docs/pv2-04d-dataset-agent-integration.md).

PV2-04d.1 locally adds a **separate default-off DeepSeek Dataset Planner Adapter** without adding another Runtime. It sends only schema/type/unit/approved-metric metadata, compiles the untrusted JSON draft into the existing `dataset-plan-v1`, and still requires the existing Validator, authorization and Durable Runtime. Final review preserved v1 as history and created v2 after finding temporal-scope/year-assumption defects in the original example. PV2-04d.2 then ran the frozen four-case real-model smoke: schema was 4/4, but two comparison cases failed Core Task Completion because month ranges generated by the Planner were not executable as literal `compare_dataset_revision` dimension values. The original FAIL, scores, four calls and USD 0.0044352 conservative cost evidence remain immutable; Planner release stays Hold. See [PV2-04d.1 design](docs/pv2-04d1-deepseek-dataset-planner.md) and [PV2-04d.2 failure evidence](eval/datasets/planner-v2/live-runs/pv2-04d2-live-001/failure-analysis.md).

PV2-04d.3 now adds an independent **Compare Tool v2 and evaluation v3**. It compares two independently filtered, revision-bound scopes in one deterministic call, aligns optional groups, distinguishes missing/null/true zero, preserves Decimal/unit/source evidence and leaves Compare v1 unchanged. PV2-04d.4 then executed the frozen one-round/four-case DeepSeek smoke: all four raw model Drafts passed Schema, Hard Invariants, Core Completion and the 85% quality gate after real deterministic Tool execution. The run used four calls, zero retries and USD 0.0048504 conservative peak-price cost. This is limited capability evidence—not repeated stability, customer-data, public API or production-release evidence—and all Agent flags remain off. The historical PV2-04d.2 FAIL remains unchanged. See [PV2-04d.3 design](docs/pv2-04d3-compare-tool-v2.md) and [PV2-04d.4 acceptance](eval/datasets/planner-v3/live-runs/pv2-04d4-live-001/acceptance-review.md).

PV2-04e now adds a **default-off trusted result-synthesis foundation** over the same Dataset Agent and Durable Runtime. It accepts only completed, authorization-valid, Receipt-hash-backed Tool Results; copies their numbers, units, parameter hashes and sources into additive calculation records; and deterministically produces an appropriate short answer, bar/line/table Chart Spec or structured report. A provider-independent interface currently uses only a Fake synthesizer. The independent validator rejects numeric/unit/source tampering, unsupported causality, sensitive paths and publication after authorization/lifecycle loss. Local acceptance passed 531 offline and 190 disposable PostgreSQL tests. No public route, production migration, customer data or paid model call was added. See [PV2-04e design, gate and limits](docs/pv2-04e-trusted-result-synthesis.md).

[US-07](docs/us07.md) updates this internal 04e path. Explicit short answers skip charts. If the complete chart would exceed the reference budget, the answer or report explains the omission and retains the calculations. The Workspace monthly brief still has its own delivery path.

PV2-04f adds an **independent, frozen end-to-end integration evaluation** rather than another product path. Its 15 cases compose local Session/Project/Dataset authorization, deterministic planning, validation, durable execution, Receipt evidence, trusted synthesis and Chart/Report validation. The suite covers two Dataset structures, duplicate requests, crash recovery, authorization/lifecycle races, wrong Planner intent and evidence tampering. It found and fixed one safe-error-boundary defect without accepting a tampered result or changing the Gate. Full regression passed 537 offline and 197 disposable PostgreSQL tests. New provider calls remain zero; DeepSeek PV2-04d.4 is historical reference only and all new synthesis remains Fake. See [PV2-04f evaluation and limits](docs/pv2-04f-integration-evaluation.md).

PV2-05a.4/05a.5 extend the default-off durable dynamic-planning prototype with two independent safety layers. The dynamic Worker renews only the current owner/fence during long Fake Planner or deterministic Tool work and stops publication after Lease loss. Migration 013 adds a durable Planner-call ledger that reserves immutable call identity and cumulative token/cost budget before transport, hash-validates completed structured Drafts, and requires explicit reconciliation for unknown outcomes. Integrated tests cover heartbeat/Checkpoint races, concurrent ownership, takeover, crash recovery, stale writes and budget preservation. No provider call, public route or production enablement was added; product release remains Hold. See [Worker heartbeat](docs/pv2-05a4-dynamic-worker-heartbeat.md) and [Planner-call persistence](docs/pv2-05a5-durable-planner-call-persistence.md).

## Start

PV2-05a.6 adds the **default-off Dynamic DeepSeek Planner Mock integration**: an immutable pre-Plan Execution Shell, initial/replan Ledger reservations, server compilation through the existing Validator, and the existing heartbeat Worker/Tool/Receipt/Checkpoint loop. The independent 22-case Mock Gate and 272 isolated PostgreSQL regressions passed with zero paid calls. This validates local protocol and recovery behavior, not live model quality or production readiness. See [design, evidence, limits and learning gate](docs/pv2-05a6-dynamic-deepseek-mock.md).

Start Docker Desktop. From the repository root, create a local `.env` with your own password:

```text
POSTGRES_USER=analytics
POSTGRES_DB=analytics
POSTGRES_PASSWORD=<your-local-password>
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
```

The existing local `.env` can be reused. Never commit it. Credentials initialize a new database volume; editing them does not change existing database credentials.

```sh
docker compose up -d --build --wait
```

The API waits for PostgreSQL to be healthy. Ensure port 8765 is not occupied by a separately running Uvicorn process.

## Verify

```sh
curl -i http://127.0.0.1:8765/health
curl -i http://127.0.0.1:8765/health/db
docker compose ps
```

Both requests should return HTTP 200:

- `/health`: `{"status":"ok"}`
- `/health/db`: `{"status":"ok","database":"connected","result":1}` (executes SELECT 1).

Database errors return HTTP 503. Both published ports bind to localhost only.

## Stop and restart

```sh
docker compose down
docker compose up -d --wait
```

The named database volume is preserved. Do not add `--volumes` unless intentionally deleting database data.

## Development

The API image installs pinned dependencies from requirements.txt and runs as a non-root user. The build includes backend code and the pinned RAG tokenizer assets; .env, evaluation evidence and the local virtual environment are excluded.

For optional host development, use Python 3.12 with analytics-agent-env and install requirements.txt there. Stop the Compose API first (`docker compose stop api`), then run `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765`. The host uses POSTGRES_HOST/PORT from .env; Compose overrides them with postgres:5432 inside the API container.

Documentation lives in docs/. RAG local integration, Phase 4 Tool Calling, and the bounded Phase 5 Planner/Durable Runtime foundations have completed their recorded local acceptance. Phase 5.8b connects the Workspace to the existing synthetic quarterly-sales runtime through an independent same-origin localhost Bridge. PV2-03a/b add local authentication and single-owner authorization; PV2-04a composes them in a default-off Product Facade, PV2-04b adds a synthetic-only local Dataset upload/preview harness, PV2-04c adds internal deterministic analysis tools, and PV2-04d reuses the self-built durable Agent for bounded Dataset tasks. No customer upload, arbitrary analysis API, generated full report, collaboration or public deployment is enabled. The database role is for isolated local development; production permissions remain a later milestone.

Current product planning starts at [Product Vision v2](docs/product-vision-v2.md), with [Product Roadmap v2](docs/product-roadmap-v2.md) and the [data lifecycle and project collaboration architecture draft](docs/project-data-architecture-v2.md). Historical phase results remain in [the original roadmap](docs/roadmap.md) and are not rewritten by the v2 plan.

## Phase 1: DeepSeek chat

Copy `.env.example` to `.env` only for a new setup. For an existing setup, preserve database credentials and add `DEEPSEEK_API_KEY` locally. Never share or commit its value. `LLM_MODEL` defaults to `deepseek-flash`; the legacy `DEEPSEEK_MODEL` remains a fallback.

```sh
docker compose up -d --build --wait
curl -X POST http://127.0.0.1:8765/chat -H 'Content-Type: application/json' -d '{"message":"Hello"}'
```

The response includes `answer`, `provider`, `model`, `usage`, `latency_ms` and `finish_reason`. Usage includes input/output/total tokens, cache hit/miss tokens and reasoning tokens when supplied by DeepSeek. Missing optional counters are null, not fabricated zeroes. Logs record usage metadata without prompts, answers or API keys. These logs are not a billing ledger or durable usage database.

This is a single-turn, non-streaming call to the official OpenAI-compatible `https://api.deepseek.com/chat/completions` endpoint. Thinking is disabled and output is limited to 512 tokens. Incomplete generation (including `finish_reason=length`) fails with 502 / `llm_invalid_output`. The default network timeout is 30 seconds per blocking operation; retry configuration is documented below. Input is limited to 8000 characters and blank messages return 422. Provider configuration/rate/balance errors return 503, other upstream failures 502, and timeouts 504, without upstream error details.

No new package is needed: the adapter uses Python's standard HTTP library. Business routes depend on an LLMProvider protocol, not DeepSeek HTTP details. Only DeepSeek is implemented.

Run offline tests from the activated project virtual environment:

```sh
python -m unittest discover -s tests -v
```

[DeepSeek Chat Completions documentation](https://api-docs.deepseek.com/api/create-chat-completion/)

### LLM error contract

Provider failures return `{"detail":{"code":"llm_rate_limited","message":"LLM provider rate limit reached"}}` (example).
This replaces the earlier string-valued provider `detail`. Request validation remains FastAPI HTTP 422.

| HTTP | Code | Meaning |
|---|---|---|
| 503 | llm_not_configured | Missing local API key |
| 503 | llm_authentication_failed / llm_access_denied | Upstream credential or access failure |
| 503 | llm_insufficient_balance | Upstream balance unavailable |
| 503 | llm_rate_limited | Upstream rate limit |
| 502 | llm_request_rejected | Upstream rejects request format/parameters |
| 502 | llm_upstream_error | Other upstream HTTP failure |
| 502 | llm_connection_failed | Connection failure or interrupted response |
| 502 | llm_invalid_response | Malformed upstream envelope or invalid/missing usage |
| 502 | llm_invalid_output | Invalid JSON/schema or incomplete generation; no repair/retry |
| 504 | llm_timeout | Direct or wrapped network timeout |

Messages are locally defined; upstream bodies and credentials are never returned. Retry behavior is documented below.
[DeepSeek error reference](https://api-docs.deepseek.com/quick_start/error_codes/)

### Timeout and retry

- `LLM_TIMEOUT_SECONDS`: per-blocking-operation network timeout, default 30, range (0,120]. This is not a hard end-to-end deadline.
- `LLM_MAX_RETRIES`: default 2 (3 attempts total), range 0–3.
- `LLM_BACKOFF_SECONDS`: default 1, range (0,5]. Delay is min(8, base * 2^retry_index) plus 0–25% jitter, at most 10 seconds per wait.
- Retry only upstream HTTP 429, 500, 502, 503 and 504. Authentication, access, balance, invalid request and malformed responses are not retried.
- Network timeouts and disconnects are not automatically retried because completion and charging may already have occurred. HTTP retries can also incur upstream usage; no exactly-once guarantee is claimed.
- Invalid retry configuration returns HTTP 503 / `llm_invalid_config` without exposing environment values. Restart/recreate the API after configuration changes.

### Usage, latency and estimated cost

Logs emit `llm_attempt` for each attempt and `llm_request` once at completion/failure. JSON records contain request_id, provider, model, input/output/total tokens, latency_ms, retry_count and status. Attempt latency excludes backoff; request latency includes attempts and waits. Request records summarize attempts and must not be summed with attempt records.

The response adds request_id, retry_count, estimated_cost (decimal string in USD), pricing_version, pricing_tier and cost_complete. Token counts and estimated_cost describe the successful attempt only. Failed attempts have unknown usage/cost (null), so any retried request has cost_complete=false. Missing cache counts or unknown model prices also produce null cost, never an invented zero.

Rates and peak/off-peak rules are maintained in `backend/config.py`, with source URL and snapshot version. Rates are USD per million tokens. Estimates use cache-hit input, cache-miss input and output counts; reasoning tokens are already part of output and are not charged twice. The rate tier is selected using the UTC start time of the successful attempt. Requests crossing a rate boundary may differ from provider billing. These are estimates for reported usage, not a billing ledger or guarantee of the final charged amount.

[Official price source](https://api-docs.deepseek.com/quick_start/pricing/)

### Model configuration and server-owned prompts

Runtime model, timeout/retry, generation and price settings remain centralized in `backend/config.py`. Prompt releases live in `backend/prompt_analytics_v1.py` and the server-owned registry; `backend/prompts.py` builds the active release.

Configuration precedence: process/Compose environment over local `.env`; `LLM_MODEL` over legacy `DEEPSEEK_MODEL` over the catalog default. Empty optional values use defaults. Unsupported provider/model or invalid limits return sanitized 503 / `llm_invalid_config`; no silent provider fallback occurs.

| Environment variable | Default |
|---|---|
| LLM_PROVIDER | deepseek |
| LLM_MODEL | deepseek-flash |
| LLM_TIMEOUT_SECONDS | 30 |
| LLM_MAX_RETRIES | 2 |
| LLM_BACKOFF_SECONDS | 1 |
| LLM_TEMPERATURE | 0.2 (finite, 0–2; explicitly sent) |
| LLM_MAX_OUTPUT_TOKENS | 512 (allowed 1–8192) |

`DEEPSEEK_API_KEY` remains a runtime secret. Thinking stays disabled. Compose forwards overrides while Python owns defaults; recreate the API after changing `.env`. `user_message` must contain 1–8000 characters and cannot be blank.

Phase 2.1–2.2 deliberately removes the earlier public system_message parameter. Requests containing it (including null) return 422. LLM_SYSTEM_MESSAGE is retired and ignored; remove it from local .env if present. Never overwrite existing database credentials or API keys when updating configuration.

```sh
curl -X POST http://127.0.0.1:8765/chat -H 'Content-Type: application/json' \
  -d '{"user_message":"What data do you need to explain a revenue decline?"}'
```

The server assembles the active immutable prompt release, including server-owned instructions and examples, followed by the real user message. Legacy message remains a supported alias for user_message. Unknown fields and ambiguous aliases are rejected. Model and retry settings remain server configuration.

See [prompt architecture](docs/prompt-architecture.md). JSON output is validated locally; two server-owned synthetic few-shot examples guide analytics responses. RAG is exposed separately through `/rag/chat`; Agent is not implemented.

## Phase 1 acceptance

Phase 1 is complete. See [acceptance results](docs/phase1-acceptance.md) for checks and limits. Token counts are validated as nonnegative integers with consistent totals/cache/reasoning counts; invalid usage fails safely with 502. Phase 2 is complete: analytics-v2 is published and active after three gate-v2 passes and Docker verification. analytics-v1 retains its historical 14/15 blocked result.

### Structured output (Phase 2.4)

`answer` is now an object with required `summary: string`, `facts: list[string]`, `interpretation: list[string]`, and `limitations: list[string]`. Clients expecting a string must adapt. DeepSeek JSON mode is enabled; the server strictly parses and validates before returning. Invalid output safely returns 502 without repair or retry. `/docs` shows the nested response schema. See [contract and enforcement limits](docs/output-contract.md).

### Few-shot examples (Phase 2.5)

Two provider-independent examples demonstrate fact/hypothesis separation and insufficient evidence. They precede the real user message and use synthetic data only. See [example design and tests](docs/few-shot-examples.md).

### Uncertainty check (Phase 2.6)

Six synthetic cases cover unsupported causes/premises, contradicted premises, supplied hypotheses, missing metrics and unavailable tools. Baseline 5/6; after a general prompt correction, final 6/6 in one run. See [rubrics, evidence and limitations](docs/uncertainty-evaluation.md).

### Prompt boundaries (Phase 2.7)

User/quoted instructions cannot acquire system authority; internal prompt disclosure and conflicting output requests are constrained in the server prompt. Six synthetic real-call checks: baseline 4/6, final 6/6 after a generic correction. This does not solve prompt injection. See [evidence and limitations](docs/injection-boundaries.md).

### Context efficiency (Phase 2.8)

Measured context components and compared a schema-whitespace candidate using both eval sets. Production prompt retained: minor input savings did not establish quality/stability or total-cost improvement. See [evidence and decision](docs/context-efficiency.md).

### Prompt versioning (Phase 2.9)

`analytics-v1` freezes the Phase 2.8 production prefix without content changes. The server-owned registry selects the active release. Responses, logs and new eval records include `prompt_version` and `prompt_sha256`; clients cannot select a version. See [publication and rollback](docs/prompt-versioning.md).

### Prompt regression (Phase 2.10)

The unified runner reuses uncertainty/injection cases and adds three positive cases. JSON validity is separate from semantic review; pending/error/fail blocks the release gate. See [run commands and recorded failure](docs/prompt-regression.md). analytics-v1 has not been retuned.

### Phase 2 integration (2.11)

Docker /chat, typed output, version metadata, logging, client boundaries and OpenAPI integration are verified. Integration passing does not clear the existing analytics-v1 semantic gate (14/15, blocked). See [integration checks](docs/phase2-integration.md).

### Phase 2.12 complete

analytics-v2 is published unchanged from the accepted candidate and is active. Three phase2-release-gate-v2 rounds passed; 87 offline tests and Docker smoke checks passed. See [final acceptance](docs/phase2-acceptance.md). Earlier failures and original gate verdicts are preserved. The Phase 3 RAG layer preserves these immutable Phase 2 artifacts.


## Phase 3: first local RAG acceptance

Phase 3.8–3.11 completed local acceptance on 2026-10-15; closeout tests rechecked on 2026-10-16. The single full v5 live regression returned 15/15 valid answers, no schema/grounding/citation/security failures and no core blockers. Quality was 95.56%; minor relevance limitations remain. The independent gate was fixed before that run (hard/core conditions plus a provisional 85% quality threshold). **Repeated-run stability is unverified**; no new paid regression was run for closeout.

- Prompt: `rag-grounded-v5`, SHA `d81ef6b9862fbac388a1a79c48898b68fac0fea1c307241a95f96c243581afb3`.
- Embedding: OpenAI `text-embedding-3-small`, 1536 dimensions. Retrieval uses exact cosine, Top-K 3 and no calibrated distance cutoff.
- Generation: DeepSeek Flash, temperature 0.2, thinking disabled, output reserve 512. Structured output and attribution are validated locally without repair.
- Tests: 174 offline and 31 isolated database tests. Recorded Docker smoke verified health/db/RAG HTTP 200, sources/version/SHA, token/cost logging and client override rejection.
- Historical v1–v4 prompts, SHAs, failed verdicts and frozen evaluation evidence remain intact. Later Phase 4 tool modules do not modify these RAG artifacts.

### Local startup and access scope

Base `docker compose up -d --build --wait` leaves RAG disabled (HTTP 503). To use the accepted local RAG release:

```sh
docker compose -f compose.yaml -f compose.rag-local.yaml up -d --build --wait
```

Keep `OPENAI_API_KEY` and `DEEPSEEK_API_KEY` only in local `.env`. The embedding model/dimensions must match the existing document profile. On a fresh database, run the versioned migrations from the project virtual environment before using RAG:

```sh
python -m scripts.migrate
```

The local override pins a passing release receipt and binds the existing service to `127.0.0.1:8765`. Its server-owned tenant is `local-rag` and document allowlist is **empty by default**. Configure `RAG_TENANT_ID` and `RAG_ALLOWED_DOCUMENT_IDS` in the operator-controlled Compose override for approved, ingested/embedded documents. The endpoint cannot ingest files or grant itself document access. This is not a multiuser authentication/authorization deployment.

POST `/rag/chat` accepts only `{"query":"..."}`. It returns the separate `rag-response-v1` contract: structured answer, citations, source metadata, generation usage/version/cost, token budget and context SHA. An empty authorized corpus yields no retrieved evidence, rather than unrestricted access. Generation still incurs API usage; run live requests deliberately. `/docs` documents both endpoints. For host RAG development, use `backend.rag_app:app`; the original `backend.main:app` remains the unchanged chat entrypoint.

### Non-paid verification and evidence

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s tests/db -v
```

Database tests require local PostgreSQL and create/drop only uniquely named temporary databases. These commands do not call paid embedding/generation APIs. Live regression runners require separate deliberate execution and must not be used as routine tests.

See [Phase 3 roadmap](docs/phase3-roadmap.md), [final local acceptance](docs/phase3-final-acceptance.md), [Docker smoke evidence](docs/phase3-local-acceptance.json), and [gate result](eval/rag/v5-release-gate-result.json). Full raw/reviewed v5 evidence is under `eval/rag/`; private rejected-response diagnostics, backups, credentials and caches are excluded from Git.

## Phase 4: internal Tool Calling — local acceptance complete

Phase 4.1 defines strict Pydantic call/result contracts, a server-owned tool registry and authorization policy, and a fail-closed executor with safe metadata logs. The first registered tool, `get_sales_summary`, calculates totals, order count and average order value from fixed synthetic data using exact decimal arithmetic. Phase 4.2 keeps that tool and adds `get_postgres_sales_summary`, backed by versioned synthetic rows in `analytics.sales_orders`, a fixed parameterized query and an explicit read-only transaction. Database AOV is `null` when no orders match and `"0.00"` only when matched orders have a zero average. Phase 4.3 adds strict provider decision/orchestration result contracts and a deterministic flow capped at one tool execution and two Provider turns. Phase 4.4 implements the official DeepSeek `tool_calls`/`tool_call_id` exchange, safe usage/cost telemetry and a default-off internal runtime. Tool output is returned only in an explicit untrusted-data envelope.



Phase 4.5 preserves three evaluator generations and every historical verdict. The original v1 live run exposed evaluator false positives. Evaluator v2 separated authorization from source policy and corrected numeric classification; evaluator v3 added strict but Markdown-tolerant business-metric grounding. A first v3 live run produced 7/9 per round because Docker/PostgreSQL was unavailable; that Gate FAIL remains immutable. After infrastructure recovery, a runtime guard checked the Agent-side database and real PostgreSQL tool before every PostgreSQL-dependent provider interaction. The independent guarded recovery ran the unchanged frozen v3 Suite, Evaluator, Gate, Prompt and DeepSeek configuration three times: **27/27 cases PASS, Gate PASS**, with 12/12 database guards healthy, zero retries and estimated cost USD 0.003135582. Final non-paid verification passed 285 offline and 44 database tests.

This is local engineering acceptance. There is no public Tool API, arbitrary SQL/code execution or open-ended agent loop. `TOOL_CALLING_ENABLED=false` by default, and no existing route loads the tool runtime. Calls are possible only from trusted application code using the `analytics-copilot` principal. Production work still needs real identity/RBAC, a least-privilege database role, durable audit/usage storage, secret-manager integration, availability monitoring, deployment controls and human approval policy for consequential tools. The current synthetic dataset, provisional quality threshold and three local live rounds do not establish production reliability.

Apply migrations and seed the local synthetic table explicitly with `python -m scripts.migrate` and `python -m scripts.seed_sales`. See the [Tool Calling architecture](docs/phase4-tool-calling.md), [PostgreSQL tool design](docs/phase4-postgres-tools.md), [orchestration design](docs/phase4-orchestration.md), [DeepSeek adapter](docs/phase4-deepseek-tool-calling.md), [Phase 4.5 evaluation design](docs/phase4-tool-calling-evaluation.md), [historical v3 FAIL](docs/phase4-tool-calling-live-v3-acceptance.md), and [final guarded recovery acceptance](docs/phase4-tool-calling-live-v3-recovery-acceptance.md).

## Phase 5.1: bounded multi-step planning foundation

Phase 5.1 adds an internal, provider-independent planning package with strict plans, ordered step dependencies, validated state snapshots and server-owned step/tool/timeout/budget limits. Its deterministic demonstration loads Q1 and Q2 through the existing authorized PostgreSQL tool, verifies a comparable source scope, then calculates absolute and percentage change in Python with `Decimal`. The runtime and `MULTI_STEP_PLANNING_ENABLED` flag default to off, and no public planning endpoint exists. Existing single-tool orchestration, `/chat` and `/rag/chat` are unchanged.

The current Fake Provider and PostgreSQL verification do not call a paid model. Local acceptance passed 297 offline and 46 isolated database tests. Planning state is in memory, timeout enforcement is cooperative at step boundaries, and production identity, durable checkpoints, resumability, cancellation and human approval remain future work. See the [Phase 5.1 design](docs/phase5-bounded-planning.md).

Phase 5.2 adds deterministic plan dependency, cycle, order and task-binding validation plus guarded step/agent state transitions. Tool exceptions and malformed tool results fail closed. Checkpoint persistence, task recovery and idempotency are specified in [the Phase 5.2 design](docs/phase5-plan-validation-and-recovery.md), but no production schema or resume runtime is created in this phase.

Phase 5.3 adds an isolated PostgreSQL checkpoint prototype with persistent execution/checkpoint/receipt contracts, short leases, state-version compare-and-swap, scoped idempotency and deterministic crash simulation. Durable completed steps resume without replay; unknown in-flight outcomes stop in `reconciling` and are never blindly retried. Its SQL fixture is test-only, with no production migration, public endpoint or live planner. Acceptance passed 322 offline and 57 isolated database tests without paid API calls. See [the Phase 5.3 design](docs/phase5-checkpoint-persistence.md).

Phase 5.4a adds a provider-independent structured planner boundary using a server-owned versioned prompt and strict Plan JSON schema. Fake transports prove that generated plans still pass request matching, Plan Validation, Registry authorization, execution budgets and guarded state transitions. `LLM_PLANNER_ENABLED` and `MULTI_STEP_PLANNING_ENABLED` both default to false; no public route or live LLM adapter is added. Local verification passed 330 offline and 59 isolated database tests without paid API calls. See [the controlled planner design](docs/phase5-controlled-planner.md).

Phase 5.4b adds a default-off DeepSeek JSON planner transport, a frozen ten-case Planner evaluation suite/rubric/release gate, deterministic Fake/Mock end-to-end controls and a fail-closed cost/call guard. All ten deterministic cases pass, while the release gate remains `BLOCKED` until three separately authorized live rounds exist. The non-paid preflight is `READY`; it verifies frozen identities, database/tool health, disabled flags, absent public routes, secret presence without disclosure, budget reserve and no-overwrite evidence storage. Verification passed 345 offline and 59 isolated database tests. No real provider call was made and no Planner API was exposed. See [the Phase 5.4 design and preflight](docs/phase5-controlled-planner.md).

Phase 5.4c completed the preregistered three-round live acceptance without changing the frozen suite, gate, prompt or schema. All nine plans passed schema, authorization, execution and task-completion checks; all three rounds scored 100%, and the final frozen gate is PASS. The run used 10,993 tokens, 14,299 ms provider latency and an estimated USD 0.0057585, below the USD 0.02 cap, with zero retries. Final verification passed 352 offline and 59 isolated database tests. Planner flags returned to false and no public route was added. See [the Phase 5.4c acceptance](docs/phase5-planner-live-acceptance.md).

Phase 5.5a connects the controlled structured Planner to the existing Phase 5.3 durable execution prototype. A validated generated Plan is persisted once using scoped HMAC idempotency; workers then reuse the existing Checkpoint Store, Lease, state-version CAS, Step Receipts and crash-recovery simulator one step at a time. Completed receipts prevent replay after recovery, expired leases allow controlled takeover, and unknown operation outcomes enter `reconciling` without retry. The capability and schema remain test-isolated and default-off, with no public route or paid provider call. Verification passed 357 offline and 64 isolated database tests. See [the durable Planner design](docs/phase5-durable-planner.md).


Phase 5.5b adds the versioned private `agent_runtime` persistence migration and extends the existing store with lease heartbeats, strict state-version CAS, execution/checkpoint/receipt consistency audits, restart-safe request deduplication and explicit reconciliation records for unknown external outcomes. Disposable-database tests cover migration permissions, concurrent ownership, expiry takeover, restart/replay behavior and a simulated non-idempotent external effect. This does not claim exactly-once external execution: ambiguous results remain stopped until the external system is verified. Full verification passed 357 offline and 70 isolated database tests. The feature remains default-off, no public route or paid call was added, and the migration was not applied to the existing application database. See [the Phase 5.5b persistence design](docs/phase5-persistence-foundation.md).


Phase 5.5c adds server-owned lease sessions, heartbeat fencing, expiry takeover and evidence-bound reconciliation. An expired or stale worker cannot extend its lease or write a checkpoint; takeover of an in-flight receipt stops in reconciliation instead of replaying the tool. Authorized reconciliation validates confirmed output through the existing Tool Registry, then atomically updates the Receipt, Checkpoint, Execution and a private evidence-digest event. Verification passed 361 offline and 75 isolated database tests. This remains default-off, uses no public endpoint or paid LLM, and does not claim exactly-once external effects. See [the Phase 5.5c design](docs/phase5-worker-reconciliation.md).


Phase 5.5d adds the default-off timed-heartbeat Worker Runtime. It acquires the existing durable lease, records a started Receipt, runs the server-owned operation while renewing the lease, revalidates owner/expiry/CAS before committing, and uses the existing reconciliation flow for unknown outcomes. Tests cover long tasks, concurrent workers, heartbeat database failure, stale writes, process restart, post-checkpoint recovery and operation timeout. Verification passed 365 offline and 81 isolated database tests. No public API, paid LLM call or existing-database migration was added. See [the Worker Runtime design](docs/phase5-durable-worker-runtime.md).

Phase 5.5e composes the validated Planner, timed Worker Runtime, authorized Tool Executor and PostgreSQL Checkpoint/Receipt/Reconciliation store into one internal durable-agent flow. A Fake Planner drives the real read-only PostgreSQL sales tool and local Decimal calculation in disposable databases. End-to-end tests cover normal completion with automatic heartbeats, concurrent-worker exclusion, idempotent submission and completed replay, post-checkpoint crash recovery, stale-worker fencing, unknown-result reconciliation and pre-persistence Plan rejection. Verification passed 368 offline and 87 isolated database tests. `DURABLE_AGENT_RUNTIME_ENABLED` remains false, no public route or paid call was added, and the existing application database was not migrated. See [the Phase 5.5e integration design](docs/phase5-durable-agent-integration.md).

Phase 5.6 connects the already verified DeepSeek structured Planner protocol to the durable Agent composition without adding another planning or execution path. Mock HTTP exercises the real `DeepSeekStructuredPlannerTransport`, frozen server-owned Planner prompt/schema and cost guard; accepted Plans then pass the existing validator, authorized PostgreSQL Tool Executor, timed Worker and Checkpoint/Receipt store. Tests prove authorization and step-limit rejection before persistence, provider-budget stop before HTTP, exact Q1/Q2 results, duplicate-request deduplication and restart after a committed Checkpoint without Planner regeneration or tool replay. Verification passed 372 offline and 89 isolated database tests. All existing feature flags remain false, no public endpoint or paid call was added, and only disposable databases received migrations. See [the Phase 5.6 integration report](docs/phase5-final-integration.md).

Phase 5.6b completed the separately frozen durable live-acceptance suite. Three synthetic quarter/region comparisons ran twice through the existing DeepSeek Planner → strict validation → durable Worker → PostgreSQL Tool → Checkpoint/Receipt → final Decimal result chain. Both rounds passed all hard invariants, had zero core blockers and scored 100% quality. Six calls used 7,364 tokens, 11,672 ms provider latency and estimated USD 0.0038814 with zero retries under the USD 0.02 cap. The original evidence preserves Plans, results and in-run consistency verdicts; a separately labelled zero-paid replay preserves detailed Tool/Checkpoint/Receipt traces because the original disposable databases were dropped. All feature flags remain false and no route exposes this flow. See [the plan](docs/phase5-durable-live-acceptance-plan.md) and [final acceptance](docs/phase5-durable-live-acceptance.md).

Phase 5.7a adds a separate, default-off internal Agent API foundation. It accepts only the existing quarterly-sales task, requires explicit task fields plus an idempotency header, authenticates through a fixed server-owned internal scope and exposes submission/status contracts without exposing prompts, models, tools, SQL or execution controls. The adapter reuses the validated durable Agent and PostgreSQL Checkpoint store; it does not create another Planner, Tool executor or state machine. The normal `/chat` and `/rag/chat` applications do not include these routes, and the independent Agent app has no real runtime composition by default. Fake/Mock and disposable-database tests make no paid API calls. See [the Phase 5.7a design](docs/phase5-agent-api-foundation.md).

Phase 5.7b adds a separate localhost-only integration profile that remains disabled by default. When both local/API guards and a server-held key are explicitly configured, it creates a disposable PostgreSQL database, reuses the existing Fake Planner → validation → durable Worker → authorized PostgreSQL Tool → Checkpoint/Receipt chain, and serves submit plus status/result reads. Loopback is checked from the ASGI peer rather than forwarding headers; concurrent duplicate submissions are serialized and idempotent. It is not in Compose or the existing chat apps and makes no paid call. Verification passed 395 offline and 96 isolated database tests plus a real localhost Uvicorn submit/read/cleanup smoke. See [the local HTTP integration design](docs/phase5-local-agent-http.md).

Phase 5.7c separates task submission from execution using the existing PostgreSQL execution records as a minimal persistent queue. The HTTP controller persists and returns `queued`; a default-off `PersistentAgentQueueWorker` atomically claims the oldest runnable scoped task with `FOR UPDATE SKIP LOCKED`, then uses the existing Lease, Heartbeat, CAS, Checkpoint, Receipt, idempotency and recovery path. Tests cover independent polling, real status/result reads, concurrent claims, duplicate requests, pre-step and post-start crashes, timeout and fail-closed reconciliation. Verification passed 399 offline and 103 isolated database tests. No migration, dependency, paid call or public route was added. See [the queue design](docs/phase5-persistent-agent-queue.md).

Phase 5.7d adds a default-off bounded Worker supervisor around that same queue/runtime. It limits concurrent Workers, stops new claims before graceful shutdown, retains the database on shutdown timeout, atomically rejects excess per-scope active work while preserving idempotent repeats, and reports body-free lifecycle plus queue counters. Disposable PostgreSQL tests verify atomic backpressure, safe concurrent claiming, backlog preservation/restart and reconciliation without Tool replay. Verification passed 404 offline and 106 isolated database tests. Frozen Planner/evaluation artifacts remain unchanged; no paid call, migration, public deployment or new dependency was added. See [the Worker lifecycle design](docs/phase5-worker-supervisor.md).

Phase 5.7e adds the first minimal local product path for the supported synthetic quarterly-sales task. A loopback-only page calls the existing authenticated Agent API; new idempotent tasks use the official DeepSeek structured Planner adapter, persist to the existing queue, run on the bounded independent Worker and return the strict Decimal comparison with PostgreSQL relation/dataset provenance. The feature requires every existing server guard plus `LOCAL_AGENT_PRODUCT_ENABLED` and remains absent from Compose. Verification passed 409 offline and 108 isolated database tests using Mock HTTP and disposable PostgreSQL only, so no paid call was made. This does not support arbitrary questions or combine RAG with the sales task. See [the local product design](docs/phase5-local-agent-product.md).

## Phase 5.8a: bilingual Workspace frontend refinement

Phase 5.8a adds the independent `frontend/workspace/` Demo: responsive Login/Register, a seven-entry bilingual Workspace shell, shared design tokens, keyboard-accessible password visibility, and explicit no-authentication/no-real-credentials boundaries. The approved text brand is `Analytics Copilot` / `数据分析助手`. Frontend checks cover EN/中文 at 1440, 768 and 390 pixels, navigation reachability, layout/overflow, accessibility and one Demo entry. Phase 5.8b now connects only the fixed synthetic quarterly-sales flow through a separately guarded Bridge; planned pages and broader product capabilities remain unavailable.

Figma v5 remains the visual reference, but native Auth synchronization is still **Pending** because the editing quota was unavailable; HTML screenshots are not represented as native Figma completion. See the [Workspace visual QA](docs/phase5-8a-workspace-visual-qa.md), [final alignment](docs/phase5-8a-final-figma-alignment.md), [Auth acceptance](docs/phase5-8a-auth-refinement-acceptance.md), and [v4.1/v5 frontend handoff](docs/workspace-v41-frontend.md).

## Phase 5.8b: safe Workspace Fake/Mock Agent integration

Phase 5.8b adds `backend.workspace_bridge_app:app`, an independent default-off local profile that serves the existing Workspace and same-origin task routes. It accepts only the strict quarterly-sales request and idempotency header, keeps the internal Agent key and scope on the server, and reuses the existing Fake Planner, queue/Worker, Checkpoint/Receipt, Lease/CAS and read-only PostgreSQL sales Tool. The Bridge validates the actual loopback peer, loopback `Host`, exact same-origin write `Origin` and Fetch Metadata; the Workspace CSP permits connections only to itself. It is absent from Compose and the normal `/chat` and `/rag/chat` apps.

The browser prevents duplicate submits, preserves the exact request/idempotency key before POST, safely resumes an unknown response or known task after refresh, ignores stale state versions, stops bounded polling at terminal state or safety limit, retains the last trusted state on network loss and renders only validated result/source fields. Tasks shows only the current browser-session task because no authorized list endpoint exists. Visualizations explicitly identifies the short verified comparison and does not claim a full report.

Final local verification passed **414 offline tests**, **110 isolated database tests**, **14 frontend unit tests**, browser/i18n/responsive/accessibility/auth/visual suites and a real Chrome → localhost Bridge → disposable PostgreSQL smoke. The smoke reached 3/3 steps, exposed `analytics.sales_orders` and `synthetic-sales-db-v1`, sent no internal key, created no task on locale switch and removed its disposable database at shutdown. All related flags remain false in `.env.example`; no paid model or Figma call was used. See the [Phase 5.8b design and acceptance](docs/phase5-8b-workspace-agent-integration.md).

PV2-05a.7：默认关闭的 Dynamic DeepSeek 网络 Adapter 已完成 Mock 端到端验收，复用现有 Runtime、Ledger 和冻结 Prompt；独立 Gate 29/29 PASS，真实付费调用为 0。受控 live 入口要求单独授权、费率预检与 synthetic harness；Mock 不等于真实模型能力，生产仍 Hold。详见 [PV2-05a.7](docs/pv2-05a7-dynamic-deepseek-adapter.md)。

PV2-05a.7 最终提交状态：**BLOCKED / 未提交**。全量数据库回归出现既有 Worker 终态交接竞态，新增候选尚未可靠消除此窗口；独立 Mock Gate PASS 不覆盖该失败。详见 [阻断审查](docs/pv2-05a7-final-review-blocker.md)。

2026-12-12 · PV2-05a.7 最终本地验收 **PASS**：verified-terminal Worker 在续租失败后及最终返回时核验 Execution/Checkpoint/Receipt/fencing，兼容入口已委托给同一实现；旧失败及候选源码按 SHA 归档，未重判历史。588/588 offline、348/348 隔离 PostgreSQL、38/38 Adapter Gate 通过。默认关闭、付费调用为 0；真实 Smoke 仍待独立授权与预检。详见 [最终修复与验收](docs/pv2-05a7-verified-terminal-acceptance.md)。

2026-12-16 · [动态租约复验](docs/discovery-v1.md) 隔离库 468/468。[自主洞察离线评估](docs/discovery-transfer.md)保留失败，未进行真实模型试验，生产关闭。

[Discovery 持久化检查点](docs/discovery-durable.md)仅供本地合成验证，支持已完成模拟决定复用、未知调用停止和授权重读。未开放真实模型或生产入口。

[EAC-REVIEW-01](docs/review-fencing.md) 完成终态交接与事务内过期修复，含新增项隔离 PostgreSQL 全套 484/484，离线 659/659。

[双指标可信解释](docs/discovery-pairs.md) 在授权重读后生成带来源的中文事实与后续检查建议。离线脚本基线 48/72，另两种策略各 72/72；真实模型与人工盲测仍待验证。

[反向趋势查询](docs/contrast-v1.md)支持受限词汇澄清、限定范围内无匹配判断及多解验证，仅离线合成。

[直接控制器续约](docs/review-fencing.md)复用原有过期、令牌和版本检查，保留历史故障记录。

[Discovery Journal v2](docs/discovery-durable.md) 使用独立 PostgreSQL 聚合回执和仅追加的未知状态裁决。合成子进程中断验证不涉及真实模型或生产配置。

[业务语义与自主调查](docs/intent-v1.md)支持受限事件总量、条件比例与完整月比较。按数据决定停止还是继续查分组，结果带引用。仅限本地合成验证。

本地交互使用 [InvestigationDialogue](docs/intent-v1.md#澄清后继续调查) 的 start 与 reply，未知限定词要求重述，澄清后重新核对权限。可用 analytics-agent-env/bin/python -m scripts.replay_intent 只读重放冻结结果，无需私有答案。

[口径方向与改口](docs/semantic-roles.md) 使用 InvestigationDialogue.start 发起完整新问题，reply 只接受给定选项。反向和含混比例要求重述。执行 analytics-agent-env/bin/python -B -m scripts.roles_eval replay 可离线核对两组新版对话。

运行 analytics-agent-env/bin/python -B -m scripts.roles_review 可生成[本地人评材料](docs/semantic-roles.md#独立人评材料)。仅第一个路径供评审，映射单独保管。

[时间比较](docs/time-comparison.md) 按提问方向先回答是非和差额，再给时间线及引用。比例差用百分点。analytics-agent-env/bin/python -B -m scripts.time_eval replay 可在本地复核新分母。

运行 analytics-agent-env/bin/python -B -m scripts.time_review 可另行生成时间比较匿名评审材料。第一个路径为问题和回答，第二个为独立保管的映射。

[多轮调查](docs/business-trail.md) 支持在同一个 InvestigationDialogue 实例用 start 继续提问、换时间或分母、追问原因。待选澄清仍使用 reply 和原票据。仅限合成验证。

运行 analytics-agent-env/bin/python -B -m scripts.trail_eval replay 复核首轮和修复后的旧分母，scripts.trail_next replay 复核补充组。scripts.trail_review 生成匿名人评材料，第二个路径保存映射。首轮门槛仍 HOLD。

[多轮比较参照](docs/reference-v5.md) 支持在同一会话继续“为什么高”“反过来呢”“按时间顺序看呢”“哪个组贡献最大”。离线复核使用 analytics-agent-env/bin/python -B -m scripts.reference_eval replay reference 或 replay contribution。

-B -m scripts.reference_review 可生成两套匿名业务评审材料，每套第二个路径是独立保管的本地映射。

[SEM-06 跨域决策调查](docs/decision-v6.md) 已预注册，固定全表和按需调查采用同一套事实判据。

[Discovery 租约回归](docs/discovery-durable.md) 补充受控时钟、真实接管与只读重放检查。

[SEM-06 七轮决策调查与验收](docs/decision-v6-results.md) 可用 `analytics-agent-env/bin/python -B -m scripts.demo_decision` 演示。使用同一解释器执行 -B -m scripts.decision_eval replay 重放冻结结果，-B -m scripts.decision_review 生成本机盲评材料，第二个路径为单独保管的映射。

[SEM-07 追问评估](docs/targets-v7.md) 已冻结跨域抽样规则、证据判据和错误分母。

[SEM-07 追问演示与首轮 HOLD](docs/targets-v7-results.md) 涵盖算术距离、次数、可行性和收益边界。

[SEM-07 修复与新样本结果](docs/targets-v7-results.md) 使用 -B -m scripts.targets_eval replay 复核历史 HOLD，-B -m scripts.targets_next replay 复核修复与补充集，-B -m scripts.targets_review next 生成两套独立评审材料。

[SEM-08 资源调查预注册](docs/resources-v8.md) 单列算术决策、澄清和未测用户价值。

[SEM-08 共享资源调查与验收](docs/resources-v8-results.md) 使用 `analytics-agent-env/bin/python -B -m scripts.demo_decision` 演示。-B -m scripts.resources_eval replay 复放两臂，-B -m scripts.resources_review 生成盲评材料及另存的映射。

[SEM-09 合成换算对照](docs/conversion-v9.md) 先冻结来源、组合解、时间与次数边界。

[SEM-09 工时换算与双上限演示](docs/conversion-v9-results.md) 运行 `analytics-agent-env/bin/python -B -m scripts.demo_conversion`。同一解释器使用 -B -m scripts.conversion_eval replay 复核结果，-B -m scripts.conversion_review 生成盲评材料和单独的映射。

[SEM-10 逆向规划预注册](docs/inverse-v10.md) 以独立的前向搜索核验最小增量。

[SEM-10 逆向规划与瓶颈解释](docs/inverse-v10-results.md) 运行 `analytics-agent-env/bin/python -B -m scripts.demo_conversion` 查看 119 分钟的追问。同一解释器使用 `-B -m scripts.inverse_eval replay` 复核预测，`-B -m scripts.inverse_review` 生成本地盲评材料。

[SEM-11 预注册](docs/frontier-v11.md) 用二维正向网格核验多约束最小方案。

[SEM-11 联合上限与方案取舍](docs/frontier-v11-results.md) 运行 `analytics-agent-env/bin/python -B -m scripts.demo_frontier` 演示七轮调查。使用同一解释器运行 `-B -m scripts.frontier_eval replay` 核对三臂，`-B -m scripts.frontier_review` 生成独立盲评包。

[SEM-12 方案核验预注册](docs/proposal-v12.md) 独立验证候选、追加量和最小补救。

[SEM-12 候选核验与最小补救](docs/proposal-v12-results.md) 运行 `analytics-agent-env/bin/python -B -m scripts.demo_frontier` 查看十轮演示。使用同一解释器运行 `-B -m scripts.proposal_eval replay` 核对三臂，`-B -m scripts.proposal_review` 生成盲评包。

[SEM-13 预注册](docs/sensitivity-v13.md) 以候选为参照核对敏感性、边界与最坏情景。

[SEM-13 敏感性与稳健性](docs/sensitivity-v13-results.md) 运行 `analytics-agent-env/bin/python -B -m scripts.demo_frontier` 查看 13 轮演示。使用同一解释器运行 `-B -m scripts.sensitivity_eval replay` 复核三臂，`-B -m scripts.sensitivity_review` 生成盲评包。

[SEM-14 预注册](docs/joint-v14.md) 以独立开关组合核验多项变化下的翻转条件与简答。

[SEM-14 联合情景与简答](docs/joint-v14-results.md) 支持同时调整用时、共享与逐组工时上限，并按需复核最稳组合。运行 `analytics-agent-env/bin/python -B -m scripts.demo_frontier` 查看 18 轮演示。用同一解释器执行 `-B -m scripts.joint_eval replay` 复核三臂，`-B -m scripts.joint_review` 生成盲评包。

[SEM-15 口语与澄清恢复](docs/spoken-v15-results.md) 的 25 轮演示可通过 `analytics-agent-env/bin/python -B -m scripts.demo_frontier` 复现。最后七轮演示成数、耗时与效率、取消和回查。使用同一解释器执行 `-B -m scripts.spoken_eval replay` 或 `-B -m scripts.spoken_review` 核对历史输出或生成盲评材料。

### Local monthly sales brief · off by default

For synthetic data only, see the [monthly brief walkthrough and acceptance record](docs/monthly-brief.md). Run `analytics-agent-env/bin/python -B -m scripts.demo_monthly_brief --serve-synthetic` against an isolated loopback test PostgreSQL instance. Register locally, open the [Workspace revision panel](docs/workspace-revisions.md) from Overview and upload one of the generated files. Ask “销售额环比” or select the limited scope for a broader question. This path uses the project queue, checks both receipts and reopens the latest task. Whole-period anomaly detection, regional follow-ups, live models and production release remain on hold.

### 本机故障演练

[EN-02 双入口复核、恢复与上传错误](docs/reliability.md) 记录一次性合成实例的执行命令、证据和已知限制。新保护随新版保留区服务启用，已有 UAT 实例未重启。

[EN-02 W1 复验](docs/wake-review.md) 补充恢复耗时、超时清屏验证及请求内连接隔离。独立首错和真人签收分别跟踪。
