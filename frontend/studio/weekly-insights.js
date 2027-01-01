import {esc,money,t} from "./views.js";
import {glyph} from "./orbit.js";

// Values come from the full scan. The product preview and raw samples are
// deliberately bounded and must never supply a denominator or a ranking.
const signed=v=>(v>0?"+":"")+money(v);
const pair=v=>Array.isArray(v)&&v.length===2&&v.every(Number.isSafeInteger);
const validSeries=v=>pair(v?.net)&&Number.isSafeInteger(v.delta)&&v.delta===v.net[1]-v.net[0];
const product=v=>validSeries(v)&&typeof v.sku==="string"&&pair(v.refunds)&&v.refunds.every(a=>a>=0)
  &&Array.isArray(v.present)&&v.present.length===2&&v.present.every(a=>typeof a==="boolean");
function rate(row){
  const v=row.growth;
  if(row.net[0]<=0||typeof v!=="string"||!(/^-?\d+\.\d{2}$/).test(v))return "";
  if(Number(v)===0)return row.delta===0?"0.00%":row.delta>0?
    t("Up &lt;0.01%","上升不足 0.01%"):t("Down &lt;0.01%","下降不足 0.01%");
  return (row.delta>0?"+":"")+v+"%";
}
function share(amount,total){
  const p=(BigInt(amount)*10000n+BigInt(total)/2n)/BigInt(total);
  if(p===10000n&&amount<total)return "&gt;99.99%";
  return p===0n?"&lt;0.01%":money(p)+"%";
}

function metric(title,series){
  if(!series)return `<div><span>${title}</span><b>—</b><small>${t("No records left in one or both weeks.","剔除后至少有一周没有记录。")}</small></div>`;
  const change=rate(series);
  return `<div><span>${title}</span><b>${change||signed(series.delta)}</b>
    <small>${money(series.net[0])} → ${money(series.net[1])}</small>
    ${!change?`<small>${t("Amount change only. No valid rate.","只显示金额差，无法计算变化率。")}</small>`:""}</div>`;
}

// Match by the server's original row number in this sheet only. Do not fall
// back to an unfiltered sample when a referenced row isn't available.
function sample(item,source,table,reversals=false){
  if(!source||!table)return "";
  const refs=reversals?item.refundRows:item.rows;
  const rows=Array.isArray(refs)?source.rows?.filter(r=>refs.includes(r[0])):[];
  if(!rows?.length)return `<small>${t("Open the source sheet to check this product.","请在原始工作表中核对该商品。")}</small>`;
  const title=reversals?t("Check reversal rows","核对冲销原行"):t("View source rows","查看原行");
  return `<details class="opProof"><summary>${title} · ${rows.length}</summary>
    <p>${esc(source.sheet)} · ${esc(item.sku)} · ${reversals?t("Largest reversal from each week with reversals","各周有冲销时，展示当周金额最大的一笔"):t("Selected rows only","仅显示部分原行")}</p>
    ${table(["#",...source.columns],rows)}</details>`;
}

function movers(items,source,table){
  const top=items.filter(product).filter(r=>r.delta!==0).slice(0,3);
  if(!top.length)return "";
  const largest=Math.max(...top.map(r=>Math.abs(r.delta)));
  return `<div class="opMovers"><h4>${t("Largest changes in net amount","净交易额变动最大的商品")}</h4>
    ${top.map(item=>{
      const width=Math.abs(item.delta)/largest*98;
      const values=item.net.map((v,i)=>item.present[i]?money(v):t("No records","无记录"));
      return `<div class="opMover"><div><b>${esc(item.sku)}</b><small>${values.join(" → ")}</small></div>
        <svg aria-hidden="true" viewBox="0 0 200 16" preserveAspectRatio="none">
          <path d="M0 8H200" stroke="#e5ecf4"/><path d="M100 0V16" stroke="#aabace"/>
          <rect x="${item.delta<0?100-width:100}" y="3" width="${width}" height="10" rx="3" fill="${item.delta<0?"#dc8b5d":"#5885ba"}"/>
        </svg><strong>${signed(item.delta)}</strong>
        ${sample(item,source,table)}</div>`;
    }).join("")}
    ${top.some(item=>item.present.includes(false))?`<small>${t("Changes use recorded amounts only. An absent row does not prove zero sales.","差额只统计有记录的金额，某周未出现不代表该周销量为零。")}</small>`:""}</div>`;
}

export function transactionInsights(data,source,table,canReview=false){
  const s=data?.investigation;
  if(!data?.transactions||s?.rule!=="signed-net-review-v1"||!validSeries(s)||data.weeks?.length!==2||
    !data.weeks.every((w,i)=>w.net===s.net[i]&&w.days>0)||!Array.isArray(s.reasons))return "";
  const {focus,adjusted}=s;
  const sums=focus&&product(focus)?focus.refunds[0]+focus.refunds[1]:0;
  if(focus&&(!sums||!Number.isSafeInteger(s.reversals)||s.reversals<sums))return "";
  const sku=focus?esc(focus.sku):"";
  const filtered=focus&&validSeries(adjusted)&&adjusted.net.every((v,i)=>v===s.net[i]-focus.net[i])?adjusted:null;
  const coverage=s.reasons.includes("coverage")||data.weeks.some(w=>w.days<7);
  const products=s.reasons.includes("products");
  const gaps=coverage||s.reasons.length>0;
  const fewerDays=filtered&&(!pair(filtered.days)||filtered.days.some(d=>d<7));
  const gapText=[coverage&&t("Missing dates","日期不完整"),products&&t("Product coverage changed","两周商品范围不同"),
    fewerDays&&t("Missing dates after exclusion","剔除后有日期缺少记录")].filter(Boolean).join(" · ");
  const heading=gaps?t("Compare recorded amounts only","本次仅对比已记录的净交易额"):
    s.delta===0?t("Net amount held steady","两周净交易额持平"):
    s.delta>0?t("Net amount rose","净交易额上升"):t("Net amount fell","净交易额下降");
  const reversed=filtered&&s.delta!==0&&filtered.delta!==0&&Math.sign(s.delta)!==Math.sign(filtered.delta);
  return `<section class="opInsight">
    <div class="opInsightTitle"><h3>${heading}</h3><small>${esc(data.weeks[0].week)} – ${esc(data.weeks[1].through)}</small></div>
    ${gaps||fewerDays?`<p class="opCaution">${esc(gapText)}${gapText?" · ":""}${t("Verify coverage before treating the difference as a trend.","请先核对覆盖范围，暂不能据此判断经营趋势。")}</p>`:""}
    <div class="opMetrics">
      ${metric(t("All products","全部商品"),s)}
      ${focus?metric(t("Excluding ","两周均剔除 ")+sku,filtered):""}
      ${focus?`<div><span>${sku}${t(" · share of reversals"," · 占两周冲销额")}</span>
        <b>${share(sums,s.reversals)}</b><small>${money(sums)} / ${money(s.reversals)}</small></div>`:""}
    </div>
    ${focus?`<div class="opFollowUp"><p>${glyph("analyze",16)}<b>${t("Check ","先核对 ")}${sku}</b>
        ${s.focusTies>1?t("One of the products tied for highest reversals.","该商品的两周冲销额并列最高。"):t("Largest reversal amount across both weeks.","该商品的两周冲销额最高。")}
        ${reversed?t("Removing this product reverses the direction of the observed change.","剔除该商品后，记录中的净额变化方向反转。"):""}
        ${t("Match the entries to orders before inferring a cause.","请对照订单核实，冲销原因尚未确认。")}</p>
        ${sample(focus,source,table,true)}</div>`:""}
    ${movers(s.drivers||[],source,table)}
    <div class="opInsightTools"><details><summary>${t("How this was calculated","计算依据")}</summary>
      <p>${t("Week two minus week one, divided by week one when positive. All selected rows in these weeks count, including products outside the preview.",
        "按第二周减第一周计算差额。第一周净额为正时，再用差额除以第一周净额。统计两周范围内的所有记录，包含预览以外的商品。")}</p>
      ${focus?`<p>${t("The comparison removes both sales and reversals for one product in both weeks. It does not change the file or establish causation. The reversal share uses absolute reversal amounts.",
        "模拟对照会从两周中同时剔除该商品的销售和冲销，原始记录保持不变。差异不能证明因果关系。冲销占比按冲销金额的绝对值计算。")}</p>`:""}
    </details>
    ${canReview?`<button type="button" class="opGoReview">${glyph("follow",15)}${t("Continue to review","进入跨周复盘")}</button>`:""}</div>
  </section>`;
}
