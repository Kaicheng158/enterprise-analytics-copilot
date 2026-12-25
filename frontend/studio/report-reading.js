// Present only the language pairs and calculation results supplied for this report.
// A saved turn may predate this view. Unknown notes remain readable as written.
import {esc,t} from "./views.js";
import {glyph} from "./orbit.js";
import {label} from "./table-labels.js";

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
  return r?.focus?.scope?t(...r.focus.scope):"";
}

export function focusDescription(r){
  const focus=r.focus||r.panels?.[0];
  if(!focus)return "";
  const direction=["month","quarter","year"].includes(focus.by)?t("Trend","趋势"):
    focus.order==="low"?t("Lowest","最低"):focus.order==="high"?t("Highest","最高"):"";
  return [label(focus.by),label(focus.metric),direction,focusRange(r)||t("Full dataset","全部已导入数据")]
    .filter(Boolean).join(" · ");
}

// Use a closed vocabulary. A display name, question or cell can contain private text.
export function followupIdeas(r){
  const basis=r.focus||r.panels?.[0];
  if(!basis||["month","quarter","year"].includes(basis.by))return [];
  const available=new Set(r.panels.filter(p=>p.by===basis.by).map(p=>p.metric));
  const ideas=[t("Why?","为什么？")];
  if(basis.metric!=="profit"&&available.has("profit")){
    ideas.push(t("What if we prioritize profit?","如果优先考虑利润呢？"));
  }else if(!["units","observed_units"].includes(basis.metric)&&
           (available.has("units")||available.has("observed_units"))){
    ideas.push(t("What if we prioritize units sold?","如果优先考虑销量呢？"));
  }
  return ideas;
}

export function reading(r){
  const live=r.planning?.provider==="deepseek";
  const pairs=live&&r.topic==="comparison"?r.insights||[]:[];
  const [main,...notes]=pairs;
  if(!main)return {summary:"",detail:""};
  // Stable prefixes from live_evidence.execute identify the decision and comparisons.
  // They only affect placement. No free-form claim is synthesized or dropped.
  const decision=notes.find(([en])=>/^(For |Shortlist |This ranking alone |No positive |There is no unique leader)/.test(en));
  const context=notes.filter(pair=>pair!==decision);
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

export function reportMenu(hasRows){
  const result=(id,fmt)=>`<button type="button" id="${id}" data-format="${fmt.toLowerCase()}">${glyph("table",15)}${fmt}</button>`;
  return `<details id="reportDownloads"><summary>${glyph("download",15)}${t("Export report","导出报告")}${glyph("down",14)}</summary>
    <div class="reportChoices">
      ${hasRows?`<strong>${t("This report","当前报告")}</strong>
        <div>${result("saveCSV","CSV")}${result("saveTSV","TSV")}${result("saveJSON","JSON")}</div>`:""}
      <strong>${t("All saved reports for this file","当前文件的全部已保存报告")}</strong>
      <div data-slides></div>
    </div></details>`;
}
