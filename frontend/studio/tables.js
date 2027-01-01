import {esc,t} from "./views.js";
import {itemRanking,rankingScope} from "./chart-policy.js";
import {costAssumptions,focusDescription,focusRange,followupIdeas,forecastGuide,localComparison,reading,reportSource} from "./report-reading.js";
import {names} from "./shell.js";
import {analysisAccess} from "./model-access.js";
import {glyph,planet} from "./orbit.js";
import {hintIndex,overlap,picker,qualitySummary,review,scopeWarning} from "./preparation.js";

import {importFailure,importProgress,importRecovery,label,pricingField,unit} from "./table-labels.js";

function exact(values){
  const scale=Math.max(2,...values.map(v=>v.split(".")[1]?.length||0));
  return {scale,integers:values.map(v=>{
    const [whole,fraction=""]=v.split(".");
    return BigInt(whole+fraction.padEnd(scale,"0"));
  })};
}
function sourceFields(fields){
  return Object.entries(fields).map(([key,index])=>esc(pricingField(key)||key)+" ["+(index+1)+"]").join(" · ");
}
function panel(p,currency){
  const rank=itemRanking(p);
  const points=p.rows.filter(a=>a[1]!==null);
  const abs=Math.max(...points.map(a=>Math.abs(Number(a[1]))),.01);
  const {integers}=exact(points.map(a=>a[1]));
  const peak=integers.reduce((a,b)=>a===null||a<b?b:a,null);
  const leaders=points.filter((a,i)=>integers[i]===peak).map(a=>esc(a[0])).join(", ");
  const period=["month","quarter","year","future"].includes(p.by);
  const name=s=>["method","population"].includes(p.by)?label(s):s;
  const rows=p.rows.map(([x,y,n,v,d])=>{
    const length=50*Math.abs(Number(y))/abs;
    return `<tr data-point><th>${esc(name(x))}</th><td><div class="scale"><i style="left:${Number(y)<0?50-length:50}%;width:${length}%;background:${Number(y)<0?"#bd4932":"#315ccc"}"></i></div></td>
     <td>${esc(y??"—")}</td><td>${n}</td><td>${d===null?"—":esc(v)+(p.change?" → ":" / ")+esc(d)}</td></tr>`;
  }).join("");
  let detail="";
  if(p.change){
    detail=p.rate?t("Change (%) · (end − start) / start × 100","变化率 (%) · (末期 − 基期) / 基期 × 100"):t("Change · end − start","差额 · 末期 − 基期");
  }else if(period&&points.length>=2){
    const start=points[0],end=points.at(-1);
    const {scale,integers:[a,b]}=exact([start[1],end[1]]);
    const delta=b-a;
    detail=`${esc(start[0])} → ${esc(end[0])} · Δ ${delta>0?"+":""}${numberText(delta,scale)}`;
  }else if(!rank&&points.length>1&&!["method","population"].includes(p.by)){
    detail=t("Highest shown","所示最高值")+" · "+leaders;
  }
  return `<article class="card raw-panel" data-metric="${p.metric}" data-by="${p.by}">
    <h3>${label(p.metric)} · ${label(p.by)}${p.series?" · "+label(p.series)+" "+esc(p.label):""}</h3>
    ${p.series?`<p>${p.shown}/${p.population} ${t("groups · ranked by total, ties retained. Dashes mean no observations.","组 · 按合计排序，保留并列。横线表示无观测。")}</p>`:""}
    <strong>${detail}</strong><p>${p.rate?"% · "+t("Basis","基数")+" ":""}${unit(p.metric,currency)} · ${rank?esc(rankingScope(p)):p.rows.length+"/"+p.groups}
    ${!rank&&p.groups>p.rows.length?t("Only some groups are shown","仅展示部分分组"):""}</p>
    <div class="tableWrap"><table><thead><tr><th>${label(p.by)}</th><th>${t("Zero at center","中线为零")}</th><th>${t("Value","数值")}</th><th>N</th><th>${t("Basis","计算依据")}</th></tr></thead><tbody>${rows}</tbody></table></div></article>`;
}
function numberText(x,scale){
  const a=(x<0n?-x:x).toString().padStart(scale+1,"0");
  return (x<0n?"-":"")+a.slice(0,-scale)+"."+a.slice(-scale);
}
function explain(r){
  if(r.ranking_limits?.length){
    const limits=r.ranking_limits.map(pair=>t(...pair));
    return [...limits,t("Defer investment until scope and evidence are verified.","请先核实分析范围和证据，暂缓投入决策。")].join(" ");
  }
  const c=r.context;
  if(c?.metric){
    const span=months=>[...new Set([months[0],months.at(-1)])].join(" … ");
    const period=c.base?.length?span(c.base)+" → "+span(c.target):[...new Set([c.months[0],c.months.at(-1)])].join(" → ");
    const area=c.group||t("All regions","全部地区");
    const p=r.panels[0],v=p.value;
    let summary=v!==null?t("Total","合计")+" "+v+" "+unit(c.metric,r.currency):"";
    if(c.change){
      const names=r.leaders.join(", ");
      const action=c.change==="down"?t("Largest decrease","下降最多"):t("Largest increase","上升最多");
      summary=c.change==="delta"?t("Change","差额"):names?action+" · "+names:t("No matching change","未出现该方向变化");
      if(c.change==="delta"&&c.grouped)summary=c.rate?t("Regional changes","分组变化率"):t("Regional contributions","分组贡献");
      if(names||p.rows.length===1)summary+=" · "+p.rows[0][1]+" "+(c.rate?"%":unit(c.metric,r.currency));
    }
    if(r.netChange!==null&&c.grouped)summary+=" · "+t("Combined change","总体变化")+" "+r.netChange+" "+unit(c.metric,r.currency);
    return [area,period,label(c.metric),summary,t("Observed rows only. No imputation or causal inference.","仅按已观测记录计算，缺失不补零，差异不证明因果。")].join(" · ");
  }
  if(r.topic==="outlook"){
    const [lo,hi,first,last,start,end]=r.coverage;
    const scores=r.panels.find(p=>p.metric==="mae_gross");
    const best=scores?Number(scores.rows.at(-1)[1]):null;
    const bestNames=scores?scores.rows.filter(x=>Number(x[1])===best).map(x=>label(x[0])).join(" / "):"";
    return [
      ...(c.supervised?[t("Three supervised methods use the previous month to predict the next. Forecasts are bounded by zero and the training maximum. Carry-forward is the baseline.",
        "三种监督算法用上月预测下月，结果限制在零与训练最大值之间。另列末值朴素基线。")]:[]),
      t("Observed GMV = positive sales","观测 GMV 按正向销售计算")+" "+lo+" … "+hi,
      t("Boundary months excluded from final fit","拟合剔除首尾月")+" "+first+" … "+last,
      t("Three forward tests of two months","三段两月前向回测")+" "+start+" … "+end,
      scores?t("Lowest GMV MAE","GMV 平均绝对误差最低")+" "+bestNames+" ("+best+" "+unit("gross",r.currency)+")":"",
      t("Scenario years","情景年份")+" "+r.forecast.join("–"),
      t("Compare gross and reversals separately. Six validation months cannot establish long-range accuracy or seasonality. No missing day is assumed zero.","正向与冲销分开估计。六个月的回测不能证明长期准确性或季节性，缺日不补零。")
    ].filter(Boolean).join(" · ");
  }
  const notes={
    drivers:t("Current minus prior year. Sales = volume effect + price effect. Profit = margin volume effect + price effect + cost effect. Volume uses prior unit economics. Price and cost use current quantities. Review adverse components before changing prices.","当年减上年。交易额变化＝数量影响＋成交价影响。利润变化＝利润数量影响＋成交价影响＋成本影响。数量用上年单价与单位利润，价和成本用当年销量。先核负向分项，再考虑调价。"),
    profiles:t("Only identified buyers. Positive orders count once per buyer. Reversals use signed amounts. Age and membership count distinct customers inside each group. Row spend is not order value. Verify repeated buyers before offering discounts.","客户数仅含有标识者。正向订单按人去重，冲销按金额符号识别。年龄与等级内去重人数不能跨组相加。行均消费不是客单价，先核复购再试优惠。"),
    routes:t("Compare like routes before switching mode. Unit cost uses summed units. Duty and fuel shares use total landed cost. Late share counts records with a positive delay. Declared value cannot establish realized margins. Delays are associations, not causes.","同一起运国和目的地内比较运输方式。单位成本按总量加权，关税和燃油附加费占比以总到岸成本为分母。延误率按延误天数大于零的记录占比计算。申报价值不足以计算实际利润。延误差异不证明因果。"),
    seasonality:t("Seasons come from source labels. Utilization and turnover are unweighted means on their original scales. Compare unit and total cost within market before adjusting capacity. Do not infer occupancy from costs.","旺淡季沿用原表标记。利用率和周转率按原量纲逐行平均。调仓前在同市场对照总费用与每件费用，不从成本倒推占用。"),
    service:t("Zones do not establish distance. Compare Prime within carrier and zone. Cost and time favor lower values, on-time and satisfaction favor higher. Scores normalize each to 0–100 (ties across all carriers give 50), equally weighted or cost 50% with others sharing the balance. Test the trade-off under a comparable mix before reallocating.","分区不能代替距离。分承运商或分区复核 Prime 差异。平均成本和时长越低越好，准时率与满意度越高越好。各项极差归一至 0–100，全相同记 50。对比等权和成本占一半、其余平分的结果。先同构成试验再调配，不推断因果。"),
    forecast:t("Three 28-day backtests. MAE and WAPE use shared observed days. N shows coverage. The next 24 full months compare four methods on supported days only. Missing days are not zeros. These scenarios are not actuals.",
      "三个 28 日回测窗口。MAE 和 WAPE 仅评价共同观测日，N 为覆盖日数。未来 24 个自然月对比四种方法，仅合计有依据的日期，缺日不补零。情景不是真值。"),
    cost:t("Cost components follow source column order. Per-unit expenses are multiplied by units.","分项按原表成本列顺序排列，按单位成本乘以数量计算。"),
    customers:t("Distinct buyers use positive sales. First observed is relative to this file. Row means are not order means.","购买客户按正向销售去重。首次出现以本文件为限，行均值不能代替客单价。"),
    shipping:t("Unit cost uses total cost divided by total units. Declared value does not establish profit.","单位运输成本按总费用除以总件数计算。申报价值不能证明实际利润。"),
    delivery:t("Compare cost with reliability. No verified distance measure or causal effect.","结合费用与准时率比较，距离口径未经验证，差异不证明因果。"),
    warehouse:t("Compare total and per-unit cost. Turnover is a mean of supplied rates.","同时核对总成本和单位成本，周转为原表比率的均值。"),
    volume:t("Model = audience × conversion × frequency × basket size where supplied.","可用时按人数 × 转化 × 频次 × 件数复核。"),
    business:t("Compare the leaders across measures. Check margins and sample size before reallocating resources.","对照各指标领先组，先核对利润率与样本量再调整投入。"),
    price:t("Listed price weighted by units. Discounts are applied sequentially.","按件数加权，多个折扣依次相乘。"),
    region:t("Compare the amount with the share and check reversals where available.","先核对金额和占比，有冲销时同时复核冲销额。"),
    item:t("Rankings use separate measures. A leading item by volume may not lead on value or ratings.","各指标独立排名。销量领先不代表金额或评分领先。"),
    orders:t("Positive lines use customer + reference where the customer field exists. Incomplete keys are excluded from baskets. No assumed link to refunds.","有客户列时按客户与单号联合汇总正向销售，键不全的行不计入订单分布。不推断退款对应的原单。")
  };
  if(r.topic==="business"){
    // Different metric windows may contain different products. Their intersection
    // is not the population for a cross-check or an investment recommendation.
    if(r.panels.some(p=>p.by==="item"&&p.rows.length<p.groups))
      return t("Each measure shows part of its own ranking. Check the same products across measures before deciding.",
        "各指标分别展示部分排名。请先核对同一商品的各项指标，再做决策。");
    const priorities=r.panels.filter(p=>["profit","sales","score","units"].includes(p.metric));
    const leaders=priorities.map(p=>{
      const peak=p.rows[0][1];
      if(peak===null)return "";
      const names=p.rows.filter(x=>x[1]===peak).map(x=>x[0]).join(", ");
      return label(p.by)+" · "+label(p.metric)+" → "+names+" ("+peak+" "+unit(p.metric,r.currency)+")";
    }).filter(Boolean);
    const pairs=r.panels.filter(p=>["profit","margin_pct","score","sales","units"].includes(p.metric)&&p.rows.length>1);
    const contrast=[];
    for(const a of pairs){
      const b=pairs.find(x=>x.by===a.by&&x.metric!==a.metric&&x.rows[0][0]!==a.rows[0][0]&&x.rows.some(r=>r[0]===a.rows[0][0]&&Number(r[1])<Number(x.rows[0][1])));
      if(b){
        const alt=b.rows.find(x=>x[0]===a.rows[0][0]);
        contrast.push(t("Check the trade-off","复核取舍")+" · "+label(a.by)+" · "+label(a.metric)+" ↑ "+a.rows[0][0]+" · "+label(b.metric)+" "+alt[1]+" < "+b.rows[0][0]+" "+b.rows[0][1]+" "+unit(b.metric,r.currency));
        break;
      }
    }
    return [...leaders,...contrast,notes.business,t("Run a small price test on the leading group against the alternative. Monitor margin or, if costs are missing, recorded sales and satisfaction. Stop if the guard metric worsens. Incremental returns are unknown.","对上述领先组与备选组小范围对照试价。跟踪利润率，成本缺失时改核原报销售额和评分；指标恶化即停。增量收益未知。")].join(" / ");
  }
  if(r.topic==="forecast"){
    const scores=r.panels.find(p=>p.metric==="mae_net");
    if(scores){
      const min=Math.min(...scores.rows.map(x=>Number(x[1])));
      return t("Lowest observed net MAE","净额回测平均绝对误差最低")+" · "+scores.rows.filter(x=>Number(x[1])===min).map(x=>label(x[0])).join(", ")+" · "+min+" "+unit("net",r.currency)+" · "+notes.forecast;
    }
  }
  return notes[r.topic]||t("Inspect the values and denominators below. Associations are not causes.","请查证下方数值与分母。相关性不能证明因果。");
}
function highlights(r){
  if(r.ranking_limits?.length||r.context?.metric||r.topic==="business")return "";
  const seen=new Set(),lines=[];
  const preferred={
    drivers:["profit_delta","sales_delta","cost_effect"],profiles:["people","per_buyer","mean_row","sales"],
    routes:["unit_inbound","duty_pct","delay"],seasonality:["unit_storage","util","turnover"],
    service:["balanced","budget","mean_delivery","duration","score"],
    sales:["sales","profit","net"],price:["list_price","real_price","discount_pct"],
    volume:["observed_units","modeled_units","residual"],cost:["cost","unit_cost","profit"],
    shipping:["unit_inbound","duty_pct","on_time_pct"],delivery:["mean_delivery","on_time_pct","score"],
    warehouse:["storage","unit_storage","turnover"],forecast:["gross","returns","net"],
    customers:["active","people","new","repeat","sales","buyer_pct","pooled_pct"],
    item:["net","sales","units","score","returns","list_price"],region:["net","sales","share_pct","returns"],
    orders:["orders","basket"]
  }[r.topic]||[];
  const picks=preferred.map(m=>r.panels.find(p=>p.metric===m&&!p.series)).filter(Boolean);
  for(const p of picks.length?picks:r.panels){
    const pts=p.rows.filter(row=>row[1]!==null);
    if(!pts.length||seen.has(p.metric)||p.by==="method"||itemRanking(p))continue;
    const name=label(p.metric)+" · "+(p.series?p.label+" · ":"")+label(p.by);
    const u=unit(p.metric,r.currency);
    if(["month","quarter","year","future"].includes(p.by)&&pts.length>1){
      const a=pts[0],b=pts.at(-1);
      lines.push(name+" "+a[0]+" ("+a[1]+") → "+b[0]+" ("+b[1]+") "+u);
    }else{
      const low=["unit_inbound","mean_delivery","unit_storage","delay","duration"].includes(p.metric);
      if(low&&pts.length<p.groups)continue;
      const {integers:order}=exact(pts.map(x=>x[1]));
      const v=order.reduce((a,b)=>(low?a<b:a>b)?a:b);
      const chosen=pts.filter((_,i)=>order[i]===v);
      const names=chosen.map(x=>p.by==="population"?label(x[0]):x[0]).join(", ");
      lines.push(name+" · "+(pts.length===1?"":low?t("Lowest ","最低 "):t("Highest ","最高 "))+names+" ("+chosen[0][1]+" "+u+")");
    }
    seen.add(p.metric);
    if(lines.length===3)break;
  }
  return lines.length?lines.join(" / ")+" · ":"";
}
function brief(r,compact=false){
  const gaps={
    scope:t("The selected scope cannot be verified. Check the region and resubmit the full request.",
      "无法核对所选范围。请确认地区并重新提交完整问题。"),
    review:t("Earlier forecast withheld. Resubmit the full question to verify its requirements.",
      "旧预测的约束未经核实。请重新提交完整问题。"),
    method:t("Forecast withheld. The required methods or count cannot be verified. No substitute was run.",
      "无法满足或确认指定方法及数量。未生成预测，也未运行替代方法。"),
    cancelled:t("Forecast cancelled as requested.","已按要求取消预测。"),
    method_target:t("Which forecast needs this method? Specify the step number.","该方法用于哪项预测？请指定分项编号。"),
    mode:t("Not all requested modes are verified. Showing observed modes.","指定方式未全部核实，下列为观测到的运输方式。"),
    market:t("No breakdown by market and season.","缺少按市场和季节交叉的费用。"),
    marginal:t("Observed averages do not identify marginal effects. Check comparable inputs and outcomes.","均值不能推断边际贡献，需补足可比投入与产出依据。"),
    carrier:t("Insufficient evidence to score carriers.","承运商评分证据不足。"),
    distance:t("No verified distance. A zone is not mileage.","没有可核验里程，不能用分区代替距离。"),
    realized_profit:t("No verified selling price or realized profit.","缺少可核验的售价及实际利润。"),
    storage:t("No matching storage costs. Check the warehouse records.","缺少对应的仓储费用，请核对仓储明细。"),
    customer:t("Check customer identifiers and the requested attributes.","请核对客户标识和所需的属性。"),
    period:t("Check the requested period and coverage.","请核对所需期间和数据覆盖。"),
    dependency:t("Waiting for evidence from the preceding step.","等待前一项的证据。"),
    selection:t("Choose a value to continue.","选择一个值继续。"),
    unbound:t("Cannot verify this request. Check the fields and specify the scope.","无法核验此项，请核对字段并明确范围。")
  };
  const actions={
    routes:t("Compare overall results by mode","对照按运输方式汇总的结果"),
    business:t("Test a possible action against alternative evidence","核对行动建议与反例"),
    drivers:t("Separate price, volume and cost effects on profit","拆解价量成本对利润的影响"),
    profiles:t("Check the distribution behind the customer total","核对客户总数背后的分布"),
    seasonality:t("Compare seasons within markets","核对市场内的季节差异"),
    service:t("Compare carriers under two cost priorities","换两种成本偏好复核承运商")
  };
  const item=a=>{
    const content=report({...a,revision:r.revision});
    return compact?`<details class="stepData"><summary>${t("Findings and figures","分项结论与数据")} · ${a.rows} ${t("rows","行")}</summary>${content}</details>`:content;
  };
  const pending=r.sections.filter(s=>s.missing.length).length;
  return `<p>${t("Investigation steps","调查项")} · ${r.sections.length} · ${pending} ${t("with evidence gaps","项有证据缺口")}</p>
    ${r.context?.operations?`<p>${t("All observed groups. Any schema diagram is descriptive only. Links use verified source keys.","展示已观测各组。结构图仅供说明，关联使用已核对的原表键。")}</p>`:""}
    <small>${r.rows} ${r.source_rows?t("selected rows of ","行，原表共 ")+r.source_rows+t(" rows"," 行"):t("rows","行")} · ${esc(r.revision)}</small>
    ${r.delivery?`<p>${t("Review the gaps before exporting the saved slides.","请先复查缺口，再导出已保存的演示文稿。")}</p>`:""}
    <p ${compact&&!pending?"hidden":""}>${t("Choose a missing value or type it. With several questions, use #2 West to answer step 2 or #2 more details to inspect it.",
      "可直接选择或回复缺少的条件。多项待确认时，可用「#2 西部」回答第 2 项，或用「#2 展开」查看依据。")}</p>
    ${r.sections.map((s,i)=>`<article data-objective="${i+1}" style="overflow-wrap:anywhere">
      <h2>#${i+1} · ${esc(s.text)}</h2>
      ${s.missing.map(k=>`<p data-gap="${k}" role="status">${k==="scope" && s.ask?t("Choose one region for this step. Other results stay unchanged.","请为此项选择一个地区，其他结果保持不变。"):gaps[k]}</p>`).join("")}
      ${s.bound?.year?`<p>${t("Selected year","已选年份")} · ${esc(s.bound.year)}</p>`:""}
      ${s.ask?`<label>${s.ask.slot==="year"?t("Which year?","哪一年？"):t("Which region?","哪个地区？")}
        <select class="box" data-resolve="${i+1}"><option value="">${t("Choose…","请选择…")}</option>
        ${s.ask.choices.map((v,j)=>`<option value="${j}">${esc(v)}</option>`).join("")}</select></label>`:""}
      ${s.report?item(s.report):""}
      ${s.extra?`<section data-investigation><h3>${t("Follow-up check","主动查证")} · ${actions[s.extra.report.topic]}</h3>${item(s.extra.report)}</section>`:""}
    </article>`).join("")}`;
}

// The active workspace has a chart and an inline evidence drawer. Other views
// retain the complete report and the original evidence-only renderer.
export function report(r,compact=false){
  const source=reportSource(r),local=localComparison(r);
  const range=source?focusRange(r):"";
  const ranked=itemRanking(r.panels?.[0]);
  // In the workbench, the evidence drawer starts closed. Keep the planner
  // visible beside the scope, including when reading a signed older report.
  const context=source&&(compact||local||r.focus?.followup||range)?`<p class="reportFocus">${esc([
    compact?(local?t("Local analysis","本机分析"):source):"",
    r.focus?.followup?t("Follow-up","追问结果"):compact?"":t("Scope","分析范围"),
    r.focus||range||ranked?focusDescription(r):""
  ].filter(Boolean).join(" · "))}</p>`:"";
  const header=source?`<p class="rawProvider">${source}${local||forecastGuide(r)?"":range?" · "+esc(range):r.insights?.length&&!ranked&&!r.ranking_limits?.length?t(" · Full dataset"," · 全部已导入数据"):""}</p>`:"";
  const insights=source&&r.insights?.length?`<div class="rawInsights">${r.insights.map(([en,cn])=>`<p>${esc(t(en,cn))}</p>`).join("")}</div>`:"";
  if(r.topic==="brief"){
    if(!compact)return header+insights+brief(r);
    return `${context}${insights}<section class="reportSteps">${brief(r,true)}</section>
      <section id="workbenchHighlights"></section>
      <section id="sourceEvidence" hidden>${header}${sourceChecks(r)}</section>`;
  }
  const s=r.scope;
  const scoped=s?`<p data-scope>${s.op==="exclude"?t("Excluded","排除"):t("Included only","仅统计")} · ${esc(s.group)} · ${s.rows} ${t("rows","行")}${s.orders?" · "+s.orders+" "+t(s.orders===1?"order":"orders","单"):""}</p>`:"";
  const derived=r.sources.some(s=>"list" in s.fields);
  const assumption=derived?" "+costAssumptions(r):"";
  const summary=insights?insights+(assumption?`<p>${assumption}</p>`:""):`<p>${esc(highlights(r)+explain(r))}${assumption}</p>`;
  if(compact){
    const read=reading(r);
    const summaryAbove=!read.summary&&(!!r.ranking_limits?.length||!r.panels.length||!!r.context?.metric);
    const flags=Object.entries(r.issues).filter(([,n])=>n>0);
    return `${context}${read.summary||(summaryAbove?summary:"")}${scoped}
      <section id="workbenchHighlights"></section>
      <section id="sourceEvidence" hidden>
        <div class="reportMeta">${header}<small>${esc(r.rows)} ${t("rows","行")} · ${esc(r.links)} ${t("key checks","次关联检查")} · ${esc(r.revision)}</small></div>
        ${read.summary?read.detail:summaryAbove?"":summary}
        ${flags.length||assumption&&!summaryAbove&&read.summary?`<details class="reportNotes">
          <summary>${t("Checks and assumptions","检查与假设")} · ${flags.length+Number(!!(assumption&&read.summary))}</summary>
          ${flags.map(([k,n])=>`<p>${esc(label(k))} (${esc(n)})</p>`).join("")}
          ${assumption&&read.summary?`<p>${assumption}</p>`:""}</details>`:""}
        <details class="reportSources"><summary>${t("Sources and field positions","来源和字段位置")} · ${r.sources.length}</summary>
          <small>${t("Column numbers start at 1.","字段位置从第 1 列开始计数。")}</small>
          ${r.sources.map(s=>`<p>#${s.index+1} · ${s.start}–${s.end} · ${s.rows} ${t("rows","行")} · ${esc(s.encoding)}<br>
          ${sourceFields(s.fields)}</p>`).join("")}</details>
        ${r.panels.length?`<details class="reportMeasures"><summary>${t("All calculation tables","全部计算明细")} · ${r.panels.length}</summary>
          <div class="reportGrid">${r.panels.map(p=>panel(p,r.currency)).join("")}</div></details>`:""}
      </section>`;
  }
  return `${header}${context}${summary}${scoped}<small>${esc(r.rows)} ${t("rows","行")} · ${esc(r.revision)} · ${esc(r.links)} ${t("key checks","次关联检查")}</small>
    ${Object.entries(r.issues).map(([k,n])=>`<p role="status">${label(k)} (${n})</p>`).join("")}
    <details><summary>${t("Sources and field positions","来源和字段位置")}</summary>${r.sources.map(s=>
      `<p>#${s.index+1} · ${s.start}–${s.end} · ${s.rows} · ${s.encoding}<br>${sourceFields(s.fields)}</p>`).join("")}</details>
    <div class="reportGrid">${r.panels.map(p=>panel(p,r.currency)).join("")}</div>`;
}


const openStudio = () => '<button type="button" class="border" data-action="studio">'+t("Open studio ↗","打开分析工作台 ↗")+'</button>';

// Only describe an empty project after the server has confirmed the revision list.
// Once a file is ready, the empty state refers to that revision alone.
function emptyTask(page,ready=false) {
  if(page==="library"||page==="studio")return "";
  const checks=page==="checks";
  const [title,detail]={
    checks:ready?[
      t("Check the source of a result","核对分析依据"),
      t("Run an analysis to see which sheets and columns contributed to the result.","分析后可在这里核对结果用到的工作表和列。")
    ]:[
      t("No data to check yet","暂无可检查的数据"),
      t("Checks start automatically when you import a file. You decide which rows to exclude.","导入文件后会自动检查。需要排除哪些记录，由你确认。")
    ],
    reports:[
      ready?t("No report for this version","当前版本还没有报告"):t("No reports yet","暂无分析报告"),
      t("Run an analysis to review the findings and charts here. You can export the results as PowerPoint slides.","完成分析后，可在这里查看结论与图表，并导出为 PowerPoint 演示文稿。")
    ],
    history:[
      ready?t("No saved questions for this version","当前版本还没有分析记录"):t("No analysis history yet","暂无分析记录"),
      t("Completed questions appear here, newest first. Reopen a result without running the analysis again.","分析完成后，最近的问题会排在最前。打开已保存的结果无需重新分析。")
    ]
  }[page];
  const library=checks&&!ready;
  const preview=library?`<ul>
    <li>${glyph("table")}${t("Missing values","缺失值")}</li>
    <li>${glyph("layers")}${t("Duplicate rows","完全重复的行")}</li>
    <li>${glyph("file")}${t("Blank rows and extra spaces","空白行和多余空格")}</li>
  </ul>`:"";
  return `<section id="rawEmpty" aria-labelledby="rawEmptyTitle">
    <div class="rawEmblem">${glyph(page,27)}</div>
    <div><h2 id="rawEmptyTitle">${title}</h2>
    <p>${detail}</p>${preview}
    <button type="button" class="primary" data-action="${library?"home":"studio"}">
      ${library?t("Go to data files","前往数据文件"):t("Open analysis studio","打开分析工作台")}${glyph("right",16)}
    </button></div>
  </section>`;
}

const fileMiB=128;

function rawLayout(page,flow) {
  const studio = page==="studio";
  const labels=names();
  const [heading,description] = {
    studio:[t("New analysis","新分析"),t("Choose your data and describe what you want to learn.","选择数据，写下你想了解的问题。")],
    library:[labels.home,t("Import a spreadsheet or choose a file version for this project.","为当前项目导入数据，或选择已有的文件版本。")],
    checks:[labels.checks,t("Review the import status and source evidence available for this revision.","核对当前版本的导入状态和分析依据。")],
    reports:[labels.reports,t("Review a saved analysis or export the selected revision’s results.","查阅已保存的分析，或导出所选版本的结果。")],
    history:[labels.history,t("Select a question to review its saved result without running it again.","选择问题查看已保存的结果，无需重新分析。")]
  }[page];
  return `<div id="rawTabs">
      <button type="button" id="rawWorkspace">${studio?t("Workspace","工作区"):heading}</button>
      <div id="rawLinks"></div>
      <select id="rawTurns" aria-label="${t("Saved questions","已保存问题")}" hidden></select>
    </div>
    <div class="rawTitle">
      <div><h1>${heading}</h1><p>${description}</p></div>
      ${studio?"":openStudio()}
    </div>
    <div id="rawWarning" role="alert"></div>
    <div id="rawGrid">
      ${flow?'<div id="sourceStrip"></div><div id="reportPath"></div>':""}
      <div class="rawSource">
        <div class="rawLabel"><span>1</span>${t("Data source","数据来源")}</div>
        <div class="rawBox">
          <label id="rawDrop">
            ${flow?`<div class="miniOrbit">${planet()}</div>`:""}
            <svg width="52" height="52" viewBox="0 0 52 52" aria-hidden="true"><circle cx="26" cy="26" r="26" fill="#e6effd"/>
              <path d="M26 31V15m-6 6 6-6 6 6M16 29v5q0 2 2 2h16q2 0 2-2v-5" stroke="#5078a5" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
            <b>${t("Upload a spreadsheet","上传业务表格")}</b>
            <small id="rawFormats">${t("Drag an Excel (.xlsx) or CSV file here","支持 Excel（.xlsx）和 CSV，可拖到这里")}</small>
            <span id="rawUploadAction">${t("Choose file","选择文件")}</span>
            <input type="file" id="rawFile" aria-labelledby="rawUploadAction" aria-describedby="rawFormats" accept=".csv,.xlsx">
          </label>
          <div id="importActivity" hidden>
            <svg class="sheetScan" viewBox="0 0 40 40" width="40" height="40" fill="none" aria-hidden="true">
              <rect width="40" height="40" rx="11" fill="#e5effd"/>
              <rect x="10" y="9" width="20" height="22" rx="3" fill="white" stroke="#527aa7" stroke-width="1.5"/>
              <path d="M10 15h20M10 20.5h20M10 26h20M17 15v16" stroke="#adc6e3"/>
              <path d="M13 12h7" stroke="#6287b0" stroke-width="1.6" stroke-linecap="round"/>
              <g class="scanLine"><path d="M7 20h26" stroke="#cf7437" stroke-width="1.8" stroke-linecap="round"/>
                <circle cx="32" cy="20" r="2.25" fill="#ee9756"/></g>
            </svg>
            <div class="importCopy">
              <span id="rawProgress"></span>
              <small id="importDetail" hidden></small>
            </div>
            <span class="importClock" role="timer" aria-label="${t("Elapsed time","已用时间")}">
              <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
                <circle cx="8" cy="8" r="6.25"/><path d="M8 4.5V8l2.4 1.6" stroke-linecap="round"/>
              </svg><span id="importElapsed"></span>
            </span>
            <progress id="importMeter" aria-label="${t("Source rows checked","已核对原表行数")}" hidden></progress>
          </div>
          <span id="importAnnouncement" role="status" aria-atomic="true"></span>
          <div id="rawSourceDetail">
            <strong id="rawCurrent"></strong>
            <label id="rawSwitchLabel" for="rawJobs">${t("Switch file","切换文件")}</label>
            <select id="rawJobs" disabled></select>
            <small id="rawAvailability"></small>
            <div id="rawReady" role="status"></div>
            <div id="rawPreparation"></div>
            <button id="rawDelete" type="button" disabled>${t("Delete file and reports","删除文件与报告")}</button>
          </div>
        </div>
      </div>
      <div id="rawExpiry" role="status"></div>
      <div id="rawContent"></div>
      <span id="rawInfo" role="status"></span>
    </div>`;
}

function questionField(ready,briefs,hybrid){
  const limit=briefs?2880:240;
  return `<form id="rawForm">
    <label class="rawLabel" for="rawQuestion"><span>2</span>${t("Analysis question","分析问题")}</label>
    <div id="rawFocus" hidden></div>
    ${hybrid?`<small class="draftNotice">${t("Your draft stays on this Mac. Choose DeepSeek or Local tools after import.",
      "草稿保留在本机。导入完成后可选择 DeepSeek 或本地工具。")}</small>`:""}
    <div class="rawQuestionBox">
      <textarea rows="5" id="rawQuestion" required aria-describedby="rawFocus rawHint" placeholder="${t("What would you like to find out?","你想从这份数据中了解什么？")}"></textarea>
      <small id="rawLength">0 / ${limit}</small>
    </div>
    <div id="rawSuggestions" hidden></div>
    <div id="askActivity" hidden>
      <span id="askStatus" role="status"></span>
      <span id="askElapsed" role="timer" aria-label="${t("Elapsed time","已用时间")}"></span>
    </div>
    <small id="rawWait" role="status"></small>
    <div class="rawFormEnd">
      <small id="rawHint" role="status">${!ready?t("Add a file to run.","添加文件后即可分析。"):briefs?
        t("Up to 12 goals, 240 characters each. Specify any scope changes.","最多 12 项，每项 240 字。请明确说明范围变化。"):
        t("Up to 240 characters.","最多 240 字。")}</small>
      <button class="primary" ${ready?'id="rawAsk"':'disabled'}>${t("Run analysis","开始分析")}</button>
    </div>
  </form>`;
}

function sourceChecks(data){
  const pieces=data.topic==="brief"?data.sections.flatMap(s=>[s.report,s.extra?.report].filter(Boolean)):[data];
  return `<section class="rawChecks"><h2>${t("Evidence for this question","当前问题的依据")}</h2>
    ${pieces.map((r,i)=>`<div><b>${t("Analysis","分析")} ${i+1} · ${esc(r.rows)} ${t("rows","行")} · ${esc(r.links)} ${t("key checks","次关联检查")}</b>
      ${Object.entries(r.issues).map(([k,n])=>`<p role="status">${label(k)} (${esc(n)})</p>`).join("")}
      ${r.sources.map(s=>`<p>#${s.index+1} · ${esc(s.rows)} ${t("rows","行")} · ${esc(s.encoding)}<br>${sourceFields(s.fields)}</p>`).join("")}</div>`).join("")}
    <small>${t("Field positions are one-based. Only evidence returned for this question is shown.","字段从第 1 列开始计数。只显示当前问题返回的依据。")}</small></section>`;
}

// The clock belongs to a single visible import attempt. Only server samples
// advance row counts. A review supplies the denominator for its own replay.
function importActivity(el){
  const strip=el("#importActivity"),text=el("#rawProgress"),detail=el("#importDetail");
  const meter=el("#importMeter"),clock=el("#importElapsed"),status=el("#importAnnouncement");
  let started,lastChange,tick,filename,lastRows;

  function stop(){
    clearTimeout(tick);
    started=lastRows=undefined;
    strip.hidden=meter.hidden=detail.hidden=true;
    status.textContent=text.textContent=detail.textContent=clock.textContent="";
    filename="";
  }
  function updateClock(){
    if(!strip.isConnected){stop();return;}
    const now=performance.now(),seconds=Math.floor((now-started)/1000);
    clock.textContent=String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0");
    const note=now-lastChange>=15000?t("Waiting for the next progress update.","正在等待新的进度更新。"):filename;
    if(detail.textContent!==note)detail.textContent=note;
    detail.hidden=!note;
    tick=setTimeout(updateClock,1000);
  }
  function show(s,total,name=""){
    // The worker can report queued/0 once more while releasing its lock.
    // Keep the last observation until a result or an explicit new attempt.
    if(s.stage==="queued"&&lastRows!==undefined){
      s={stage:"finalizing",rows:lastRows};
    }else if(["processing","profiling","confirming","index","scan","summarize"].includes(s.stage)){
      if(Number.isSafeInteger(s.rows)&&s.rows>=0)lastRows=s.rows;
    }
    const known=s.stage==="confirming"&&Number.isSafeInteger(total)&&total>0&&
      Number.isSafeInteger(s.rows)&&s.rows>=0&&s.rows<=total;
    const message=importProgress(s,known?total:null);
    if(started===undefined)started=performance.now();
    strip.hidden=false;
    if(text.textContent!==message){
      text.textContent=message;
      lastChange=performance.now();
      filename=name;
      // Only announce a new phase, never the clock or every batch of rows.
      const phase=label(s.stage);
      if(status.textContent!==phase)status.textContent=phase;
      clearTimeout(tick);
      updateClock();
    }
    meter.hidden=!known;
    if(known){meter.max=total;meter.value=s.rows;}
  }
  return {show,stop};
}

export function bindTables(box,request,{page="studio",revision="",turn="",input="",flow=null,hybrid=false,onRevision=()=>{},onTurn=()=>{}}={}){
  // Only bind a draft to the exact revision that was reauthorized after a rerender.
  let id="",serial=0,previous=null,timer,expiryNotice,draft=revision?"":input;
  let files=[],filesTimer;
  // A draft restored after navigation may have been composed for local tools.
  let mode=input?"local":"deepseek",liveParent=false,comparison=null;
  if(page==="home")page="library";
  if(page==="analysis")page="studio";
  const studio=page==="studio";
  const el=sel=>box.querySelector(sel),path=()=>"/"+id;
  const current=n=>box.isConnected&&n===serial;
  const json=data=>({method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const content=()=>el("#rawContent"), turns=()=>el("#rawTurns");
  const warn=s=>{el("#rawWarning").textContent=s;};
  const show=s=>{warn("");el("#rawInfo").textContent=s;};
  function recover(code){
    warn(label(code));
    const sameTurn=comparison&&previous===comparison.turn&&box.dataset.followup==="true";
    const canClarify=sameTurn&&["live_filter","live_ambiguous","live_metric","live_fields","live_scope"].includes(code);
    if(!canClarify&&!["live_scope","live_method","live_specialist","live_forecast","clarify"].includes(code))return;
    const field=el("#rawQuestion"),original=field.value;
    // Never put a data label, a prior question or a filter value in a
    // provider draft. The signed parent carries those facts locally.
    const compare=canClarify&&["live_metric","live_fields","live_ambiguous"].includes(code)
      &&comparison.focus?.by==="item"&&!comparison.focus.pulse;
    const example=code==="live_forecast"?t("Which method should I use to forecast sales?","预测销售额用什么方法更可靠？"):
      compare?followupIdeas(comparison)[0]||"":"";
    const title=example?(compare?t("Ask about the last result","追问上轮依据"):t("Try a method question","改问预测方法")):
      t("Edit question","修改问题");
    if(canClarify)warn(label(code)+" "+t("Your last analysis and filters are unchanged.","已保留上一轮的结果和筛选条件。"));
    const area=el("#rawWarning");
    area.insertAdjacentHTML("beforeend",` <button type="button" class="link" id="reviseAsk">${title}</button>`);
    const button=el("#reviseAsk");
    let filled=false;
    button.onclick=()=>{
      if(field.readOnly||flow?.busyNow()||field!==el("#rawQuestion"))return;
      if(example&&field.value===(filled?example:original)){
        field.value=filled?original:example;
        filled=!filled;
        button.textContent=filled?t("Restore my question","恢复原问题"):title;
        field.oninput();
      }else warn("");
      field.focus();
    };
  }
  // A local stopwatch, not a stage prediction. Never poll or retry an ask.
  async function askOnce(n,payload){
    const wait=el("#rawWait"),activity=el("#askActivity"),clock=el("#askElapsed");
    const status=el("#askStatus"),start=performance.now();
    let tick;
    const update=()=>{
      if(!current(n)||!clock.isConnected||activity.hidden)return;
      const seconds=Math.floor((performance.now()-start)/1000);
      clock.textContent=String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0");
      tick=setTimeout(update,1000);
    };
    activity.hidden=false;
    status.textContent=t("Waiting for analysis…","正在等待分析结果…");
    update();
    const notice=setTimeout(()=>{
      if(current(n)&&wait.isConnected)wait.textContent=t(
        "Large tables may need to be recalculated locally. No need to submit again.",
        "大表可能需要在本机重新计算，无需重复提交。");
    },15000);
    try{return await request(path()+"/ask",json(payload));}
    finally{
      clearTimeout(notice);clearTimeout(tick);
      activity.hidden=true;
      status.textContent=clock.textContent=wait.textContent="";
    }
  }
  box.dataset.page=page;
  box.innerHTML=rawLayout(page,flow);
  const activity=importActivity(el);
  let restoring=false,opening=null,reviewTotal;
  if(flow)flow.bind({upload,fileMiB,dispose(){++serial;clearTimeout(timer);clearTimeout(expiryNotice);clearTimeout(filesTimer);activity.stop();},open:(key,answer,resume)=>{
    restoring=resume&&!!answer;
    draft=flow.parent(key)===answer?flow.read(key):"";
    if(draft)mode="local";
    id=key;
    filePicker();
    onRevision(id);
    start("",null,answer);
  }});

  let activeModel=null,unplannedTurn=null;
  box.addEventListener?.("studio-model-updated",event=>{
    if(!activeModel||!box.isConnected)return;
    const info=event.detail;
    activeModel.live=analysisAccess(info.mode==="byok"?
      {mode:"byok",version:info.version,status:"ready",remaining:null}:
      {mode:"platform",version:info.version,...info.platform});
    warn("");
    updateMode(activeModel.live);
  });
  const usesDeepSeek=()=>el("#rawMode")?.value==="deepseek";
  // The reference belongs to the open report, even if a newer report exists.
  // Only the local Studio endpoint receives the signed turn reference.
  const anchor=status=>status?.mode&&(liveParent||forecastGuide(comparison))&&comparison?.turn===previous?previous:null;
  const localParent=()=>(localComparison(comparison)||forecastGuide(comparison))&&comparison.turn===previous;
  function canReview(status){
    const focus=comparison?.focus;
    if(!usesDeepSeek()||!anchor(status)||focus?.by!=="item"||focus.pulse||
       !/^[a-f0-9]{64}$/.test(previous)||!(comparison.until*1000>Date.now()))return false;
    return status.status==="live_quota"||status.status==="site_quota"||
      (status.status==="ready"&&(status.remaining===0||unplannedTurn===previous));
  }
  function showIdeas(){
    const area=el("#rawSuggestions");
    if(area)area.hidden=!area.innerHTML||!!el("#rawQuestion").value;
  }
  function renderFollowup(enabled){
    const field=el("#rawQuestion"),head=el("#rawFocus"),area=el("#rawSuggestions");
    const local=enabled&&localParent(),parent=comparison,live=usesDeepSeek();
    field.placeholder=enabled&&forecastGuide(parent)?(parent.resume_items===true?
      t("Compare methods or switch to product rankings with the same filters.","可以比较预测方法，也可以沿用筛选条件，继续问哪些商品卖得好。"):
      t("Ask why, change the time horizon or compare methods.","可以追问原因、改变预测期限，或比较其他方法。")):
      enabled&&parent.focus?.pulse?t("Ask about the change, or switch measures.","追问这次变化，或换个指标继续核对。"):
      local?t("Ask why, change your goal, or narrow the month or region.","可以追问原因、改变目标，或指定月份和地区。"):
      enabled?t("What would you like to explore next?","接下来想比较或追问什么？"):
      t("What would you like to find out?","你想从这份数据中了解什么？");
    // Reuse the existing editor. Open it inline only for a resumable comparison.
    box.dataset.followup=String(enabled);
    el("#rawReset").textContent=enabled?t("New question · clear filters","新问题 · 清除条件"):
      t("Start without filters","清除条件重新提问");
    head.hidden=!enabled;
    head.innerHTML=enabled?`<h2>${t("Explore further","继续探索")}</h2>
      <p>${local?t("Local analysis","本机分析"):t("Based on","沿用上次分析")} · ${esc(focusDescription(comparison))}</p>`:"";
    const ideas=enabled?followupIdeas(comparison):[];
    area.innerHTML=ideas.map((idea,i)=>`<button type="button" id="rawIdea${i}">${esc(idea)}</button>`).join("");
    ideas.forEach((idea,i)=>{
      el("#rawIdea"+i).onclick=()=>{
        if(field.readOnly||field.value||parent!==comparison||usesDeepSeek()!==live||flow?.busyNow()||
           (el("#rawAsk")?.disabled&&el("#rawLocalReview")?.disabled!==false))return;
        field.value=idea;
        field.oninput();
        field.focus();
      };
    });
    showIdeas();
  }
  function updateMode(status){
    const select=el("#rawMode"),ask=el("#rawAsk");
    if(!select||!ask||flow?.busyNow())return;
    const remaining=status.remaining;
    select.options[0].textContent=["ready","live_quota"].includes(status.status)?
      t(`DeepSeek · ${remaining} left`,`DeepSeek · 剩余 ${remaining} 次`):"DeepSeek";
    const personal=status.mode==="byok";
    if(personal)select.options[0].textContent=t("DeepSeek · Your key","DeepSeek · 个人密钥");
    else if(status.mode==="platform"&&["ready","live_quota"].includes(status.status))select.options[0].textContent=t(
      `DeepSeek · ${remaining}/5 free today`,`DeepSeek · 今日免费 ${remaining}/5`);
    const live=usesDeepSeek(),follow=previous&&!liveParent&&!live;
    const canResume=!!anchor(status),continuing=live?canResume:localParent();
    renderFollowup(continuing);
    const blocked=status.status!=="ready"?status.status:!personal&&remaining<=0?"live_quota":"";
    const review=el("#rawLocalReview");
    if(review){
      review.disabled=review.hidden=!canReview(status);
      review.textContent=t("Continue locally · No quota used","在本机继续 · 不扣次数");
      el("#localReviewHint").hidden=review.hidden;
    }
    ask.disabled=live&&!!blocked;
    ask.textContent=live?t("Run with DeepSeek","用 DeepSeek 分析"):follow?t("Follow up","继续追问"):t("Run analysis","开始分析");
    el("#rawHint").textContent=live?(blocked?label(blocked):t(
      "Write a complete question without sensitive details. DeepSeek gets this question and the available analysis options. Data rows and history stay local.",
      "请写完整问题，避免包含敏感信息。仅向 DeepSeek 发送本次问题原文和可用分析能力清单，数据行与历史留在本机。")):
      continuing&&forecastGuide(comparison)?t("Ask a follow-up locally, without a model call. Switching to DeepSeek clears your draft.",
        "在本机接续上文，不调用模型。切换到 DeepSeek 会清空草稿。"):
      canResume?t("Local tools start a new analysis. Select DeepSeek to continue the open comparison.","本地工具将开始独立分析。选择 DeepSeek 可接续当前对比。"):
      hybrid&&!blocked?t("Local tools only. Switching to DeepSeek clears the draft and starts a new analysis.",
        "当前仅在本机分析。切换到 DeepSeek 会清空草稿，开始独立分析。"):
      t("Local tools only. Use up to 12 goals of 240 characters each.","仅在本机分析。最多 12 项，每项 240 字。");
    if(live&&blocked==="live_off"&&hybrid)el("#rawHint").textContent=t(
      "DeepSeek access is unavailable. Check Model & API settings or choose Local tools.",
      "当前无法使用 DeepSeek。请核对「模型与 API」设置，或选择本地工具。");
    if(live&&status.mode){
      if(blocked==="live_quota")el("#rawHint").textContent=t(
        "Today's five free calls are used. Resets at Melbourne midnight. Use your own key or local tools.",
        "今日 5 次免费额度已用完，墨尔本时间午夜重置。可使用个人密钥或本地工具。");
      if(!blocked){
        const billing=personal?t("Model calls are billed to your DeepSeek account. ","模型调用费用由你的 DeepSeek 账号承担。"):
          t("Model calls use the platform allowance. ","调用模型时使用平台免费额度。");
        const context=continuing&&forecastGuide(comparison)?t("Recognized method questions stay local and use no calls. ",
          "识别为预测方法咨询时在本机答复，不扣次数。"):continuing?t("Studio keeps context local. ","本机衔接上文。"):
          previous?t("Starting a new analysis without prior filters. ","新分析不继承上次筛选。"):"";
        el("#rawHint").textContent=billing+context+t(
          "DeepSeek receives only your current question and available analysis options. Files and history stay local. Omit sensitive details.",
          "只向 DeepSeek 发送本次问题和可用分析选项，原表和历史留在本机。请勿填写敏感信息。");
        ask.textContent=personal?t("Run with my key","用个人密钥分析"):t("Run with DeepSeek","用 DeepSeek 分析");
      }
    }
  }
  function resetView(){
    flow?.reset();
    box.dataset.followup="false";
    activeModel=null;
    unplannedTurn=null;
    comparison=null;
    liveParent=false;
    previous=null;
    content().replaceChildren();
    turns().replaceChildren();
    turns().hidden=true;
    el("#rawLinks").replaceChildren();
    activity.stop();
    el("#rawReady").textContent="";
    el("#rawPreparation").onchange=null;
    el("#rawPreparation").replaceChildren();
    box.classList.remove("hasAnswer","rawEditing");
    clearTimeout(timer);
    clearTimeout(expiryNotice);
    el("#rawAvailability").textContent=el("#rawExpiry").textContent="";
  }
  function question(ready,briefs){
    // Keep the textarea (including cursor and IME composition) during background work.
    if(!el("#rawQuestion"))content().insertAdjacentHTML("afterbegin",questionField(ready,briefs,hybrid));
    else if(ready){
      const button=el("#rawForm button");
      button.id="rawAsk";
      button.disabled=false;
      el("#rawHint").textContent=t("Up to 12 goals, 240 characters each. Specify any scope changes.","最多 12 项，每项 240 字。请明确说明范围变化。");
    }
    const input=el("#rawQuestion");
    input.oninput=event=>{
      draft=input.value;
      showIdeas();
      if(event!==false)flow?.save(id,draft,previous||opening);
      el("#scopeReview")?.remove();
      el("#rawLength").textContent=Array.from(draft).length+" / "+(briefs?2880:240);
    };
    if(input.value!==draft)input.value=draft;
    input.oninput(false);
    el("#rawForm").onsubmit=e=>e.preventDefault();
  }
  function blank(noFiles){
    flow?.blank(noFiles);
    box.dataset.empty=String(noFiles);
    if(studio)question(false,true);
    else content().innerHTML=noFiles?emptyTask(page):`<div class="rawEmpty">${t("Select a file version to continue.","请选择文件版本。")}</div>`;
  }
  function fail(e){
    if(!box.isConnected)return;
    if(e.name==="AbortError"){activity.stop();return;}
    if(e.code!=="clarify"){draft="";resetView();flow?.failed(e);}
    else if(flow&&el("[data-resolve]")){warn(label(e.code));return;}
    else if(!el("[data-resolve]")){
      el("#rawReport")?.replaceChildren();
      box.classList.remove("hasAnswer");
      flow?.compose();
    }
    show(label(typeof e.code==="string"?e.code:"error"));
  }
  function tabs(){
    const select=turns(),links=el("#rawLinks");
    links.replaceChildren();
    select.hidden=!select.options.length;
    if(flow)return;
    const last=Math.max(0,select.options.length-3);
    const first=Math.min(last,Math.max(0,select.selectedIndex-1));
    for(const o of Array.from(select.options).slice(first,first+3)){
      const button=document.createElement("button");
      button.type="button";
      button.textContent=String(o.index+1).padStart(2,"0")+"  "+o.textContent;
      button.title=o.textContent;
      button.setAttribute("aria-pressed",String(o.selected&&!box.classList.contains("rawEditing")));
      button.onclick=()=>start("",null,o.value);
      links.append(button);
    }
  }
  function display(n,q,r){
    if(!current(n))return;
    if(Date.now()>=r.until*1000){expire(n);return;}
    unplannedTurn=null;
    previous=r.turn;
    liveParent=r.planning?.provider==="deepseek"&&!r.planning.specialist&&r.planning.plan?.task!=="local";
    comparison=localComparison(r)||forecastGuide(r)||(liveParent&&r.topic==="comparison")?r:null;
    onTurn(r.turn);
    show(q);
    el(".rawSummary")?.remove();
    box.classList.add("hasAnswer");
    box.classList.remove("rawEditing");
    tabs();
    if(page==="history")savedRows();
    el("#rawReport").innerHTML=page==="checks"?sourceChecks(r):report(r,!!flow);
    flow?.answer(id,q,r);
    for(const select of el("#rawReport").querySelectorAll("[data-resolve]")){
      select.onchange=()=>{
        if(!current(n)||!select.value)return;
        flow?.edit();
        if(usesDeepSeek()){
          select.value="";
          warn(t("Switch to Local tools to refine a saved analysis.","要补充已保存的分析，请选择「本地工具」。"));
          el("#rawMode").focus();
          return;
        }
        if(el("#rawAsk").disabled)return;
        const i=Number(select.dataset.resolve);
        const input=el("#rawQuestion");
        input.value="#"+i+" "+r.sections[i-1].ask.choices[Number(select.value)];
        input.oninput();
        input.focus();
      };
    }
    if(el("#rawAsk")&&!el("#rawMode")){
      el("#rawAsk").textContent=t("Follow up","继续追问");
      renderFollowup(localParent());
    }
  }
  // Use the server's access deadline, never the local time the file was selected.
  function watchAccess(n,until){
    clearTimeout(timer);
    clearTimeout(expiryNotice);
    const deadline=new Date(until*1000),remaining=deadline.getTime()-Date.now();
    timer=setTimeout(()=>expire(n),remaining);
    const clock=deadline.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
    const when=deadline.toDateString()===new Date(Date.now()).toDateString()?clock:
      deadline.toLocaleDateString([],{month:"short",day:"numeric"})+" "+clock;
    el("#rawAvailability").textContent=t(
      `File and reports available until ${when}. After that, upload again to rerun the analysis.`,
      `文件和报告可查看至 ${when}。到期后请重新上传并分析。`);
    const notify=()=>{
      if(!current(n)||Date.now()>=deadline.getTime())return;
      el("#rawExpiry").textContent=t(
        `Access to this file and its reports ends at ${when}. Export any reports you need now.`,
        `文件和报告将于 ${when} 到期。如需保留报告，请及时导出。`);
    };
    const lead=5*60*1000;
    if(remaining>lead)expiryNotice=setTimeout(notify,remaining-lead);
    else notify();
  }
  function expire(n){
    if(!current(n))return;
    const ticket=++serial;
    draft="";
    resetView();
    id="";
    onRevision("");
    files=[];
    el("#rawDelete").disabled=true;
    el("#rawFile").value="";
    filePicker();
    flow?.expired();
    show(t("File access ended. Upload the file again to rerun the analysis.","文件已过期，请重新上传并分析。"));
    if(flow)request("").then(data=>{
      if(!current(ticket))return;
      list(data);
      blank(!data.ids.length);
      if(data.ids.length)show(t("File access ended. Upload again or choose another file.","文件已过期，请重新上传或切换文件。"));
    }).catch(()=>{ /* No prior data remains on screen. */ });
  }
  function filePicker(){
    // Other files can expire while this one is still in use. Refresh only the
    // options, without reloading the active analysis or touching its draft.
    clearTimeout(filesTimer);
    const select=el("#rawJobs"),now=Date.now();
    files=files.filter(([until,uid])=>uid===id||until*1000>now);
    select.replaceChildren();
    let next=Infinity;
    for(const [until,uid,digest,format] of files){
      if(uid!==id)next=Math.min(next,until*1000-now);
      const same=!flow&&files.some(row=>row[1]!==uid&&row[2]===digest&&row[3]===format);
      const title=flow?.source(uid)||format.toUpperCase()+" · "+digest+(same?" · "+uid.slice(0,8):"");
      select.add(new Option(title,uid,false,uid===id));
    }
    if(Number.isFinite(next))filesTimer=setTimeout(()=>{
      if(box.isConnected&&el("#rawJobs")===select)filePicker();
    },next);
    const hasFiles=files.length>0,found=files.some(row=>row[1]===id);
    select.disabled=!hasFiles||!!flow?.busyNow();
    if(!found)select.selectedIndex=-1;
    box.classList.toggle("hasFile",hasFiles);
    el("#rawUploadAction").textContent=hasFiles?t("Upload new file","上传新文件"):t("Choose file","选择文件");
    // Keep the picker usable after a failed upload or an expired deep link.
    const currentOnly=found&&files.length===1;
    select.hidden=el("#rawSwitchLabel").hidden=currentOnly;
    el("#rawCurrent").textContent=currentOnly?select.options[0].textContent:"";
    return found;
  }
  function list(data){
    flow?.list(data,id);
    files=data.jobs;
    const found=filePicker();
    el("#rawDelete").disabled=!found;
    onRevision(found?id:"");
  }
  function addTurn(key,q){
    const choice=turns();
    if(![...choice.options].some(o=>o.value===key))choice.add(new Option(q,key));
    choice.value=key;
    if(el("#rawDeck"))el("#rawDeck").disabled=false;
  }
  function savedRows(){
    const ul=el("#rawSaved");
    ul.replaceChildren();
    for(const {value:key,textContent:q} of Array.from(turns().options).reverse()){
      const b=document.createElement("button");
      b.type="button";
      b.textContent=q;
      b.setAttribute("aria-pressed",String(previous===key));
      b.onclick=()=>start("",null,key);
      ul.append(b);
    }
  }
  function chooseSheets(s){
    const area=el("#rawPreparation");
    area.innerHTML=picker(s);
    const options=[...area.querySelectorAll("input")],button=el("#readTables");
    const chosen=()=>options.filter(o=>o.checked).map(o=>Number(o.value));
    const update=()=>{
      const indexes=chosen(),length=indexes.length;
      el("#sheetCount").textContent=t(`${length} of ${options.length} sheets selected`,`共 ${options.length} 张表，已选 ${length} 张`);
      const collision=overlap(s,indexes);
      button.disabled=!length||length>8||collision;
      const match=hintIndex(s,draft);
      el("#sheetHint").textContent=collision?t("These sheets may double-count the same measure. Select one source per measure.","这些表可能重复计算同一指标，请为每项指标只选一个来源。"):
        length>8?t("Choose at most 8 sheets.","最多可选 8 张表。"):
        match>=0&&!indexes.includes(match)?t(`Your question may need “${s.sheets[match]}”. Review its scope.`,`问题可能需要“${s.sheets[match]}”，请核对范围。`):
        indexes.map(i=>s.sheets[i]).join(" · ")||t("Select a source sheet to continue.","请选择数据来源表。");
    };
    area.onchange=update;
    el("#rawQuestion")?.addEventListener("input",update);
    update();
    button.onclick=()=>{if(!button.disabled)start("/select",json({indexes:chosen()}));};
    if(studio)el("#rawHint").textContent=t("You can write now. Import your selection to run.","可先填写问题，导入所选表后即可分析。");
  }
  function confirmRows(s){
    const area=el("#rawPreparation"),q=s.quality;
    area.innerHTML=review(s)+qualitySummary(s,label);
    const apply=el("#applyCleaning"),exclude=el("#excludeIncomplete"),remove=el("#removeCopies");
    const update=()=>{
      const retained=q.total-(exclude?.checked?q.incomplete:0)-(remove?.checked?q.duplicates:0);
      apply.disabled=!!q.unusable||!retained||!!(exclude&&!exclude.checked);
      apply.textContent=!exclude&&retained===q.total?t("Keep all rows","保留全部记录"):t("Confirm selection","确认处理");
      el("#retained").textContent=q.unusable?t(`No complete rows in sheet ${q.unusable.join(", ")}. Upload a corrected file.`,
        `第 ${q.unusable.join("、")} 张表没有完整记录，请修正后重新上传。`):
        t(`${retained} of ${q.total} rows selected`,`共 ${q.total} 行，当前选择 ${retained} 行`);
    };
    area.onchange=update;
    update();
    apply.onclick=()=>{
      if(apply.disabled)return;
      start("/prepare",json({ticket:s.ticket,duplicates:remove?(remove.checked?"remove":"keep"):null,
        incomplete:exclude?.checked?"exclude":null}),undefined,q.total);
    };
    if(studio)el("#rawHint").textContent=t("Confirm the data choices before running.","请先确认数据处理方式。");
  }
  // Re-check a single existing revision. Never repeat an uncertain POST or
  // replace the editable question while switching between import states.
  function recovery(n,until,reason){
    flow?.recovery?.();
    const retry=!!reason;
    const message=retry?label(reason):t("Could not confirm import status.","暂时无法确认导入进度。");
    const help=retry?importRecovery(reason):t("Check the current status before trying again.","请先查看最新进度，避免重复提交。");
    const area=el("#rawPreparation");
    show("");
    activity.stop();
    area.innerHTML=`<div class="importRecovery">
      <div id="importHelp" role="alert"><strong>${esc(message)}</strong><p>${esc(help)}</p></div>
      <button id="rawRetry" type="button" class="primary" aria-describedby="importHelp">${retry?
        t("Retry import","按原文件重试"):t("Check status","查看进度")}</button>
    </div>`;
    const button=el("#rawRetry");
    button.onclick=async()=>{
      if(button.disabled||!current(n)||!button.isConnected)return;
      if(Date.now()>=until*1000){expire(n);return;}
      button.disabled=true;
      area.replaceChildren();
      const stage=retry?"retrying":"refreshing";
      flow?.status(id,{stage});
      activity.show({stage});
      if(retry){
        try{await request(path()+"/retry",json({}));}
        catch(e){
          if(!current(n))return;
          if(e.name==="AbortError"){activity.stop();return;}
          // Another session may already have restarted this import.
          if(e.status!==409){
            if(e.status>=500||e instanceof TypeError)recovery(n,until,null);
            else fail(e);
            return;
          }
        }
      }
      if(current(n))await poll(n,undefined,until).catch(e=>{if(current(n))fail(e);});
    };
  }
  async function poll(n,turn,knownUntil){
    if(!current(n))return;
    let s;
    try{s=await request(path());}
    catch(e){
      if(!current(n))return;
      if(e.name==="AbortError"){activity.stop();return;}
      if(knownUntil&&(e.status>=500||e instanceof TypeError)){
        if(Date.now()>=knownUntil*1000){expire(n);return;}
        recovery(n,knownUntil,null);
        return;
      }
      throw e;
    }
    if(!current(n))return;
    if(s.until*1000<=Date.now()){expire(n);return;}
    watchAccess(n,s.until);
    if(["choose","review","ready","failed"].includes(s.stage))activity.stop();
    flow?.status(id,s);
    if(s.stage==="choose"||s.stage==="review"){
      show("");
      if(s.stage==="choose")chooseSheets(s);
      else confirmRows(s);
      if(!studio)content().innerHTML=`<div class="rawSummary">${s.stage==="choose"?
        t("Review which sheets to import.","核对要导入的工作表。"):
        t("Review the data choices to finish importing.","确认处理方式后完成导入。")}</div>`;
    }else if(s.stage==="ready"){
      const h=await request(path()+"/history"+(turn?"?turn="+encodeURIComponent(turn):""));
      if(!current(n))return;
      if(Date.now()>=s.until*1000){expire(n);return;}
      el("#rawReady").textContent=t("Ready · ","已就绪 · ")+s.rows+t(" rows"," 行");
      show("");
      el("#rawPreparation").innerHTML=qualitySummary(s,label,page==="checks");
      if(page==="library"){
        content().innerHTML=`<div class="rawSummary"><h2>${t("Import complete","导入完成")}</h2>
          <p>${esc(s.rows)} ${t("rows","行")} · ${h.turns.length} ${t("saved analyses","次已保存分析")}</p></div>`;
        return;
      }
      if(!studio&&!h.turns.length){
        content().innerHTML=emptyTask(page,true);
        return;
      }
      const canAsk=page!=="checks";
      if(canAsk)question(true,s.briefs);
      content().insertAdjacentHTML("beforeend",`
        ${page==="history"?'<div id="rawSaved"></div>':""}
        ${canAsk?`<div class="rawActions">
          <button id="rawFollow" type="button" class="primary">${t("Explore further","继续探索")}</button>
          <button id="rawReset" class="border" type="button">${t("Start without filters","清除条件重新提问")}</button>
          <button id="rawDeck" class="border" type="button" disabled>${t("Export saved results · PPTX","导出本版结果 · PPTX")}</button>
          <small>${t("All saved questions on this revision. Downloads remain after expiry.","导出本版所有已保存问题，下载副本不会随过期删除。")}</small>
        </div>`:""}
        <section id="rawReport"></section>`);
      for(const [key,q] of h.turns)addTurn(key,q);
      flow?.ready(id,s,h,turn);
      opening=null;
      if(h.reply&&!(turn===null&&studio)){
        if(turn&&h.reply.turn!==turn){fail({code:"error"});return;}
        turns().value=h.reply.turn;
        // Only an attributed DeepSeek report with no pending draft may reopen
        // in model mode. A local brief or forecast has no comparison focus.
        mode=!draft&&h.reply.planning?.provider==="deepseek"?"deepseek":"local";
        display(n,h.turns.find(([k])=>k===h.reply.turn)[1],h.reply);
      }
      if(turn===null&&studio){
        el("#rawTurns").selectedIndex=-1;
        tabs();
        show(t("New question · no filters","新问题 · 未继承条件"));
      }
      if(!current(n)||!canAsk)return;
      const bound=hybrid||!!s.live?.mode;
      if(bound)s.live=analysisAccess(s.live);
      if(s.live){
        el("#rawLength").insertAdjacentHTML("beforebegin",`<select id="rawMode" aria-label="${t("Analysis mode","分析模式")}" aria-describedby="rawHint">
          <option value="deepseek">DeepSeek</option><option value="local">${t("Local tools","本地工具")}</option></select>`);
        const select=el("#rawMode");
        if(bound){
          activeModel=s;
          el("#rawForm").insertAdjacentHTML("beforeend",
            `<button type="button" class="link" id="rawModelSettings">${t("Model & API settings","模型与 API 设置")} ↗</button>`);
          el("#rawForm").insertAdjacentHTML("beforeend",
            `<div class="localReview">
              <small id="localReviewHint" hidden>${t("Keep this comparison and its filters. This follow-up and subsequent questions run locally.",
                "沿用这份报告和筛选条件。本次及后续追问都在本机分析。")}</small>
              <button type="submit" id="rawLocalReview" aria-describedby="localReviewHint" hidden disabled></button>
            </div>`);
          el("#rawModelSettings").onclick=()=>document.dispatchEvent(new Event("studio-model-settings"));
        }
        select.value=mode;
        select.onchange=()=>{
          // Switching away from an inline comparison must leave the editor open.
          if(box.dataset.followup==="true")flow?.edit();
          if(select.value==="deepseek"&&mode==="local"){
            // Local drafts can contain a cell value filled by a scope picker.
            const field=el("#rawQuestion");
            field.value="";
            field.oninput();
          }
          mode=select.value;
          el("#scopeReview")?.remove();
          warn("");
          updateMode(s.live);
        };
        updateMode(s.live);
      }
      if(restoring&&previous&&draft)flow?.edit();
      restoring=false;
      el("#rawFollow").onclick=()=>{flow?.edit();el("#rawQuestion").focus();};
      el("#rawDeck").onclick=async e=>{
        const button=e.currentTarget;
        if(button.disabled)return;
        button.disabled=true;
        const keys=Array.from(el("#rawTurns").options,o=>o.value);
        try{
          const deck=await request(path()+"/presentation",json({keys}));
          if(!current(n))return;
          if(Date.now()>=deck.until*1000){expire(n);return;}
          const bytes=Uint8Array.from(atob(deck.payload),s=>s.charCodeAt(0));
          const url=URL.createObjectURL(new Blob([bytes],{type:"application/vnd.openxmlformats-officedocument.presentationml.presentation"}));
          const link=document.createElement("a");
          link.href=url;link.download="Studio-evidence.pptx";link.click();
          setTimeout(()=>URL.revokeObjectURL(url),1000);
        }catch(error){if(current(n))fail(error);}finally{button.disabled=false;}
      };
      el("#rawReset").onclick=()=>{
        if((el("#rawMode")||el("#rawAsk")).disabled)return;
        previous=null;
        comparison=null;
        liveParent=false;
        el("#scopeReview")?.remove();
        onTurn(null);
        box.classList.remove("hasAnswer","rawEditing");
        flow?.compose();
        if(s.live)updateMode(s.live);
        else{
          el("#rawAsk").textContent=t("Run analysis","开始分析");
          renderFollowup(false);
        }
        el("#rawTurns").selectedIndex=-1;
        el("#rawReport").replaceChildren();
        tabs();
        el("#rawQuestion").focus();
        show(t("New question · no filters","新问题 · 未继承条件"));
      };
      const form=el("#rawForm");
      form.onsubmit=async e=>{
        e.preventDefault();
        if(!current(n)||flow?.busyNow())return;
        if(Date.now()>=s.until*1000){expire(n);return;}
        const q=el("#rawQuestion").value.trim(),ask=el("#rawAsk"),review=el("#rawLocalReview");
        // Only an explicit click (or its scope confirmation) can bridge a signed
        // DeepSeek item comparison to a local branch. The selector never does.
        const confirming=e.submitter&&e.submitter===el("#scopeContinue");
        const localReview=!!(review&&(e.submitter===review||(confirming&&e.submitter.dataset.localReview==="true")));
        if(!q||(localReview?(review.disabled||!canReview(s.live)):ask.disabled))return;
        if(bound&&!["local","deepseek"].includes(el("#rawMode")?.value)){
          warn(label("live_changed"));
          return;
        }
        if(!s.briefs&&Array.from(q).length>240){warn(t("Use up to 240 characters.","请输入 240 字以内的问题。"));return;}
        if(Array.from(q).length>2880){
          warn(t("The brief exceeds 2,880 characters. Split it before submitting.","整份要求超过 2880 字，请拆分后再提交。"));
          return;
        }
        const warning=scopeWarning(s,q);
        if(warning&&!confirming){
          el("#scopeReview")?.remove();
          form.insertAdjacentHTML("beforeend",warning);
          el("#scopeCancel").onclick=()=>{
            el("#scopeReview").remove();
            el("#rawQuestion").focus();
          };
          el("#scopeContinue").dataset.localReview=String(localReview);
          if(localReview)el("#scopeContinue").textContent=t("Continue locally with this scope","按此范围在本机继续");
          el("#scopeContinue").type="submit";
          el("#scopeContinue").focus();
          return;
        }
        el("#scopeReview")?.remove();
        const live=usesDeepSeek()&&!localReview,select=el("#rawMode");
        const payload=localReview?{text:q,previous:anchor(s.live),local_review:true}:
          live?{text:q,previous:anchor(s.live),live:true}:{text:q,previous:liveParent?null:previous};
        if(live&&s.live?.mode){
          payload.funding=s.live.mode;
          payload.access_version=s.live.version;
        }
        ask.disabled=true;
        if(review)review.disabled=true;
        flow?.busy(true);
        if(select)select.disabled=true;
        if(localReview){
          el("#rawQuestion").readOnly=true;
          review.textContent=t("Checking locally…","正在本机核对…");
        }
        if(live){
          el("#rawQuestion").readOnly=true;
          ask.textContent=t("Checking your question…","正在理解问题…");
        }
        try{
          const result=await askOnce(n,payload);
          if(!current(n))return;
          if(Date.now()>=result.until*1000){expire(n);return;}
          if(live){
            // Only this explicitly local answer can return without a paid plan.
            // Bind it to the active file and a fresh turn, even in model mode.
            const valid=Object.hasOwn(result,"guidance")?
              forecastGuide(result)&&/^[a-f0-9]{12}$/.test(s.revision)&&result.revision===s.revision&&
              result.until===s.until&&result.until*1000>Date.now()&&/^[a-f0-9]{64}$/.test(result.turn)&&result.turn!==previous:
              result.planning?.provider==="deepseek";
            if(!valid)throw Object.assign(Error(),{code:"live_plan"});
            s.live=bound?analysisAccess(result.live):result.live||{status:"live_off",remaining:0};
          }
          if(localReview){
            if(!localComparison(result)||result.focus.by!=="item"||result.focus.pulse||
               Object.hasOwn(result,"planning")||result.revision!==comparison.revision||
               !/^[a-f0-9]{64}$/.test(result.turn)||result.turn===previous||!(result.until*1000>Date.now())){
              warn(label("local_unverified"));
              return;
            }
            mode=select.value="local";
          }
          addTurn(result.turn,q);
          display(n,q,result);
          if(!current(n))return;
          el("#rawQuestion").value="";
          el("#rawQuestion").oninput();
          if(flow)window.scrollTo(0,0);
          else el("#rawInfo").scrollIntoView({block:"nearest"});
        }catch(e){
          if(!current(n))return;
          if(e.code==="private_request"){
            el("#rawQuestion").value="";
            el("#rawQuestion").oninput();
            warn(label(e.code));
            return;
          }
          if(([401,403,404,409].includes(e.status)&&e.code!=="live_changed")||e.code==="changed"){fail(e);return;}
          if(localReview){
            warn(label(e.code||"local_unverified"));
            return;
          }
          if(!live){
            if((localParent()||String(e.code).startsWith("live_")||e.code==="clarify")&&[422,429].includes(e.status))recover(e.code||"error");
            else if(!flow||e.code==="clarify")fail(e);
            else warn(label(e.code||"error"));
            return;
          }
          // Read current availability only. Never retry a paid request or erase the draft.
          const code=String(e.code||"live_review");
          unplannedTurn=code==="live_plan"?previous:null;
          recover(code);
          s.live={status:"live_review",remaining:0};
          try{
            const fresh=await request(path());
            if(current(n)&&fresh.live)s.live=bound?analysisAccess(fresh.live):fresh.live;
          }catch{/* Unverified state remains blocked. */}
        }finally{
          if(current(n)){
            flow?.busy(false);
            if((live||localReview)&&el("#rawQuestion"))el("#rawQuestion").readOnly=false;
            if(select){select.disabled=false;updateMode(s.live);}
            else ask.disabled=false;
          }
        }
      };
    }else if(s.stage==="failed"){
      if(importRecovery(s.reason)){
        if(studio)el("#rawHint").textContent=t("Your question stays here when you retry.","重试时将保留当前问题。");
        recovery(n,s.until,s.reason);
      }else{
        if(studio)el("#rawHint").textContent=t("Check the source file and try again.","请检查源文件后重试。");
        show(importFailure(s));
      }
    }else{
      activity.show(s,reviewTotal);
      if(studio)el("#rawHint").textContent=t("Checking your data. You can write your question now.","正在检查数据，可同时填写问题。");
      show("");
      setTimeout(()=>poll(n,undefined,s.until).catch(e=>{if(current(n))fail(e);}),1200);
    }
  }
  async function start(url,opts,turn,total){
    reviewTotal=total;
    const n=++serial;
    opening=turn||null;
    box.dataset.empty="false";
    resetView();
    if(studio)question(false,true);
    if(opts){
      show("");
      const stage=url==="/select"?"selecting":url==="/prepare"?"applying":"uploading";
      flow?.status(id,{stage});
      activity.show({stage},null,opts.body?.name);
    }else show(t("Reading…","读取中…"));
    try{
      if(opts)await request(path()+url,opts);
      let until;
      if(opts&&current(n)){
        activity.show({stage:"refreshing"});
        const data=await request("");
        if(!current(n))return;
        list(data);
        if(!data.ids.includes(id)){expire(n);return;}
        until=data.jobs.find(job=>job[1]===id)?.[0];
        if(until)watchAccess(n,until);
      }
      if(current(n))await poll(n,turn,until);
    }catch(e){if(current(n))fail(e);}
  }

  if(studio){
    if(flow)box.dataset.empty="pending";
    question(false,true);
  }
  else{
    box.dataset.empty="pending";
    show(t("Loading files…","正在读取文件…"));
  }
  turns().onchange=e=>start("",null,e.target.value);
  el("#rawWorkspace").onclick=()=>{
    if(!studio){
      const select=el("#rawJobs");
      (select.hidden||select.disabled?el("#rawFile"):select).focus();
      return;
    }
    if(previous)box.classList.toggle("rawEditing");
    tabs();
    el("#rawQuestion")?.focus();
  };
  el("#rawJobs").onchange=e=>{
    if(flow?.busyNow())return;
    const next=e.target.value;
    if(!files.some(([until,uid])=>uid===next&&until*1000>Date.now())){
      filePicker();
      warn(t("That file expired. Upload it again to use it.","所选文件已过期，如需使用请重新上传。"));
      return;
    }
    id=next;
    filePicker();
    draft=flow?.read(id)||"";
    if(draft)mode="local";
    onRevision(id);
    el("#rawFile").value="";
    el("#rawDelete").disabled=false;
    restoring=!!draft;
    start("",null,draft?flow.parent(id):"");
  };
  el("#rawDelete").onclick=async()=>{
    if(!id||!confirm(t("Delete this revision, its questions and reports?","删除这个版本及关联提问与报告？")))return;
    const n=++serial;
    draft="";
    resetView();
    el("#rawDelete").disabled=true;
    show(t("Removing…","正在移除…"));
    try{
      const result=await request(path()+"/delete",json({}));
      if(!current(n))return;
      const jobs=await request("");
      if(!current(n))return;
      id="";
      el("#rawFile").value="";
      list(jobs);
      blank(!jobs.ids.length);
      show(result.pending?t("Access blocked · cleanup pending","已禁止读取，等待清理"):t("Deleted","已删除"));
    }catch(e){if(current(n))fail(e);}
  };
  function upload(f,fromWeekly=false){
    if(!f||flow?.busyNow())return;
    const ext=f.name.split(".").pop().toLowerCase();
    if(f.size>fileMiB*1024**2||!["csv","xlsx"].includes(ext)){
      const message=!["csv","xlsx"].includes(ext)?t("Choose a CSV or XLSX file.","请选择 CSV 或 XLSX 文件。"):
        t(`This file is too large. Keep it under about ${Math.floor(fileMiB*1024**2/1e6)} MB (${fileMiB} MiB) or split by complete periods.`,
          `文件太大了。单个文件上限约 ${Math.floor(fileMiB*1024**2/1e6)} MB（${fileMiB} MiB），可按完整周期拆分后再上传。`);
      if(fromWeekly)return message;
      warn(message);
      el("#rawFile").value="";
      return;
    }
    if(id)draft="";
    id=crypto.randomUUID();
    flow?.upload(id,f.name,f,fromWeekly);
    if(draft)flow?.save(id,draft,null);
    filePicker();
    el("#rawDelete").disabled=true;
    start("/upload/"+ext+"?prepare=true",{method:"POST",body:f,headers:{"Content-Type":"application/octet-stream"}});
  }
  el("#rawFile").onchange=e=>upload(e.target.files[0]);
  el("#rawDrop").ondragover=e=>e.preventDefault();
  el("#rawDrop").ondrop=e=>{
    e.preventDefault();
    if(e.dataTransfer.files.length!==1){
      warn(t("Drop one file at a time.","请每次拖入一个文件。"));
      return;
    }
    upload(e.dataTransfer.files[0]);
  };
  request("").then(data=>{
    if(serial||!box.isConnected)return;
    id=revision?(data.ids.includes(revision)?revision:""):(data.ids[0]||"");
    list(data);
    if(id){
      if(flow){draft=flow.read(id);if(draft)mode="local";}
      else if(id===revision)draft=input;
      else draft="";
      if(flow&&draft)restoring=true;
      start("",null,flow&&draft?flow.parent(id):id===revision?turn:"");
    }else{
      blank(!data.ids.length);
      show(revision?t("This revision is unavailable. Select a file to continue.","当前版本已不可用，请重新选择文件。"):"");
    }
  }).catch(e=>{
    if(!serial){
      box.dataset.empty="false";
      fail(e);
    }
  });
}
