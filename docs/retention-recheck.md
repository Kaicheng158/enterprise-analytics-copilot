# US-10 · 双标签与期限复核

2026-12-19。产品基线 594fb2f，补充判据先冻结于 216a24f。[原门槛](retention-gate.md) · [补充门槛](retention-recheck-gate.md) · [脱敏结果](../eval/evidence/retention-recheck/)。本窗口工程复跑和独立于页面的数据库、HTTP 判据不能代替主会话独立复测或用户签收。

## 先保留失败

- 原 L1 库、真实 Chrome 各 16/16，事务竞态 1/1。H1 Chrome 一次完整对照 16/16，CSV 60.962 秒、XLSX 60.013 秒，两个 95 事件摘要均无解析异常或 422。L1 的 metadata 422 来自故意拒绝非法动作。H1 旧 2/16 的上传 422 子因仍未知，没有进行额外刷测。原 L1 0/16、H1 中断与旧红测保留。
- L2 首轮 **2/12**。两个标签都能读到同一版、同一父子任务及四个回执，两种格式都在 A 确认过期后等待过期状态超时。未跑项留在分母。该轮没有直接采集浏览器响应码。
- 另建一次性 HTTP 对照，同一 Cookie 连读两次会话，确认会话 ID 相同、CSRF 值不同。用第一次的值提交项目写入得到 403 auth_csrf_invalid，项目数不变；最新值返回 201。[会话恢复](../backend/auth/service.py) 每次轮换单个会话的令牌。B 恢复会话使 A 的旧值失效，原前端将拒绝视为会话失效。这个对照解释了失败路径，不将首轮超时伪记为已捕获 403。

## 改动与代价

[写入协调](../frontend/workspace/session-write.js) 将月报 Workspace 的会话恢复与受保护写入放入同源 Web Lock。资料库、任务、地区追问、恢复、保留区与退出共用。提交前重新读取会话，核对用户、会话和仍有效的选择代次，只向原同源路径发送一次，保留请求体与幂等键。换账号或会话、选择已变、令牌缺失则不提交。网络结果未知不重发。无令牌落盘、无跨标签令牌广播、无旧令牌宽限或服务端授权变更。

每次写入增加一次会话读取，同源标签写入可能排队。无 Web Locks 或其他未参与协调的客户端并发轮换，仍可能安全拒写。参考 [MDN Web Locks](https://developer.mozilla.org/en-US/docs/Web/API/Web_Locks_API) 与 [OWASP CSRF 防护](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)。锁协调浏览器内竞争，服务端保留所有权、Cookie、来源与 CSRF 检查。

## 分开看画面与新读

[L2 Chrome](../scripts/retention_recheck_browser.cjs) 创建两个真实标签，使用 [HTTP 与库内对照](../scripts/verify_retention_recheck.py)。修复后 **12/12**。每格式的失效和清理总共仅三次业务写入（过期、删除、续清），实际任务、聚合和四个回执快照不变。

| 情景 | B 标签静置观察，CSV / XLSX | 主动读取和重开 |
|---|---|---|
| A 确认过期 | 两种格式两秒后均未见原报告。B 各有 2 个自动产品 GET | 版本、预览、父子结果和两份历史均 404，刷新定位清空 |
| 首次删除失败 | 已提交禁读，仍占额，两份文件仍在 | B 刷新见待清理，六路拒读，恢复和再提交均拒绝。另一同名版本预览可读，续清完成仅释放一次 |
| 兄弟版自然到期 | 两种格式旧脱敏预览仍可见，自动产品 GET 均为 0 | 新读拒绝，主动复核清除预览，重开不再可选。两份文件和配额保留 |

截止前成功读完时分别余 3861 和 3874 毫秒。数据库时间越过截止且尚未维护，资产和数据修订仍为 ready，但已不可读。严格的 retention_until > clock_timestamp() 结合 PG 前一微秒、相等、后一微秒真值表复核；未声称浏览器请求恰好落在相等那一微秒。静置观察不代表跨设备推送或已下载内容撤回。

## 命令与复验

在全新独立回环 PG17 容器（compose 锁定镜像，随机本机端口、临时卷）中显式传入五项连接变量。脚本各自新建测试库与 Chrome 配置。macOS 每条长测试命令使用 caffeinate -i，仅运行时防空闲睡眠。原判据与时间上限保留。H1 只在修复前按冻结方案运行一轮。

```sh
d=$(mktemp -d)
export EAC_LOCAL_TRACE=1
py=analytics-agent-env/bin/python
"$py" -B -m scripts.verify_retention database "$d/l1db.jsonl"
"$py" -B -m scripts.verify_retention chrome "$d/l1chrome.jsonl"
"$py" -B -m unittest tests.db.test_retention
"$py" -B -m scripts.verify_history chrome "$d/h1.jsonl"
"$py" -B -m scripts.verify_retention_recheck "$d/l2-1.jsonl"
# After fixing the tab interaction, keep previous output and repeat the affected suites.
node --test frontend/workspace/tests/*.test.js
"$py" -B -m scripts.verify_retention_recheck "$d/l2-2.jsonl"
"$py" -B -m scripts.verify_retention database "$d/l1db2.jsonl"
"$py" -B -m scripts.verify_retention chrome "$d/l1chrome2.jsonl"
"$py" -B -m unittest tests.db.test_retention
"$py" -B -m unittest tests.db.test_local_auth tests.db.test_project_authorization
"$py" -B -m scripts.verify_navigation "$d/nav.jsonl"
"$py" -B -m scripts.verify_views "$d/views.jsonl"
"$py" -B -m unittest discover -s tests
```

修复后 L1 隔离库与 Chrome 分别 16/16，事务竞态 1/1，L2 12/12，身份与授权库 12/12，N1 32/32，V1 16/16，前端 30/30，离线 970/970。N1 的故意错误文件拒绝保留在原路径。工程门槛通过，主会话独立复测、真人走查与产品退出判断未签收。
