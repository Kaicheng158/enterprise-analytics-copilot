# Workspace UAT · Navigation and language

## English input checkpoint

N1 routes English and Chinese requests through the same signed monthly and regional plans. The interface language never replaces the question in the idempotency or confirmation binding. The API supplies both month labels for confirmation and a bounded reason for regional refusals. Clients can render those fields without translating the dataset or parsing a server sentence.

- Direct example — “How did sales change month over month?”
- Confirmation example — “Show the sales trend for all months.”
- Follow-up example — “Which region dragged down sales?”
- Exclusions, profit, unsupported dates and causal requests remain outside scope. This is a bounded grammar, with no claim of general English understanding.

The new English tests were initially 1/4. After implementation, `analytics-agent-env/bin/python -B -m unittest tests.test_workspace_english tests.test_regional tests.test_monthly_brief` passed 22/22. The isolated regional database gate passed 16/16 and offline discovery passed 960/960. The browser gate is separate.

## 首次 UAT · 本机体验

[预冻结判据](uat-navigation-gate.md) · [合成证据](../eval/evidence/uat-navigation/summary.json)。基线 43660d6，冻结 cce3cfa，英文业务输入 9d8d545。仅真实登录的月报 Workspace 使用新导航，普通样例模式和用于旧门槛的独立上传测试页保留各自入口，不作为本次双语交付页面。

```sh
analytics-agent-env/bin/python -B -m scripts.region_demo --serve-synthetic
```

用终端显示的新样例文件，在 [8796 登录页](http://127.0.0.1:8796/#login) 创建一次性本机账号。仅限合成数据，不用真实客户文件或密码。本实例有专用 Cookie 名称、新临时文件和新临时数据库，正常退出后清理本次体验数据。无需另开 Worker。旧实例与此次 UAT 账号不通用。

| 入口 | 用途 |
| --- | --- |
| Overview | 打开资料库。已选版本时显示文件、版本和继续分析入口。 |
| Data Library | 创建或选择项目，校验并上传 CSV/XLSX，核对脱敏预览和版本。选择 Analyze this version。 |
| Analysis & Chat | 查看项目、数据集、文件及版本。可问 “How did sales change month over month?”，再问 “Which region dragged down sales?”。无数据时引导至资料库。 |
| Settings | Language 在 English 与简体中文之间切换，保存到本浏览器。Account 显示已登录账号并可退出。旧 #account 直接定位账号，#source 和 #preview 进入资料库，#report 进入分析页。 |

新浏览器默认英文，后续登录页沿用已选语言。浏览器禁用存储时不能保证偏好持久化。统一导航用于桌面、窄屏抽屉和底栏。真实控件保留文件选择器原生键盘及辅助技术语义，文字与文件名另行显示。操作系统弹出的文件选择窗口服从操作系统语言。界面切换不翻译工作表、列名、文件、地区、项目、输入或已存数据；原稿仅在当前会话保留，刷新后恢复授权版本和已提交任务，不承诺恢复尚未提交的草稿。

## 复验命令

在仓库根目录运行，使用 Chrome 与回环 PostgreSQL 测试配置。验收前先退出占用 **8796** 的本轮临时实例，或在体验前验收。脚本只负责自己的新实例。8797 专用于原 52 路径中的浏览器部分，原有直接 ASGI 调用不连接体验端口。

```sh
d=$(mktemp -d)
analytics-agent-env/bin/python -B -m scripts.verify_navigation "$d/navigation.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_workspace_revisions "$d/workspace.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_regions chrome "$d/regions.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_regions db "$d/regions-db.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_monthly_brief --seed-file eval/evidence/monthly-brief-v1/synthetic-seed.txt --out "$d/monthly.jsonl"
analytics-agent-env/bin/python -B -m unittest discover -s tests
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m unittest tests.db.test_monthly_brief tests.db.test_product_dataset_upload tests.db.test_product_facade tests.db.test_project_authorization
```

## 失败与核验方法

- 旧前端测试首轮 21/22，原断言要求主导航包含 My Account。按用户指定的新四项和顺序更新，增加旧链接兼容、设置页选择器与跨模块安全检查。独立上传页开发探针曾漏传评分器所需计时字段，触发 KeyError，未当成正式门槛结果。
- N1 首轮 **22/32 HOLD**。英文桌面 2/8，英文窄屏 8/8，中文桌面和窄屏各 6/8。资料库启动时，编辑数据集名称递增了版本选择序号，项目列表响应因序号过时被丢弃。Chrome 暂停项目列表响应，在名称编辑后再放行，修复前稳定卡在第 3 项。修复后仅在项目和上传控件已就绪时清除原修订；后两轮四组都加入该受控延迟。
- 中文两组切回英文后报残留。XLSX 源文件中工作表名为“合成数据”。首版扫描器漏识别这项用户数据。保留首轮判分，后续必须先精确匹配整条英文引用（文件名、版本、原工作表名及英文行号说明），然后仅排除该引用，未对其余文字做全局豁免。仍检查可见文本、输入提示、控件标题和辅助标签。没有用翻译后的名称代替数据。
- 修复后 32/32，四条旅程单调计时合计 182.316 秒。截图发现英文提问示例在窄屏被截断，调整示例字体，不改变输入文字大小。最终复验 **32/32**，合计 119.209 秒，最长 30.662 秒。截图仅在本机检查。每组到确认前只提交两个被拒绝或要求确认的问题，确认新增一笔月报提交，追问新增一笔地区提交。切换与刷新无额外提交和恢复请求，最终数据库两任务、两绑定、两聚合、四成功回执。按旅程计时，包含建库、Chrome 和清理，不能据此推断真实用户节时。
- 最终离线 960/960，前端 22/22，月报边界及权限相关库回归 29/29。导航初版原月报 52/52，旧 Workspace 16/16。后续按相同分母重跑，原中文浏览器断言通过设置选择中文并显式切换资料库和分析页。无 TTL、授权、算术或计时上限改动。

## 最终旧门槛复验

| 组 | 通过 | 说明 |
| --- | --- | --- |
| 月报 | 52/52 | 两轮均全过，末轮单调总时长 506.6011 秒。原冻结文件及评分器不变。 |
| Workspace 双向换版 | 16/16 | 两次全过，末轮检查点合计 73.718 秒。包括迟到上传、预览、简报、撤权和换账号。 |
| 地区隔离库 | 16/16 | 280.258 秒。受控中断、同键并发、换源、部分授权及回执篡改。 |
| 地区 Chrome 首轮 HOLD | 2/12 | 驱动排查过程保留整轮，不与正式复验合并。 |
| 地区 Chrome 最终 | 12/12 | 318.448 秒。核对驱动和地区页面文件指纹。 |

地区浏览器首轮前三格在登录异步完成前跳到设置，登录后跳转概览使驱动超时。改为先等已授权的概览控件。其余带地区的格在换文件后放行旧请求时报错，增加诊断后观察到 Chrome 拦截句柄失效（Fetch.continueRequest −32602），未对早期无错误码的格作确定归因。首轮包含驱动调整，因此仅作为失败记录。独立探针通过后统一驱动，按原输入、判据和上限从头复验。

最终 10 条有结果的路径都记录到同一网络请求 ID 的取消事件（canceled 且 net::ERR_ABORTED），无对应事件的放行错误仍失败。为证明已收到的结果也不会串版，每格再重开原版本，在测试浏览器内延迟交付已解析的真实成功响应，校验父子标识，换文件后原样释放。两次均核对报告、追问和选中项已清除。未生成替代响应，未重提任务。其余两格缺少地区列，保持零子任务。只提交脱敏计数，原始长日志和合成界面截图不入库。

## 剩余边界

真实辅助技术、跨浏览器、生产身份和多用户授权、独立人工盲评及真实模型能力均未由本轮验证。英文和中文只支持月报和地区问题的限定口径。未引入模型调用、客户外发或发布，保留历史 FAIL/HOLD、05c 真实长链、人评与累计 USD 0.245 预留，未使用旧余量或 288 请求提案。下一步由主会话用新账号和不同名称的表格独立体验，尤其核对旧链接、键盘文件选择、跨账号隔离和确认前后的任务数量。
