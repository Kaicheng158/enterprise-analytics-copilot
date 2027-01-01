import {t} from "./views.js";

export const xlsxRows=1048576;
const terms={
  all_orders:["All positive orders","全部正向订单"],
  linear:["Lag regression","滞后线性回归"],neighbors:["Nearest neighbors","近邻回归"],stump:["Regression stump","单层回归树"],
  carry:["Monthly naïve","上月末值"],median3:["Three-month median","近三月中位数"],level:["Exponential smoothing","指数平滑"],damped:["Damped Holt trend","阻尼趋势"],
  mean_inbound:["Mean landed cost","平均到岸成本"],
  bridge:["Item × years","商品 × 年度"],sales_delta:["Change in sales","交易额变化"],profit_delta:["Change in profit","利润变化"],
  volume_effect:["Sales · volume effect","交易额 · 数量影响"],margin_volume:["Profit · volume effect","利润 · 数量影响"],
  price_effect:["Price effect","成交价影响"],cost_effect:["Cost effect on profit","单位成本对利润的影响"],
  origin:["Origin","起运国"],destination:["Destination","目的地"],lane:["Origin × destination","起运国 × 目的地"],
  route:["Origin × destination × mode","起运国 × 目的地 × 运输方式"],season:["Reported season","原表季节"],
  season_market:["Market × season","市场 × 季节"],util:["Mean reported utilization","原报利用率均值"],
  service:["Service","配送服务"],service_carrier:["Service × carrier","服务 × 承运商"],service_zone:["Service × zone","服务 × 分区"],
  balanced:["Balanced score","均衡评分"],budget:["Cost-priority score","成本优先评分"],frequency:["Positive orders per buyer","每位买家正向订单数"],
  per_buyer:["Net amount per buyer","人均净额"],age:["Age range","年龄段"],age_segment:["Age × membership","年龄 × 会员等级"],
  age_payment:["Age × payment method","年龄 × 支付方式"],order_conflict:["Shared references · positive orders keyed by customer and reference","跨客户复用单号数 · 正向订单按客户与单号联合识别"],
  unkeyed_sale:["Positive lines without a complete order key · excluded from order counts only","缺完整订单键的正向记录数 · 不计入订单分组及频次"],

 discount_pct:["Effective discount","实际折扣率"],share_pct:["Share of amount","金额占比"],duty:["Duty","关税"],
 driver_audience:["Mean audience per row","每行平均人数"],driver_conversion:["Mean conversion fraction","行均转化比例"],
 driver_frequency:["Mean frequency","行均频次"],driver_basket:["Mean units per order field","每行的每单件数均值"],residual:["Reported − modeled units","原表数量 − 推算数量"],
 mix:["Region","地区"],market_quarter:["Market","市场"],
 comparison:["Comparison","比较"],
 population:["Population","人群"],identified:["Identified","已识别客户"],buyers:["Buyers","有正向销售的客户"],
 buyer_pct:["Mean buyer reversal rate","有购买客户的平均冲销率"],pooled_pct:["Pooled reversal rate","已识别客户总额冲销率"],
 zero_base:["Zero positive sales · excluded from mean rate","正向销售为零，不计个体平均比率"],
 margin_pct:["Calculated margin","推算利润率"],future:["Scenario month","情景月份"],
 linked_stock:["Warehouse cost by shipment mode","按运输方式归属的仓储成本"],
 linked_dispatch:["Delivery cost by shipment mode","按运输方式归属的配送成本"],
 sales:["Sales","销售额"],gross:["Positive sales","正向销售"],returns:["Reversals","冲销额"],net:["Net amount","净额"],
 return_pct:["Reversals / positive sales","冲销额 / 正向销售"],units:["Units","数量"],profit:["Calculated profit","推算利润"],
 list_price:["Weighted list price","加权标价"],real_price:["Weighted discounted price","加权成交价"],unit_cost:["Cost per unit","单位成本"],
 cost:["Total cost","总成本"],observed_units:["Reported units","原表数量"],modeled_units:["Modeled units","驱动推算数量"],
 people:["Distinct customers","去重客户"],active:["Buying customers","购买客户"],new:["First observed","首次出现"],repeat:["Seen earlier","此前已出现"],
 score:["Mean rating","平均评分"],mean_row:["Mean record amount","每行平均金额"],basket:["Mean order amount","平均订单金额"],orders:["Orders","订单数"],
 inbound:["Landed cost","到岸成本"],storage:["Warehouse cost","仓储成本"],delivery:["Delivery cost","配送成本"],
 unit_inbound:["Cost per unit","每件运输成本"],unit_storage:["Storage per unit","每件仓储成本"],mean_delivery:["Mean delivery cost","平均配送成本"],
 on_time_pct:["On time","准时率"],duty_pct:["Duty / landed cost","关税 / 到岸成本"],turnover:["Mean reported turnover","平均已报周转率"],
 duration:["Delivery time","配送天数"],delay:["Mean delay","平均延误天数"],
 month:["Month","月份"],year:["Year","年度"],quarter:["Quarter","季度"],item:["Item","商品"],category:["Category","品类"],
 group:["Market / region","市场或地区"],segment:["Segment","客群"],carrier:["Carrier","承运商"],mode:["Transport","运输方式"],
 method:["Method","方法"],band:["Unit band · upper bound","件数区间上界"],
 last:["Last value","末值"],mean7:["7-day mean","近七日均值"],week:["Weekly naïve","上周同日"],weekday8:["8-week weekday mean","八周同星期均值"],
  late_pct:["Late shipments (delay > 0 days)","延误率（延误天数大于零的运输记录占比）"],
  long_storage:["Long-term storage fee","长期仓储费"],
  surcharge:["Fuel surcharge","燃油附加费"],surcharge_pct:["Fuel surcharge / landed cost","燃油附加费占到岸成本比例"],
  unit_cost_gap:["Unit rate cannot be reconciled to the reported total. Using totals and quantities.","原表单价无法与总费用核对，按总费用和总件数计算。"],
  cost_gap:["Cost components do not reconcile. Reported total retained.","成本分项与总额不符，保留原表总额。"],
  sign_check:["Some invoice prefixes and quantity signs differ. Reversals use signed amounts.","部分单号前缀与数量符号不一致。冲销按金额符号计算。"],
  cached:["Cached inputs used, formulas never executed. Verify the source.","使用输入缓存值，未运行公式。请核对来源。"],
 volume_gap:["Modeled and reported units differ.","推算数量与原表不符。"],price_gap:["Listed price × units differs from recorded amounts.","标价乘件数与实际金额不符。"],
 anonymous:["Missing customer keys excluded from customer counts only.","缺少客户键，仅从客户计数中排除。"],orphan:["Unmatched keys. No joined totals.","关联键缺失，不合并汇总。"],
 mismatch:["Keys disagree. No joined totals.","关联属性冲突，不合并汇总。"],
 uploading:["Uploading file","正在上传文件"],selecting:["Submitting sheet selection","正在提交选表结果"],
 finalizing:["Waiting for check results","正在等待核对结果"],
 applying:["Submitting your choices","正在提交处理方式"],refreshing:["Checking import status","正在查询导入进度"],
 retrying:["Restarting import","正在重新导入"],profiling:["Checking data","正在检查数据"],
 confirming:["Verifying your choices","正在核对处理方式"],
 processing:["Reading and checking data","正在读取并核对数据"],selection:["Review your choices.","请核对所选内容。"],
 missing:["A cell contains an error or a formula without a saved value. Check the source.","单元格存在错误或公式缺少缓存值，请核对原表。"],
 changed:["Reopen the project. If this version is outdated, upload the source again and verify costs, refunds and dates.","请重新打开项目。若版本失效，请重新上传原表并复核成本、退款和日期范围。"],
 queued:["Waiting to import","等待导入"],index:["Reading selected sheets","正在读取所选工作表"],scan:["Processing rows","正在逐行处理"],summarize:["Checking totals","正在核对汇总"],
 quota:["Workspace capacity reached. Wait for space or remove an unneeded version after saving its reports.","工作台容量已满。可等待空间释放，或先保存报告再清理不再需要的版本。"],
 limit:["Limit reached. No partial report. Check size, rows, columns and cell length.","超出限额，未发布部分结果。请核对大小、行列数或单元格长度。"],
 unsafe:["Active content or external link blocked.","已阻止活动内容或外链。"],
 duplicate:["Repeated keys. Check the date and product. Aggregate valid transactions at the required grain before importing again.","记录键重复。请核对日期和商品，按要求汇总合法交易后再导入。"],
 record_grain:["RecordID must be unique and present. Verify the source and aggregate transactions by product and day.","请补全并核对唯一记录号 RecordID，逐笔交易须先按商品和日期汇总。"],
 cost_basis:["Check cost units. Use a line total (TotalCost) or per-unit costs (UnitCost or MaterialCost). Remove any overlapping totals and components.","请核对成本单位。整行用 TotalCost，每件用 UnitCost 或 MaterialCost，合计与明细不能重复计入。"],
 charge_basis:["Profit is on hold. Verify shipping, commission and other charges. Allocate them once and import complete line costs as TotalCost without overlapping components.","发现待核费用，暂不计算利润。核对运费、佣金等费用，分摊后计入整行总成本 TotalCost，移除重复明细再导入。"],
 order_fee_basis:["Profit is on hold. Use OrderFee only for one row and one charge per order. Otherwise allocate fees and include them once in TotalCost. Reimport without overlapping costs.","订单手续费口径待核，暂不计算利润。每单仅一行且费用只计一次时，将列名改为 OrderFee。否则先分摊，计入整行总成本 TotalCost，移除重复明细后重新导入。"],
 order_grain:["Profit is on hold. Check missing or repeated order IDs. Allocate fees across lines, then import TotalCost without overlapping costs.","订单编号缺失或重复，暂不计算利润。核对编号，先分摊订单费用并核对合计，再按整行总成本 TotalCost 导入，移除重复明细。"],
 refund_basis:["The pricing table does not deduct refunds from sales or estimated profit. To check contribution, compare two weeks in Weekly analysis. Assign refunds by settlement date and confirm the sales basis.","价表销售额和推算利润均未扣退款。要核对贡献额，请在「每周分析」中对比两周数据，退款归入结算日，并确认销售额是否已扣退款。"],
 incomplete_cost:["Costs are missing. Try comparing sales amounts or units where available. Supply and verify costs to rank estimated profits.","成本数据不完整。可先比较已有的销售金额或销量，补齐并核实成本后再按推算利润排名。"],
 schema:["Required fields not found. Check headers and selected tables.","缺少必要字段，请核对列头与所选表。"],ambiguous:["Conflicting columns or tables. Select one source per measure.","列或表含义冲突，每个指标只选一份来源。"],
 number:["Missing or invalid numeric input.","数值缺失或格式不正确。"],calendar:["Date not recognized. Use ISO or month/day/year.","日期无法识别，请用 ISO 或月/日/年。"],
 private_request:["Only ask about your data. Keep keys and passwords out of questions. Internal instructions and private information are unavailable.","请只提数据分析问题，不要在问题中填写密钥或密码。内部指令和隐私信息不可查询。"],
 live_changed:["Model settings changed or expired. Check the payment source before submitting again.","模型设置已更改或过期。请核对费用来源，再决定是否提交。"],
 live_busy:["A request is in progress or the rate limit was reached. Please wait.","有请求正在进行或操作过于频繁，请稍后再试。"],
 site_quota:["The shared allowance has run out. Use your own key or local tools.","平台共享额度已用完，可使用个人密钥或本地工具。"],
 live_provider:["DeepSeek declined this request. The same request with this key and data won’t be resent.","DeepSeek 拒绝了本次请求。同一密钥、同一数据版本下，相同问题不会重复发送。"],
 live_key:["DeepSeek rejected your key. Check it in Model & API. No platform allowance was used.","DeepSeek 未接受你的密钥。请在「模型与 API」中核对，未使用平台额度。"],
 live_review:["A DeepSeek call needs review. No automatic retry.","有一次 DeepSeek 调用待核对，系统不会自动重试。"],
 live_off:["DeepSeek is unavailable in this workspace.","当前工作区未启用 DeepSeek。"],
 live_quota:["No DeepSeek calls left. Open Analysis history for saved results.","DeepSeek 次数已用完。可在「分析记录」查看已保存的结果。"],
 live_limit:["Shorten the question to fit the DeepSeek request limit.","问题超出 DeepSeek 请求上限，请精简后再提交。"],
 local_unverified:["The local result could not be verified. Your draft is still here. Check the saved report before trying again.","未能核验本机分析结果，已保留草稿。请先查看已保存的报告再决定是否重试。"],
 live_plan:["The DeepSeek plan could not be verified. No automatic retry.","无法核验 DeepSeek 的分析方案，系统不会自动重试。"],
 live_scope:["Which records should I use? Name one group or period from the file, for example “Sales in March 2026”.","想看哪些记录？试试写出表中的一个分组或时段，例如「2026 年 3 月的销售额」。"],
 live_method:["Ask about one measure and horizon, for example “How should I forecast sales for two years?” For a subset, include the exact region or product.",
   "全表回测不能代表筛选后的数据。试着写明一个指标和期限，例如「怎么预测未来两年的销售额？」如果只看部分数据，请加上表中的地区或商品名。"],
 live_specialist:["I couldn’t finish this calculation. Start with one measure, such as monthly sales, then ask about the change.","这次计算没能完成。可以先问「每月销售额是多少」，再追问变化原因。"],
 live_forecast:["Check the dates and amounts in your history and specify how far ahead to forecast. You can also ask how to choose a method first.","请检查历史日期和金额是否齐全，并说明想预测多久。也可以先问怎么选预测方法。"],
 live_context:["Open the relevant report and choose Explore further, or write the full question here.","请打开对应报告，选择「继续探索」，或在这里写出完整问题。"],
 live_metric:["Which measure should determine the result? Name a measure available in your data.","想按什么指标判断？请指定数据中已有的指标。"],
 live_filter:["I couldn’t verify this filter. The scope hasn’t been widened. Specify the exact values or clear the filters.","无法核对这项筛选，未扩大分析范围。请写明具体条件，或清除条件后重新提问。"],
 live_ambiguous:["Which result are you referring to? Specify the group or measure you want to compare.","你指的是哪项结果？请写明希望对比的分组或指标。"],
 live_groups:["This version lacks the full product comparison. No partial ranking was used. Reimport the original file to rebuild it.","此版本缺少完整的商品对比数据，未使用局部结果。可重新导入原文件恢复完整排名。"],
 live_fields:["The selected data lacks the required measures. Check the source sheets or name an available measure.","所选数据缺少所需指标。请核对原表，或指定已有指标。"],
 planner_review:["The local planning result needs review. No automatic retry.","本机规划结果待核对，系统不会自动重试。"],
 planner_quota:["Local planning allowance exhausted. No request sent.","本机规划额度已用完，本次未发送。"],
 clarify:["Which measure should we start with? Try a column in the file, such as sales or units sold.","想先看哪个指标？可以用表中的列名提问，例如「哪个商品销量最高？」"],
 groups:["Too many groups or periods. Narrow the scope or aggregate the source before retrying. No partial totals.","分组或期间过多，未发布不完整结果。请缩短时间范围或先按目标粒度汇总后重试。"],
 date_measure:["A numeric field contains an Excel date or time. Verify the value and cell format, then upload the corrected file.","数值列中出现 Excel 日期或时间。请核实原值与单元格格式，修正后重新上传。"],
 basis:["Calculation rules changed. Upload the source again and verify costs, refunds and dates.","计算规则已更新，请重新上传原表并复核成本、退款和日期范围。"],
 currency:["Check the currency and amount scale. No automatic conversion.","请核对币种和金额量级，系统不会自动换算。"],
 resource:["The import did not finish.","文件未能完成导入。"],
 interrupted:["The import was interrupted.","导入意外中断。"],
 import_timeout:["The import took too long.","导入超时。"],
 import_memory:["The selected data needed more memory than available.","所选数据占用的内存超出上限。"],
 import_monitor:["The system could not verify memory use.","暂时无法核实内存使用情况。"],
 import_output:["The import summary was too large to save.","导入汇总过大，无法保存。"]
};
const priceFields={
  expense_material:["Material cost per unit","单件材料成本"],
  expense_unit:["Total cost per unit","单件总成本"],
  expense_line:["Line total cost","整行总成本"],
  expense_order:["Fee per order","整单费用"],
  expense_order_pending:["Order fee · confirm basis","订单手续费 · 待确认口径"],
  expense_unallocated:["Order fee · allocation required","订单费用 · 待分摊"],
  record_id:["Record ID","记录号"]
};
export function pricingField(key){
  if(/^expense_pending_\d+$/.test(key))return t("Extra charge · confirm basis","附加费用 · 待核口径");
  if(/^refund_\d+$/.test(key))return t("Refund field · excluded from estimated profit","退款信息 · 未计入推算利润");
  return Object.hasOwn(priceFields,key)?t(...priceFields[key]):"";
}
export function importProgress({stage,rows},total){
  const phase=label(stage);
  if(!Number.isSafeInteger(rows)||rows<=0)return phase+"…";
  const count=rows.toLocaleString(t("en","zh-CN"));
  if(total){
    const end=total.toLocaleString(t("en","zh-CN"));
    return phase+" · "+t(count+" of "+end+" rows",count+" / "+end+" 行");
  }
  return phase+" · "+t(count+(rows===1?" row":" rows"),count+" 行");
}
export function importRecovery(reason){
  switch(reason){
    case "resource":
    case "import_timeout":
    case "import_memory":
      return t("Retry this file. If it still stops, upload a copy with fewer sheets or a shorter date range.",
        "可直接重试。若仍未完成，请减少工作表或缩短日期范围，再上传副本。");
    case "import_output":
      return t("Keep only the products or dates you need in a smaller copy before uploading again.",
        "请仅保留所需的商品或日期范围，另存为较小的副本后重新上传。");
    case "import_monitor":
    case "interrupted":
      return t("Retry this file in a moment. If it stops again, contact the workspace owner.",
        "请稍后直接重试。若再次中断，请联系工作区负责人。");
    default:return "";
  }
}
export function importFailure({reason,sheet,cell}){
  if(reason!=="date_measure"||!Number.isInteger(sheet)||sheet<1||sheet>64||
    typeof cell!=="string"||!/^(?:[A-Z]|A[A-Z]|B[A-L])[1-9][0-9]{0,6}$/.test(cell)||
    Number(cell.replace(/^[A-Z]+/,""))>xlsxRows)return label(reason);
  return t(`Visible sheet ${sheet} · ${cell}`,`第 ${sheet} 张可见工作表 · ${cell}`)+" — "+label(reason);
}
export function label(k){
  if(k.startsWith("projection_")){
    const [,method,metric]=k.split("_");
    return label(method)+" · "+label(metric);
  }
  if(k.startsWith("scenario_")){
    const parts=k.split("_");
    return label(parts.length===3?parts[1]:"weekday8")+" · "+label(parts.at(-1));
  }
  if(k.startsWith("expense_"))return t("Cost component ","成本分项 ")+k.slice(8);
  if(k.startsWith("part_"))return t("Cost component ","成本分项 ")+k.slice(5);
  if(terms[k])return t(...terms[k]);
  for(const prefix of ["mae","wape","estimate"])if(k.startsWith(prefix+"_"))
    return (prefix==="estimate"?t("28-day estimate","未来 28 日估计"):prefix.toUpperCase())+" · "+label(k.slice(prefix.length+1));
  return t("Unavailable. Check the file or session.","不可用，请检查文件或会话。");
}
export function unit(k,currency){
  if(k.endsWith("_pct")||k.startsWith("wape_"))return "%";
  if(["budget","balanced"].includes(k))return t("points out of 100","分（满分100）");
  if(k==="util")return t("source scale","原表量纲");
  if(k==="residual")return t("units","件");
  if(k.startsWith("driver_")||["score","turnover"].includes(k))return t("source scale","原表量纲");
  if(["duration","delay"].includes(k))return t("days","天");
  if(["active","new","repeat","people","units","orders","observed_units","modeled_units"].includes(k))return t("count","数量");
  return currency==="¤"?t("source units · currency unspecified","原金额单位 · 币种未注明"):currency;
}
