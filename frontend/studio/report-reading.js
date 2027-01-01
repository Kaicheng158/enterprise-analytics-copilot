// Present only the language pairs and calculation results supplied for this report.
// A saved turn may predate this view. Unknown notes remain readable as written.
import {esc,t} from "./views.js";
import {glyph} from "./orbit.js";
import {label} from "./table-labels.js";
import {itemRanking,rankingScope} from "./chart-policy.js";

// Keep exact decimal strings in the table, downloadable rows and source evidence.
// Use integer arithmetic so presentation rounding never changes a comparison.
export function readable(input){
  const s=String(input??"—");
  if(!/^-?(?:0|[1-9]\d*)(?:\.\d+)?$/.test(s))return s;
  const [whole,dec=""]=s.replace(/^-/,"").split(".");
  const comma=x=>x.replace(/\B(?=(\d{3})+(?!\d))/g,",");
  const sign=s.startsWith("-")?"-":"";
  if(dec.length<=4)return sign+comma(whole)+(dec?"."+dec:"");
  const digits=whole==="0"?Math.min(dec.length,Math.max(2,dec.search(/[1-9]/)+2)):2;
  const round=(BigInt(whole+dec.slice(0,digits))+(dec[digits]>="5"?1n:0n)).toString().padStart(digits+1,"0");
  const frac=round.slice(-digits).replace(/0+$/,"");
  return (/[1-9]/.test(dec.slice(digits))?"≈":"")+sign+comma(round.slice(0,-digits))+(frac?"."+frac:"");
}

function shown(text,panels){
  // Format only numeric results, never numbers embedded in customer or product names.
  const values=new Set(),names=[];
  for(const p of panels)for(const [key,v] of p.rows){
    if(v!=null)values.add(String(v));
    names.push(String(key));
  }
  return String(text).split(/(-?\d+(?:\.\d+)?)/g).map(s=>{
    if(!values.has(s)||names.some(name=>name.includes(s)))return esc(s);
    const short=readable(s);
    return short===s?esc(s):`<span class="reportNumber" title="${esc(s)}">${esc(short)}</span>`;
  }).join("");
}

// Only the server interprets scope. These localized descriptions are for display,
// never inserted into a question or used to reconstruct an analysis request.
export function focusRange(r){
  if(forecastGuide(r)&&r.guide_scope)return t(...r.guide_scope);
  return r?.focus?.scope?t(...r.focus.scope):"";
}

// Only explicit server attribution distinguishes a local decision from an
// older comparison or a model-backed report that used a specialist tool.
export function localComparison(r){
  return r?.topic==="comparison"&&r.focus?.local===true&&!r.planning;
}

// A method answer has explicit local attribution. An ordinary forecast,
// a model plan or a turn with unknown measurements must never qualify.
export function forecastGuide(r){
  return r?.topic==="forecast"&&r.guidance==="forecast-method-v1"&&
    !Object.hasOwn(r,"planning")&&!Object.hasOwn(r,"focus")&&
    (!Object.hasOwn(r,"guide_scope")||(Array.isArray(r.guide_scope)&&r.guide_scope.length===2&&
      r.guide_scope.every(x=>typeof x==="string"&&x.trim())))&&
    ["gross","net","sales"].includes(r.context?.metric)&&
    Array.isArray(r.insights)&&r.insights.length>0&&r.insights.every(pair=>
      Array.isArray(pair)&&pair.length===2&&pair.every(s=>typeof s==="string"&&s.trim()))&&
    Array.isArray(r.panels)&&r.panels.length<=2&&r.panels.every((p,i)=>
      p?.by==="method"&&p.metric===(i?"wape_":"mae_")+r.context.metric&&
      p.groups===4&&Array.isArray(p.rows)&&p.rows.length===4&&p.rows.every(row=>
        Array.isArray(row)&&["last","mean7","week","weekday8"].includes(row[0])&&
        typeof row[1]==="string"&&/^\d+(?:\.\d+)?$/.test(row[1])&&Number.isSafeInteger(row[2])&&row[2]>0&&row[2]<=84));
}

export function reportSource(r){
  if(forecastGuide(r))return t("Forecast advice · Local analysis · No model call or quota used",
    "预测方法建议 · 本机分析 · 未调用模型，不扣次数");
  if(localComparison(r))return t("Local analysis · No model call","本机分析 · 未调用模型");
  return r?.planning?.provider==="deepseek"?t("Planned by DeepSeek · Calculated locally","DeepSeek 规划 · 本机计算"):"";
}

export function focusDescription(r){
  if(forecastGuide(r))return [t("Forecast methods","预测方法"),label(r.context.metric),focusRange(r)].filter(Boolean).join(" · ");
  const focus=r.focus||r.panels?.[0];
  if(!focus)return "";
  const panel=r.panels?.find(p=>p.metric===focus.metric&&p.by===focus.by);
  const rank=itemRanking(panel);
  if(focus.pulse){
    const mode=focus.pulse==="gap"?t("Imported totals","导入合计"):
      focus.pulse==="snapshot"?t("Two observations","两次观测"):t("7 days vs prior 7","最近 7 天与之前 7 天");
    return [label(focus.by),label(focus.metric),mode,focusRange(r),rankingScope(panel)].filter(Boolean).join(" · ");
  }
  const direction=["month","quarter","year"].includes(focus.by)?t("Trend","趋势"):
    panel?.groups===1||rank?"":
    focus.order==="low"?t("Lowest","最低"):focus.order==="high"?t("Highest","最高"):"";
  const range=focusRange(r)||(rank||r.ranking_limits?.length?"":t("Full dataset","全部已导入数据"));
  return [label(focus.by),label(focus.metric),direction,range,rankingScope(panel)]
    .filter(Boolean).join(" · ");
}

// Use a closed vocabulary. A display name, question or cell can contain private text.
export function followupIdeas(r){
  if(forecastGuide(r))return [
    t("Why this method?","为什么推荐这个方法？"),
    t("How can I validate it?","如何验证？"),
    r.context.metric==="net"?t("What about gross sales?","换成正向销售额呢？"):t("What about net sales?","换成净交易额呢？"),
    t("What about seasonality?","季节性呢？"),
    ...(r.resume_items===true?[t("Which product has the highest sales?","哪个商品销售额最高？")]:[])
  ];
  const basis=r.focus||r.panels?.[0];
  if(!basis||["month","quarter","year"].includes(basis.by))return [];
  const available=new Set(r.panels.filter(p=>p.by===basis.by).map(p=>p.metric));
  if(basis.pulse){
    if(basis.pulse==="gap")return [];
    const ideas=[basis.order==="low"?t("Which products drove the increase?","哪些商品拉动了增长？"):
      t("Which products are dragging us down?","哪些商品拖累了业绩？")];
    if(basis.paired)ideas.unshift(t("Was it just one day?","是偶发还是持续的？"));
    if(basis.can_exclude)ideas.push(t("Exclude it","排除它"));
    if(basis.metric!=="sales")ideas.push(t("Prioritize revenue","优先看销售额"));
    if(basis.metric!=="profit"&&available.has("profit"))ideas.push(t("Prioritize profit","优先看利润"));
    return ideas;
  }
  const ideas=[t("Why?","为什么？")];
  if(basis.metric!=="profit"&&available.has("profit")){
    ideas.push(t("What if we prioritize profit?","如果优先考虑利润呢？"));
  }else if(!["units","observed_units"].includes(basis.metric)&&
           (available.has("units")||available.has("observed_units"))){
    ideas.push(t("What if we prioritize units sold?","如果优先考虑销量呢？"));
  }
  if(basis.by==="item"&&basis.metric!=="net"&&available.has("net")){
    ideas.push(t("What if we prioritize net sales?","如果优先考虑净交易额呢？"));
  }
  if(basis.by==="item"&&ideas.length<3&&Array.isArray(r.inquiry)&&
      r.inquiry.some(([en])=>en.startsWith("Transaction check · "))&&
      !r.inquiry.some(([en])=>/^(Meets all criteria · |No product meets all criteria\.|The combined ranking is unverified\.)/.test(en))){
    ideas.push(t("What are the risks?","风险有哪些？"));
  }else if(basis.by==="item"&&basis.metric!=="return_pct"&&available.has("return_pct")&&ideas.length<3){
    ideas.push(t("Which product has the highest reversal rate?","哪个商品的冲销率最高？"));
  }
  if(basis.by==="item"&&basis.can_undo===true){
    ideas.push(t("Undo the last exclusion","撤销上次排除"));
  }else if(basis.by==="item"&&basis.can_pair===true){
    ideas.push(basis.metric==="units"
      ?t("Compare the previous top two by net sales","只看上轮前两名，改按净交易额比较")
      :t("Compare the previous top two by units","只看上轮前两名，改按销量比较"));
  }
  if(basis.can_consult===true&&basis.by==="item"){
    ideas.push(t("How should I forecast sales?","怎么预测销售额？"));
  }
  return ideas;
}

// Group only the server's known product checks. Unknown notes retain their
// original wording and position among the limits.
function checkTitle([en]){
  if(en.startsWith("Previous ranking by "))return t("Ranking change","排名变化");
  if(en.startsWith("Transaction check · "))return t("Transaction check","交易核对");
  if(en.startsWith("Decision check · "))return t("Decision check","决策对照");
  if(en.startsWith("Risk check · "))return t("Risk check","风险核对");
  if(en.startsWith("Weekday check · "))return t("Weekday check","同星期复核");
  if(en.startsWith("Recheck · "))return t("Recheck","复核");
  if(en.startsWith("Trade-off · "))return t("Trade-off","目标冲突");
  if(en.startsWith("Sales bridge · "))return t("Sales bridge","量价拆解");
  if(en.startsWith("Margin check · "))return t("Margin check","利润核算");
  if(en.startsWith("Reconciliation · "))return t("Reconciliation","变动核对");
  if(en.startsWith("Scope breakdown · "))return t("Same scope, another view","同范围分组");
  if(en.startsWith("Breakdown withheld · "))return t("Coverage gap","分组待核");
  if(en.startsWith("Cross-check · "))return t("Cross-check","同步核对");
  if(en.startsWith("Price · "))return t("Price","价格关系");
  if(en.startsWith("Seasonality · "))return t("Seasonality","季节性");
  if(/^(Among demand leaders,|Across all products with sales,|Loss check withheld\.|Profit and units cover |No positive unit totals to check\.)/.test(en))
    return t("Loss check","亏损筛查");
  if(/^(Meets all criteria · |No product meets all criteria\.|The combined ranking is unverified\.)/.test(en))
    return t("Combined criteria","综合条件");
  return "";
}
const isAdvice=pair=>!checkTitle(pair)&&/^(Next check · |Defer investment |Check costs and reversals for |For |Shortlist |This ranking alone |No positive |There is no unique leader)/.test(pair[0]);
export function hasBrief(r){
  return forecastGuide(r)||(r?.topic==="comparison"&&!!reportSource(r)&&r.insights?.length>0&&!!r.panels?.length);
}

// Accept only the requested, freshly reauthorized turn. Do not serialize
// internal metadata, source names or any other question from history.
export function briefText(snapshot,turn,now=Date.now()){
  const r=snapshot?.reply;
  const matches=snapshot?.turns?.filter(([key])=>key===turn);
  if(!turn||!hasBrief(r)||r.turn!==turn||!(r.until*1000>now)||matches?.length!==1)throw Error("Unavailable");
  if(forecastGuide(r))return [t("Forecast method advice","预测方法建议"),matches[0][1],focusDescription(r),
    ...r.insights.map(pair=>t(...pair)),reportSource(r)].join("\n\n")+"\n";
  const [main,...notes]=r.insights;
  const advice=notes.find(isAdvice);
  const findings=notes.filter(checkTitle);
  const limits=notes.filter(n=>n!==advice&&!findings.includes(n)&&!n[0].startsWith("Comparing "));
  const comparisons=notes.filter(n=>n[0].startsWith("Comparing "));
  const checks=Object.entries(r.issues||{}).filter(([,v])=>v>0).map(([key,n])=>label(key)+" ("+n+")");
  if(r.sources?.some(s=>"list" in s.fields))checks.push(costAssumptions(r));
  const basis=[focusDescription(r),r.rows+t(" rows"," 行"),r.currency==="¤"?t("Currency unspecified","币种未注明"):r.currency]
    .filter(Boolean).join(" · ");
  const section=(name,lines)=>lines.length?[name,...lines].join("\n"):"";
  return [
    t("Analysis summary","分析摘要"),matches[0][1],basis,
    section(t("Key finding","核心结论"),[t(...main)]),
    section(t("Next step","行动建议"),advice?[t(...advice)]:[]),
    section(t("Additional findings","补充调查"),findings.map(n=>t(...n))),
    section(t("Key comparisons","关键对比"),comparisons.map(n=>t(...n))),
    section(t("Checks and limitations","检查与限制"),[...limits.map(n=>t(...n)),...checks]),
    reportSource(r)
  ].filter(Boolean).join("\n\n")+"\n";
}

export function costAssumptions(r){
  if(r?.issues?.charge_basis)
    return t("Verify additional charges before comparing costs and profit.","核实附加费用后再比较成本和利润。");
  if(r?.issues?.order_grain||r?.issues?.order_fee_basis)
    return t("Discounts reduce the list price. Costs and profit are withheld until order fees are verified.",
      "折扣按标价扣减。订单费用待核，暂不计算成本和利润。");
  return t("Discounts are fractional reductions. Costs per unit are multiplied by units sold. Each line total or order fee is counted once. Validate before relying on profit.",
    "折扣为扣减比例，单位成本按件计算，整行成本和整单费用各计一次。使用推算利润前请确认。");
}

// Make the decisions and risks scannable. Keep the original numeric checks
// in this report, without making another request or changing the text export.
function findingList(pairs){
  if(!pairs.length)return "";
  const groups=new Map();
  for(const pair of pairs){
    const title=checkTitle(pair),text=t(...pair),prefix=title+" · ";
    if(!groups.has(title))groups.set(title,[]);
    groups.get(title).push(text.startsWith(prefix)?text.slice(prefix.length):text);
  }
  const checks=[...groups].map(([title,lines])=>
    `<dt>${esc(title)}</dt><dd>${lines.map(esc).join("<br>")}</dd>`).join("");
  return `<dl class="reportFindings">${checks}</dl>`;
}

function investigation(findings){
  if(findings.length<4)return findingList(findings);
  const extra=findings.filter(([en])=>/^(Transaction check|Decision check|Recheck) · /.test(en));
  const primary=findings.filter(pair=>!extra.includes(pair));
  if(!extra.length||!primary.length)return findingList(findings);
  return `${findingList(primary)}<details class="reportArithmetic">
    <summary>${t("View calculations","查看计算过程")} · ${extra.length}</summary>
    ${findingList(extra)}
  </details>`;
}

export function reading(r){
  if(forecastGuide(r)){
    const [[title,lead],...notes]=r.insights.map(pair=>{
      const line=t(...pair),pos=line.indexOf(" · ");
      return pos>0?[esc(line.slice(0,pos)),esc(line.slice(pos+3))]:[t("Forecast methods","预测方法"),esc(line)];
    });
    const details=notes.map(([heading,body])=>`<dt>${heading}</dt><dd>${body}</dd>`).join("");
    return {summary:`<section class="reportReading"><div><h3>${title}</h3><p>${lead}</p></div></section>
      ${details?`<dl class="reportFindings">${details}</dl>`:""}`,detail:""};
  }
  const pairs=reportSource(r)&&r.topic==="comparison"?r.insights||[]:[];
  const [main,...notes]=pairs;
  if(!main)return {summary:"",detail:""};
  // Stable prefixes from live_evidence.execute identify the decision and comparisons.
  // They only affect placement. No free-form claim is synthesized or dropped.
  const decision=notes.find(isAdvice);
  const findings=notes.filter(checkTitle);
  const context=notes.filter(pair=>pair!==decision&&!findings.includes(pair));
  const contrast=context.filter(([en])=>en.startsWith("Comparing "));
  const limits=context.filter(pair=>!contrast.includes(pair));
  // A short "why?" follow-up should make its comparison visible on first read.
  // Keep the same evidence and the full caveat in the expanded panel.
  const driver=r.focus?.followup&&!decision&&contrast.length&&
    limits.some(([en])=>en.startsWith("These are associations."))?contrast[0]:null;
  const lead=shown(t(...main),r.panels);
  const advice=decision?shown(t(...decision),r.panels):"";
  const quick=limits.filter(([en])=>!en.startsWith("These are associations.")&&!en.startsWith("Units measure "));
  const demand=notes.some(([en])=>en.startsWith("Units measure "));
  const summary=`<section class="reportReading${decision||driver?" withDecision":""}">
    <div><h3>${t("Key finding","核心结论")}</h3><p>${lead}</p>
    ${demand?`<small>${t("Units reflect demand. Individual preferences remain unknown.","销量反映需求，无法据此判断个人偏好。")}</small>`:""}</div>
    ${decision?`<div class="reportDecision"><h3>${t("Next step","行动建议")}</h3><p>${advice}</p></div>`:""}
    ${driver?`<div class="reportContrast"><h3>${t("Observed difference","关键差异")}</h3>
      <p>${shown(t(...driver),r.panels)}</p>
      <small>${t("This association alone cannot establish a cause.","这项对比只能说明关联，不能确定原因。")}</small></div>`:""}
    </section>
    ${investigation(findings)}
    ${quick.map(pair=>`<p class="reportGap">${esc(t(...pair))}</p>`).join("")}`;
  const detail=`<div class="reportContext">
    ${contrast.length?`<h3>${t("Key comparisons","关键对比")}</h3>
      ${contrast.map(pair=>`<p>${shown(t(...pair),r.panels)}</p>`).join("")}`:""}
    ${limits.filter(pair=>!quick.includes(pair)).map(pair=>`<p class="reportLimit">${esc(t(...pair))}</p>`).join("")}
    </div>`;
  return {summary,detail};
}

export function review(r){
  const relevant=r.topic==="brief"?r.sections.flatMap(s=>[s.report,s.extra?.report].filter(Boolean)):[r];
  const issues=new Map();
  for(const piece of relevant)for(const [key,n] of Object.entries(piece.issues||{})){
    if(n>0)issues.set(key,n);
  }
  const derived=relevant.some(piece=>piece.sources?.some(s=>"list" in s.fields));
  const short={
    cached:t("Saved formula results","公式缓存值"),
    volume_gap:t("Quantity discrepancies","数量差异"),
    price_gap:t("Price discrepancies","金额差异")
  };
  const names=[...issues].map(([key,n])=>short[key]?short[key]+(r.topic==="brief"?"":" × "+n):label(key));
  if(derived)names.push(t("Verify cost and discount assumptions","请核对成本和折扣假设"));
  return names.length?`<span class="reportReview">${glyph("checks",15)}${esc(names.join(" · "))}</span>`:"";
}

export function reportMenu(hasRows,withBrief=false,report=null){
  const result=(id,fmt)=>`<button type="button" id="${id}" data-format="${fmt.toLowerCase()}">${glyph("table",15)}${fmt}</button>`;
  return `<details id="reportDownloads"><summary>${glyph("download",15)}${t("Export report","导出报告")}${glyph("down",14)}</summary>
    <div class="reportChoices">
      ${hasRows||(withBrief&&forecastGuide(report))?`<strong>${t("This report","当前报告")}</strong>
        ${withBrief?`<div><button type="button" id="saveBrief" data-format="txt">${glyph("reports",15)}${t("Report summary · TXT","报告摘要 · TXT")}</button></div>`:""}
        ${hasRows?`<div>${result("saveCSV","CSV")}${result("saveTSV","TSV")}${result("saveJSON","JSON")}</div>`:""}`:""}
      <strong>${t("All saved reports for this file","当前文件的全部已保存报告")}</strong>
      <div data-slides></div>
    </div></details>`;
}
