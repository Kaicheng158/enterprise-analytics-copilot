# Workspace P0 · 已授权修订和首份简报

对应[预注册](workspace-revisions-gate.md)和[月报 R1](monthly-recheck.md)。本地合成入口复用原月报，不开新分析协议。工程验收与独立产品验收分别记录。未开启真实模型、付费、客户数据、生产或 main 同步。

## 用法与撤回

在项目根目录按[月报配置](monthly-brief.md)连接本机隔离测试 PostgreSQL，留空 8775 端口。运行下列命令创建一次性库，启动服务并生成两份示例文件。

```sh
analytics-agent-env/bin/python -B -m scripts.demo_monthly_brief --serve-synthetic
```

在 [Workspace](http://127.0.0.1:8775/#login) 注册临时账号或登录，点击“上传文件或选择已有修订”。选择或创建项目，选择终端提示的合成 CSV 或 XLSX，核对列定义后校验保存。查看修订号、脱敏预览和原表行数，输入“销售额环比”。确认表中 2130.00 → 1415.00 USD、差额 −715.00、−33.57%。展开证据或刷新回查。演示的两份文件内容等价。若要比较不同版本，可把第二份的末月 East 改为 800，保持同一数据集名称重新上传，切换修订检查 1715.00 与 1415.00 没有混用。

原独立页仍可用，无须手输地址进入。常规模式仍默认关闭。已配置持久环境只需沿用原本机 PRODUCT_MONTHLY_BRIEF_ENABLED 开关及前置条件。关闭并重启恢复原界面，不删除已登记任务。一次性演示正常退出清理本次临时资源。

## 设计选择

[本机应用](../backend/local_product_facade_app.py) 在开关开启且前置条件满足时，将随包发布的受信面板模板放入根页面和 index.html。服务端不插入用户内容。[Workspace](../frontend/workspace/app.js) 在首次渲染前区分真实模式，会话不可用时不回退到样例。已登录的实际工作区只提供首页、分析、资料和账号导航，历史演示路由不会打开样例报告，不恢复旧季度任务。登录后点击入口仍停留在同一工作区。移动和桌面共享导航标签。

[共享面板](../frontend/product-upload/app.js) 从 v2 workspace 和项目 datasets 取可选项，不把浏览器记住的标识当作权限。只恢复仍列在当前账号项目与修订清单中的版本。明确选择后重读 ready 修订，核对项目、资产、资产版本、数据版本、预览脱敏标志和摘要。预览最多显示原接口允许的前五行、八列。结果仍由既有计划、授权队列、两步回执和金额复验支撑。收到报告后再次核对当前版本及摘要。入口不要求用户拷贝 ID 或启动 Worker。

**请求顺序和身份边界。** 切换项目、文件、列定义、数据集名称、修订或离开页面，立即清空旧预览、待确认内容、简报和旧选择。文件读完、发起上传前、各异步响应和可见发布前按选择序号及问答轮次检查。只对最新选择更新界面。鉴权读取通过 my-workspace 对照账号和会话，不反复刷新 CSRF。退出、切换会话和页面缓存恢复作废旧面板。404 清空不可访问的选择，401/403 要求重新核验。跨页账号通知不携带认证信息。服务端仍独立执行授权。已提交的写入可能成功，忽略迟到的响应不等于撤销服务端写入。文件字节和列定义、文件名、数据集名共同参与上传幂等键。

## 独立判据和实测

```sh
d=$(mktemp -d)
analytics-agent-env/bin/python -B -m scripts.verify_workspace_revisions "$d/workspace.jsonl"
analytics-agent-env/bin/python -B -m scripts.verify_monthly_brief --seed-file eval/evidence/monthly-brief-v1/synthetic-seed.txt --out "$d/after.jsonl"
analytics-agent-env/bin/python -B -m unittest -v tests.db.test_monthly_brief
analytics-agent-env/bin/python -B -m unittest discover -s tests
node --test frontend/workspace/tests/*.test.js
analytics-agent-env/bin/python -B -m unittest tests.db.test_product_dataset_upload tests.db.test_product_facade
```

[浏览器驱动](../scripts/workspace_browser.cjs) 用两套独立临时 Chrome 和真实控件选择文件，在网络层停住已产生的成功响应，换源或切换账号后放行。验证授权版面没有季度样例标记、跨域请求或旧任务桥接，检查窄屏无横向页面溢出。[外部观察器](../scripts/verify_workspace_revisions.py) 使用原独立 Decimal 判据和一次性 PostgreSQL，核对精确修订、输出摘要、任务、授权版本、来源行、回答、确认前后执行数及撤权。两种格式各八个连续检查点，统计不等价于 16 个独立用户。没有将计算正确当成真实使用价值。

|记录|结果|证据|
|---|---|---|
|开发预检|模板定位失败，修复后独立页取消和 A 双格式 4/4|旧定位依赖 main 标签完整字面，增加语言属性导致启动失败。改用明确静态起止标记，找不到模板拒绝启动。|
|[W1](../eval/evidence/workspace-revisions/w1.jsonl)|0/16 HOLD|两次登录均成功，进入首页时共用导航渲染引用不存在的 ui.short.account。两项超时，其余十四项阻断。诊断捕获登录 200、overview 路由、翻译器抛错。|
|开发诊断|CSV 起始 8 项走完|改用两个语言目录已有的 nav.account。单格式诊断未跑另一臂，临时驱动按 16 分母非零退出，不作为验收。|
|[W2](../eval/evidence/workspace-revisions/w2.jsonl)|16/16|桌面 CSV 起始 8/8，390 像素 XLSX 起始 8/8。每臂只有两个任务、两个绑定、两次工具和四条成功回执。|

W2 各检查点计时合计 60.436 秒，最长 9.355 秒。按驱动单调计时，包含首次进入以及检查点间切换，不含建库、注册、清理或 W1 超时。首轮失败投入未精确计量，故不声称全尝试平均成本或节时。外部模型请求和费用均为零。W2 增加可见样例和未捕获脚本异常监控，退出码也列入最后检查点。独立页驱动将固定延迟改为等待可用控件，原每例 120 秒、评分、样本和分母保留。

[最终版本旧月报重放](../eval/evidence/workspace-revisions/monthly-after.json) 经外部判据再次核对 52/52，单调 409.4186 秒，日历 409.4223 秒。边界 6/6（37.589 秒），离线 945/945（20.364 秒），前端 22/22，原上传和 Facade 17/17（16.547 秒）。按原月报分类与门槛验收，未改变算术或调整 TTL。

## 仍有边界

- 撤权后下一次回查清除旧数据。未实现对静止页面的实时推送擦除。验证同一浏览器标签内换号和刷新，跨标签通知及离线断连组合另验。
- 沿用后端最多 100 个修订的列表，未分页。首版面板和有限问句以中文为主，未完成全双语、屏幕阅读器及独立人工盲评。只验 Chrome，未测其他浏览器和真实用户节时。
- 仍没有地区追查、全期异常扫描或跨文件调查。04e 图表容量与漏末月仍隔离。05c 真实长链、人评、历史 FAIL/HOLD、解析间歇故障与预算预留保持原记录。下一步先由主会话独立复验，再单独冻结父任务、地区证据与 −715 = −720 + 5 的可核验分解。

## 2026-12-18 · US-09 补记

[历史分析](history.md) 增加当前修订月报与指定月报下追问的分页查找和精确重开。原轮次验收范围不变。
