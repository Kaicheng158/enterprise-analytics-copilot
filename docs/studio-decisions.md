# Studio P0 · Follow-up analysis and decision evidence

**2027-01-01 · [预测咨询分流与历史回测](studio-method-advice.md)** 方法咨询先用当前版本的本地证据作答。只有实际调用模型的报告才展示模型归属。原 v7 提示和付费回执策略保持不变。

**2027-01-01 · [ST-DECIDE v7](studio-v7-acceptance.md)。** 同一交易范围内分别判断正向销量与净交易额。报告先展示目标取舍和待核对事项，追问沿用签名范围。撤销针对最近一次排除。缺少成本时不把净额解读成利润。

**2026-12-28 · [ST-DECIDE v6](studio-flex.md#本机接续与多指标追问)。** 允许在一次追问中指定主指标和对照指标。模型未返回有效方案时不重发，商品对比允许主动在本机继续。

**2026-12-28 · [ST-DECIDE v5](studio-flex.md)。** 报告可直接接续。换目标对照前后首位，单独询问风险时核对冲销、证据行数和不计首位的假设。实际排除重读原范围。并列、多目标冲突、利润缺口不由模型猜测。

**2026-12-28 · ST-DECIDE v4。** [大商品表和收益口径](studio-wide-ranking.md)支持多指标复核与榜外追问。优先按可核利润，缺成本时仅按已记录的销售额或正向销售减冲销筛选候选。明确要求利润时不得自动换口径。

**2026-12-27 · [固定工作台五轮验证](studio-deepseek-practice.md)**　v3 将经营变动、同星期敏感性和目标切换纳入约束计划。用户从变动切回静态排行时须按总量重算，语义冲突时停止。

**2026-12-27 · ST-DECIDE**　参见[经营变化与同星期核对](inquiry-expansion.md)。先验证可比范围和覆盖，再复算商品变化及主要分项。保留原有静态排名、历史分支与指标缺口提示。仅本机合成复验。

## 2026-12-27 · 商品调查与追问

工程开发用例，基线为 `8b16c8a`。在已见合成数据上验证原始问题、计算和追问，独立评测另行执行。原有通用分析、上传与周检继续保留。新版隔离入口用项目 Python 运行 `python -B -m scripts.studio_practice --serve`。在本机 18854 注册虚构账号，从本地测试收件箱读取验证码。在「分析工作台 → 自由分析」导入 `tests.test_studio_live.fixture` 生成的两张明细表。

| 问法或操作 | 必须可复算的结果 |
| --- | --- |
| 哪个商品最受欢迎？越便宜卖得越好吗？跟季节有关吗？ | 以销量衡量，C 为 720 件。成交价 A 45、B 36、C 27，三对均为价低者销量高。各月总量均为 60。不能断言降价会增加销量或推断某一单品的季节性 |
| 只看 2025 年 | 144 行缩至 72 行，C 为 360 件。重做价格调查。只有一年时明确季节性证据不足 |
| 如果改成利润优先呢？ → 为什么？ | 同一时期 B 推算利润 5,280，比 A 多 720。销售额差 3,240 减成本差 2,520。仅在收入、成本、利润三项可对账时解释差额 |
| 恢复全部数据 | 保持当前利润目标，B 为 10,560。回到首份历史报告「继续探索」时另开分支 |
| 回到销量冠军，追问“它的利润是多少？” | 对唯一可指代的 C 重读原表，推算利润 4,320。不能改答 B。并列或多重目标要求明确商品 |
| 销量最高同时利润最低的是哪款？ | 旧全局方向规则误将销量排为最低，取 A 240。新规则分别排序后求交集，得到 C 720 和 4,320。若两榜无交集则明说 |
| 销量高的商品真的亏损吗？ | 先核实前提。未定义“高”时明示按销量排序检查全部正销量商品，指定第一时含所有并列。缺成本、口径不清或日期不齐须保留缺口 |

**推理边界。** 本机支持中英文商品比较、联合排名、亏损筛查、价格和季节追查。其余领域沿用原工具。它不代替通用语言模型。已启用且获授权的 DeepSeek 比较计划在执行前也做目标与方向校验，模型拒绝、失败或超额时不切换模式。仅用模拟提案检验这一接口，未评测新模型。2026-12-28 起按[完整商品集合](studio-wide-ranking.md)比较，200 仅控制明细展示，截断不参与计算。价格按显示的加权成交价作成对比较，分开计同价、同量和反例。月序列须包含连续完整自然年、至少 24 个月，合计可对账。商品间的相关性、年峰值和推算利润不证明因果、未来回报或扣退款贡献额。

**工程复验。** `tests/test_product_inquiry.py`、`tests/test_demand_probe.py` 覆盖多语言、否定目标、方向、拒答、反例和长尾。使用 `python -B -m scripts.verify_product_inquiry` 在独立端口 18855 创建一次性 PG17 实例，走登录、导入、五轮分析、历史、五页 PPTX 和同文件跨账号拒绝访问。首次第三轮 HTTP 非预期，原因未确认。补充仅输出错误分类的诊断后，两次连续通过。此脚本已加入 `verify_stage_zero --runtime`，与交互预览、浏览器走查和真人签收分别记录。

## Acceptance plan · 2026-12-25

Baseline 436bb01. On this baseline a live request rejects every parent and the editor drops it. A model cannot use a prior goal to interpret a short follow-up. One ranking and two comparisons may overlook a loss-making leader. The local decision workflow below must not forward prior text, report labels, file names or cell data. Keep all independent release holds.

- Require each bilingual case to pass separately. On the synthetic pricing and driver workbook verify a demand leader (720), a different profit leader (10560), relative advantages, conflicting goals, ties, insufficient information, loss, suspected inconsistencies and direction. Test a multi-turn change of priority, why, branch from a different parent, reset, exact time/region restrictions, exclusions and an unsupported scope. No guesses for missing measures, unidentified references or causal certainty.
- Verify parent authenticity, authorization, replays, quotas, account and project boundaries, and recalculation from the confirmed import. Simulate provider routing for contract tests. Include one Chrome journey each in Chinese and English, reopening history, export, reset and zero implicit requests. Run backend and frontend regression suites and disposable database checks. Capture failures and rerun affected groups.
- If separately authorized, run at most six paid attempts in the existing platform ledger, at most USD 0.06 reserved, split between two synthetic verification principals. No retries. English demand/explanation/flagship → prioritize profit → why. Chinese demand/explanation/flagship → 2025 only → prioritize profit (retain 2025). Compare against independently calculated C, B, B and C, C, B respectively, and 72 retained records for 2025. Check the local interpretation separately from provider routing.
- Real-workbook checks require permission and a valid source. Use read-only local calculations only. Evaluate demand, revenue and estimated profit against independent aggregates of the selected sheets, discrepancies, assumptions, order and alternate goal. Do not save private inputs or answers to the repo. Unavailable data stays unverified. No manual sign-off or public release implied.

## How to use it

Open Analysis studio in the local hybrid workspace. Select a prepared import. Ask for demand, explanations and a choice in one question. In a comparison report, choose Explore further. The prompt shows the inherited dimension, measure, direction and scope. Suggestions are editable. Nothing is sent until submission. Starting a new analysis clears the parent. Reopening an older comparison permits an independent branch. Existing reports retain their original text.

## Execution and limits

- The versioned DeepSeek proposal accepts complete comparisons, trends, overviews and relative changes. Only a fixed system instruction, the current question and the unchanged standardized capability catalog are sent. Anything typed into the current question is part of it. A validated specialist can still handle an independent request. A provider error never invokes an alternative planner.
- The hybrid server verifies the session, project, import, expiry and signed parent before using context. It repeats these checks around a new computation and before save. Parent identity is part of the revision key for replay. A scoped comparison cannot pass its context to the independent local calculation path. History and exports carry the selected scope. Platform and personal-key usage follow the existing ledger.
- Exact calendar years, calendar quarters, numeric months, contiguous recent months, an explicit named region, item or category, and a unique prior leader can be handled locally. A filtered request replays the committed preparation on every selected sheet under the preview worker limits. The source and its unfiltered evidence remain intact. An unavailable field, empty selection, ambiguous tie or unsupported compound filter may require clarification. Arbitrary predicates, complex references to multiple prior reports and unrestricted conversation remain out of scope.
- Complete groups support rankings and gaps. Cross-checks match group labels. A profit breakdown requires the accounting totals to reconcile. Unequal coverage, nonpositive results, conflicting checks, missing comparisons and ties qualify or withhold a recommendation. Associations alone cannot identify causes. No automatic investment or future outcome is inferred.

## Verification · 2026-12-25

- `python -B -m unittest discover -s tests` passed 1,281 tests. `node --test frontend/studio/tests/*.mjs frontend/workspace/tests/*.test.js` passed 301. New deterministic cases cover decision evidence, replay semantics, scope and hostile or unsupported inputs. An early precision test found a redundant trailing zero on a tiny gap. A no-data period also exposed a raw selection failure. Both were corrected and retested. A review found that switching to an independent calculator could drop the scope. This route now refuses such a parent and is covered in the database test.
- `scripts.verify_studio_hybrid` passed on disposable PostgreSQL with only the loopback port changed to 18836 because 8836 was occupied. Verified five submissions including a branch, false and cross-account parents, a replay, denial of an incompatible local request, authenticated history, CSRF, per-account limits and personal-key isolation. Mock transport only.
- Independent synthetic checks passed 16/16 on a pricing workbook and a two-market CSV. Cases include a loss-making demand leader, a tie, a missing profit metric, goal changes, exclusions, restoring the full range and invalid dates. Chrome checks with a simulated provider passed in Chinese on a narrow screen and English on a desktop. They covered four explicit submissions per language, restored report selection, evidence, editable prompts, reset, JSON and PPTX. No extra planning request was observed.
- Six individually authorized DeepSeek Flash requests used the existing platform allocation with synthetic questions. All six completed without retries. English switched from demand to profit then asked why. Chinese narrowed demand to 2025 before changing to profit. Both first plans proposed reported units. Local selection used sales-sheet units for demand, which agreed with the reported units on the fixture. The four later plans used refine. All six answers matched the frozen rankings, numeric checks and scopes. Total input 4,374 tokens and output 220. Recorded provider latency ranged from 583 to 837 ms. The ledger reserved USD 0.06 in total. This is a reservation limit, not a billing receipt.
- A separately authorized read-only local check recomputed two selected worksheets using the confirmed cleaning choices. Group totals for both quantity sources, sales, cost and estimated profit matched. The test checked alternate goals, follow-up explanation, exclusion of a previous leader and a warning about unreconciled drivers. Only the synthetic plans were reused. No business data was sent to the provider or saved to history. Private records and results are excluded from the repository.
- This is a local engineering checkpoint. Six prompts and one local workbook do not establish general model reliability. Human review, broader independent assessment and production approval remain open. To roll back, serve the previous checkpoint after checking for active jobs and preserve the existing grant and saved history. Older versions do not support context for the new filtered reports.
