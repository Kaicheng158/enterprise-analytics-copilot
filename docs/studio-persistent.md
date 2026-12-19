# ST-P · 本机持久 Studio UAT

## P1 冻结

2026-12-19，基线 2838238。主会话 A1 独立复验 40/40，原基线 8/8，真人 UAT 仍待签收。只用本地合成数据。新服务 127.0.0.1:8826，独立验收 127.0.0.1:8836。一次性入口 8816 及其旧容器、库、账号与文件不变。接管时 8816 可用。旧入口用进程内随机签名密钥、临时目录与可自动回收的数据库，无法从残留容器确认可完整恢复。没有读旧数据、提取密钥、重设密码、复制账号或合并历史。

初始化与正常启动必须分离。每次重开只认同一持久卷、数据库、私有文件目录与密钥集。缺失、不一致、错位、重复启动或不满足访问边界须拒绝，不得建空库冒充恢复。用户凭据仅在正常注册和登录中使用。持久服务不自动创建业务账号。过期、撤权、删除沿用 US-10，用户登录会话可到期，账号和访问授权仍以服务端当前状态为准。

### 独立隔离验收

一次完整串行、独立新建容器与临时存储，真实进程、真实回环 HTTP 和 PostgreSQL，最长 600 秒。共 16 项，逐项硬判，必须 16/16。异常和未跑项保留，修复后完整重跑。对照关闭前的精确返回与独立原行算式，重开不得新增任务、回执或复活权限。

1. 仅新建测试实例，检查库和存储绑定及私有权限。
2. 拒绝重复初始化和重复 Web 启动，原实例继续可用。
3. 正常注册两个测试账号，创建私人项目，上传 CSV、XLSX，同名两个修订。
4. 完整首问、追问、双版对比、选点与固定报告，对账原行与回执。
5. 正常停止和启动 Web，原账号重新登录并读取项目和文件。
6. 对话、图表焦点、固定报告、历史和证据完全一致。
7. 重启同一数据库容器，重新登录并验证历史。
8. 强制中断本轮测试 Web 进程，重新启动后可读。
9. 断开尚未提交的数据库事务，确认回滚且历史完整。
10. 第二账号不能列举或重开他人记录，伪造写入失败。
11. 真 Chrome 从深链登录重开，核对数据、报告和对话，无新任务。
12. 缺少密钥或绑定错误时拒绝，恢复原始测试夹具后才能启动。
13. 过期后重启，历史和直读拒绝，兄弟修订仍可读。
14. 删除后重启不复活，文件清理、配额只释放一次。
15. 项目撤权后重启仍拒绝，其他账号隔离。
16. 任务、绑定及成功回执数量不因读取变化，测试实例的回收不涉及其他容器。

另跑原离线、前端、授权与保留区相关隔离库、一次性配置回归。8816 已有人使用，禁止在此端口调用清理或回归脚本。新持久入口仅做无凭据、无用户数据的可达性与服务管理检查。人工体验、主会话独立复验、历史 FAIL/HOLD、PV2-05c 和累计 USD 0.245 预留均单列。

## 使用持久入口

在原仓根目录、原开发分支与当前 macOS 用户下运行。需要 Docker Desktop 的本机 Unix socket、Compose 锁定的 pgvector 0.8.7 / PG17 镜像、原 Python 环境。只用合成数据。直接打开 [Studio](http://127.0.0.1:8826/studio/)。固定账号由主会话在界面正常注册一次，后续使用同一账号登录。新入口的项目和历史从空开始。旧实例可用期间沿用原地址。只有登录并提交成功的版本、分析轮次、图表选择与固定报告可恢复，未发送草稿和浏览器显示位置不在承诺内。

```sh
analytics-agent-env/bin/python -B -m scripts.studio_uat status
analytics-agent-env/bin/python -B -m scripts.studio_uat stop
analytics-agent-env/bin/python -B -m scripts.studio_uat start
```

三个命令分别用于查看、停止 Web、重新打开。服务注册在当前用户的 launchd 会话，关闭调用终端后仍能运行。退出 macOS 会话或重启 Mac 后先启动 Docker，再运行 start。未安装系统登录项。停止 Web 保留数据库、命名卷和文件。若受系统权限限制无法用 launchd，确认本实例已停止、8826 空闲且对应数据库正在运行后，可在原仓前台执行 `analytics-agent-env/bin/python -B -m scripts.studio_uat serve`，保持终端打开，Ctrl+C 停止前台进程。禁止同时运行两种模式。

只有全新机器首次建库才运行 `analytics-agent-env/bin/python -B -m scripts.studio_uat init`。已有实例切勿再次初始化。遇到状态异常，保留现有数据，查看 Docker Desktop、端口、当前登录用户和原仓路径。原数据库或文件缺失、被替换、迁移摘要变化、实例标记不符时停止处理，不能靠重装、清卷、调整密码或覆盖配置恢复。未实现跨主机备份、容器重建、自动升级或损坏修复。

## 存储和访问范围

- `scripts/studio_state.py` 在空目录独立初始化。Docker 命名卷保存 PostgreSQL，存放账号密码哈希、登录状态、授权、修订元数据、任务与回执、服务端签名的分析记录。上传原件与规范化文件留在当前用户的 `~/Library/Application Support/EAC-Studio-UAT/private`。同级 instance.json 保存随机数据库运行身份与应用密钥。目录 0700，配置 0600。不要展示或提交配置、Docker 环境、Cookie、数据库、文件或含用户数据的日志。Docker 管理权限和本机用户权限均须受信。仅回环 HTTP，不用于共享主机或客户数据。
- 初次创建数据库时使用本地引导身份应用迁移和 Studio 表，运行身份不具建库、建角色和超级用户权限。启动核对容器、卷标签、存储路径、迁移摘要、授权库绑定、ready 原件与规范化文件的长度和摘要。`backend/product_facade/studio_profile.py` 每条新连接校验实例绑定。独立 Cookie 名避免多个本机入口互相覆盖。浏览器同主机 Cookie 不按端口保密，不能信任其他本机服务。
- 继续使用原授权与保留区服务。每次重开核对账号、项目、当前授权、修订和已签名证据，按保存的视图和焦点重画图表。到期、撤权和删除继续限制读取。静置旧页没有主动推送。文件撤销和物理回收遵守 US-10 的不同边界。
- 进程使用排他锁和端口检查。Docker [命名卷](https://docs.docker.com/engine/storage/volumes/) 与 [重启策略](https://docs.docker.com/engine/containers/start-containers-automatically/) 分别解决存储和容器恢复。Web 使用 [Apple 用户级任务](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html) 的异常退出重试。启动状态还要看实际监听者、绑定库和 HTTP 结果。未做断电或整机重启试验。

## P1 工程复验

`analytics-agent-env/bin/python -B -m scripts.studio_uat verify <未使用的本机日志路径>`。从原仓根目录串行执行，需 8836 空闲，另需 Node 和 Chrome。只对本轮临时实例操作，按容器 ID、卷、标记和临时目录核对清理目标。日志仅带步骤、用时、结果与错误类别。不会将体验账号用作夹具。

- [首轮](../eval/evidence/studio-persistent/p1-1.jsonl) 16/16，58.970 秒。[补强复跑](../eval/evidence/studio-persistent/p1-2.jsonl) 16/16，57.487 秒。第二轮在原 16 项上又验证了端口空闲时拒绝重复初始化和错误绑定标记。每轮均独立启动真实 Web 进程，使用 CSV 和 XLSX 构成同一资产的 V1 与 V2。验证首问差额 −715.00，选点 410.00，版本对比 +300.15。对照原行、重开前后的完整响应和深链登录后的 Chrome 画面。两项任务、两条绑定、两次聚合和四份成功回执不变。SIGKILL 仅中断测试 Web。数据库覆盖容器重启与未提交事务连接断开。
- 在独立临时容器中用原环境执行 `-B -m unittest tests.db.test_local_auth tests.db.test_project_authorization tests.db.test_retention tests.db.test_round_two_uat tests.db.test_product_dataset_upload tests.db.test_monthly_brief`，32/32，67.113 秒。另用 scripts.region_demo.disposable 开启 retention 和 studio，原一次性表创建成功，未绑定 8816。
- `node --test frontend/workspace/tests/*.test.js frontend/studio/tests/*.mjs` 36/36，`analytics-agent-env/bin/python -B -m unittest discover -s tests` 975/975。未重跑占用 8816 的旧浏览器矩阵。P1 独立复验和真人签收待办。历史失败、预算和长期验证状态不变。
