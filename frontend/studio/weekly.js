// Weekly checks use an independent, short-lived input. Never add a file,
// report or source row to project memory, drafts, URLs or model requests.
import {esc,t} from "./views.js";
import {mountJournal} from "./weekly-journal.js";
import {mountMonitor} from "./weekly-monitor.js";
import {mountReminder} from "./weekly-reminder.js";
import {automatic,choiceOf,mapEditor,provenance,sameChoice,watchNext} from "./weekly-fields.js";
import {glyph} from "./orbit.js";
import {advice,brief,reviewPanel,bindReview,requestNext} from "./weekly-review.js";

const columns=["RecordID","Date","Product","Quantity","SalesAmount","RefundAmount","NetVariableCost","Currency","Deadline"];
const zones=["Australia/Melbourne","Asia/Shanghai","UTC"];
const day=(iso,offset)=>new Date(Date.parse(iso+"T00:00:00Z")+86400000*offset).toISOString().slice(0,10);

export function weeklyTemplate(){
  const rows=Array.from({length:14},(_,i)=>["Demo-"+(i+1),day("2026-01-05",i),"Demo",10,"200.00","0.00","120.00","AUD","2026-01-21T12:00"]);
  return [columns,...rows].map(row=>row.join(",")).join("\r\n")+"\r\n";
}

const errors={
  coverage:["Use complete weeks with the same products, one row per day.","请核对三周商品范围，每个商品每天须有一行，缺日不能补零。"],
  period:["Use the next seven days. Review after the week closes.","请使用紧接着的七天，复盘时点须在第三周结束后。"],
  decision:["Enter an owner alias, decision and reason. Use at most two decimal places for the target.","请填写负责人代号、选择和理由。调整时需填写新计划，目标最多两位小数。"],
  execution:["Enter the action, its date in the review week and evidence reference.","请填写实际行动、决策后当周的行动日期和凭据编号。"],
  factors:["Record other influences or mark them unknown.","请记录其他影响因素，不确定时可填未知。"],
  unsaved:["Save or clear unfinished decision and action fields before reviewing.","还有未登记的决策或行动，请先登记或清空后再复盘。"],
  format:["Use UTF-8 CSV or an XLSX detail sheet. Replace formulas with verified values.","请使用 UTF-8 CSV 或 XLSX 中的明细表，将公式替换为核实过的数值。"],
  limit:["Keep up to 100 products, 2,000 rows including blanks and 64 characters per cell. Use a file up to 2 MiB (16 MiB expanded).","请限制在 100 个商品、含空白行 2,000 行以内，每格最多 64 个字符。文件限 2 MiB，解压后限 16 MiB。"],
  schema:["Check the header row and use a product detail sheet with dates, quantities and sales. The optional example shows the nine supported fields.","未识别到可用明细表。请检查前 20 行中的表头，至少提供商品、日期、发货件数和销售金额。示例中的九个表头仅供参考，顺序不限。"],
  duplicate:["Verify unique RecordID values and one row per product per day. Reconcile valid transactions before aggregating.","请核实记录号唯一、同商品同日仅一行，先核对合法交易再汇总。"],
  grain:["Check product codes, record IDs and shipped units. Aggregate to one row per product and day.","请检查商品编码、记录号和发货件数，按商品和经营日汇总，每日一行。"],
  date:["Check dates (YYYY-MM-DD) and keep two consecutive Monday–Sunday weeks.","请核对日期（YYYY-MM-DD），仅保留连续两个周一至周日。"],
  boolean:["Excel TRUE/FALSE is not a number or text entry. Check the source and enter verified values. Leave unknown costs or refunds blank. Do not substitute zero.","Excel 布尔值 TRUE/FALSE 不能当成数字或文本。请对照原表填写已核实的值。成本或退款未知时请留空，不要用 0 代替。"],
  money:["Use whole-line amounts to two decimal places. Enter SalesAmount on every row. Before-refund sales and settled refunds cannot be negative.","整行金额最多两位小数，销售额必填。退款前销售额及已结算退款均不能为负，请核实销售额口径。"],
  currency:["Use the same three-letter currency code for every row. Check the source before converting.","请统一填写同一三字母币种代码，换算前先核实原表。"],
  deadline:["Use one local deadline per product (YYYY-MM-DDTHH:MM) or leave it blank. Check clock changes.","每种商品请填同一当地截止时间（YYYY-MM-DDTHH:MM）或留空，并核实夏令时。"],
  confirm:["Confirm the refund basis and business time zone. Choose an unambiguous time after the second week.","请确认退款口径和业务时区，选择第二周结束后无歧义的时间。"],
  expired:["This check expired. Choose the file again and reconfirm the scope.","本次检查已过期，请重新选取文件并确认范围。"],
  changed:["The project, file or calculation changed. Reopen the project, select the file and confirm the scope again.","项目、文件或计算版本已变，请重新打开项目、选择文件并确认范围。"],
  busy:["Another check is running. Wait for it to finish, then retry.","有其他检查正在运行，请稍后重试。"],
  resource:["The check could not finish. Retry later or select fewer products and reconfirm the scope.","未能完成检查。请稍后重试，或缩小商品范围并重新确认。"]
};

export function weeklyError(e,op){
  if([401,403,404].includes(e?.status))return t("Reopen the project and verify access before choosing the file again.","请重新打开项目、核对访问权限，再选择文件。");
  const key=e?.code?.replace(/^weekly_/,"");
  const mapped=/^mapped_date:([D-G]):([A-Z]|A[A-Z]|B[A-L])([1-9][0-9]{0,3})$/.exec(key);
  if(mapped&&+mapped[3]>=2&&+mapped[3]<=2001){
    const cell=mapped[2]+mapped[3],field=columns[mapped[1].charCodeAt(0)-65];
    return (op==="followup"?t("Week three · ","第三周 · "):"")+t(
      `${cell} (${field}) is a date or time. Check the column match or select a corrected file.`,
      `原表 ${cell}（${field}）是日期或时间，请核对列匹配或选择订正文件。`);
  }
  const ref=/^date_measure:([D-G])([1-9][0-9]{0,3})$/.exec(key);
  if(ref&&+ref[2]>=2&&+ref[2]<=2001){
    const cell=ref[1]+ref[2],field=columns[ref[1].charCodeAt(0)-65];
    const source=op==="followup"?t("Week three · ","第三周 · "):"";
    return source+t(`${cell} (${field}) contains an Excel date or time. Verify the source, enter a number and reselect the corrected file.`,
      `${cell}（${field}）为 Excel 日期或时间。请核对原始记录，填入真实数值后重新选择订正文件。`);
  }
  if(Object.hasOwn(errors,key))return t(...errors[key]);
  return t("Could not verify this check. Verify project access and reselect the spreadsheet.","未能核实检查结果，请确认项目权限，再重新选择原表。");
}

function save(text,name,type){
  const url=URL.createObjectURL(new Blob([text],{type}));
  const a=document.createElement("a");
  a.href=url;a.download=name;
  try{a.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),30000);}
}

function grid(headers,rows,caption){
  return `<div class="wkGrid" tabindex="0" role="region" aria-label="${esc(caption)}">
    <table><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(row=>`<tr>${row.map(cell=>`<td>${esc(cell??"—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

const weeks=s=>`${t("Prior week","上周")} ${esc(s.start)} – ${day(s.start,6)} · ${t("Current week","本周")} ${day(s.start,7)} – ${esc(s.end)}`;
const source=s=>[s.sheet,s.revision,s.currency,t(s.products+" products",s.products+" 种商品"),t(s.rows+" rows",s.rows+" 行")].map(esc).join(" · ");
const sale=basis=>basis==="gross"?t("SalesAmount before refunds","SalesAmount 未扣退款"):t("SalesAmount after refunds","SalesAmount 已扣退款");
const formula=(basis,s)=>t("Contribution","贡献额")+" = SalesAmount"+(basis==="gross"?" − RefundAmount":"")+
  (s?.sourceMapping?.costMode==="unit"?" − (Quantity × NetVariableCost)":" − NetVariableCost");
const definitions=m=>m?.costMode==="unit"?t(
  "Use shipped units and discounted sales. Refunds belong to their settlement day. Cost is per shipped unit, including fulfilment less recoveries. Fixed costs are excluded.",
  "销量按发货件数，销售额按折后整行金额，退款归结算日。成本列按每件净变动成本乘以发货件数，含履约成本并扣除回收，不含固定成本。"):t(
  "Quantity counts shipped units. SalesAmount is the discounted line total. RefundAmount covers refunds settled that day. NetVariableCost includes fulfilment less recovered costs for the entire line. Contribution excludes fixed costs.",
  "销量按发货件数计算。销售额取整行折后金额，退款归入结算日。净变动成本取整行合计，含履约成本，已抵扣回收成本。贡献额未扣固定成本。");
function rules(){
  return `<details class="wkRules"><summary>${t("How this check works","查看筛查规则")}</summary>
    <p>${t("Risk · Top two by current units including ties, at least 100 units and contribution ≤ −100. Impact is the loss magnitude.",
      "风险 · 本周销量前两名含并列，销量至少 100 件且贡献额 ≤ −100，影响额为亏损绝对值。")}</p>
    <p>${t("Opportunity · Both contributions positive, prior units above zero, units up ≥ 20% and contribution up ≥ 100. Impact is the contribution increase.",
      "机会 · 两周贡献额均为正，上周销量大于零，销量增长至少 20% 且贡献额增加至少 100，影响额为贡献增量。")}</p>
    <p>${t("Up to three findings. Open deadlines within 48 hours come first, then impact, deadline and product code. These trial thresholds apply to this check only.",
      "最多展示三项。尚未截止且 48 小时内到期的优先，再按影响额、截止时间和商品编码排序。试验阈值仅适用于本次筛查。")}</p>
  </details>`;
}

export function weeklyForm(s){
  return `<form id="weeklyScope" autocomplete="off">
    <h3>${t("Confirm two full weeks","确认两个完整经营周")}</h3>
    <div class="wkPeriod"><span>${t("Prior week","上周")} <b>${esc(s.start)} – ${day(s.start,6)}</b></span><span>${t("Current week","本周")} <b>${day(s.start,7)} – ${esc(s.end)}</b></span></div>
    <p>${source(s)}</p>
    ${s.sourceMapping?`<div class="wkMapped">${provenance(s.sourceMapping)}
      <button type="button" class="link" id="weeklyEdit">${glyph("edit",15)}${t("Edit matches","修改匹配")}</button></div>
      ${s.sourceMapping.cols[5]===null||s.sourceMapping.cols[6]===null?`<p class="wkCaution">${t(
        "Unknown costs or required refunds prevent contribution checks. Missing values stay unknown.",
        "缺少净变动成本或应扣退款时，相关贡献额无法核实，缺失项不会按零计算。")}</p>`:""}`:""}
    <details><summary>${t("Check the first row","核对首行记录")}</summary>
      ${grid(columns,[s.sample],t("First row","首行记录"))}</details>
    <div class="wkFields">
      <label>${t("Sales basis","销售额口径")}
        <select id="weeklyBasis" required><option value="">${t("Choose a basis","请选择")}</option>
          <option value="gross">${sale("gross")}</option><option value="net">${sale("net")}</option></select></label>
      <label>${t("Business time zone","业务时区")}
        <select id="weeklyZone" required><option value="">${t("Choose a zone","请选择")}</option>
          ${zones.map(z=>`<option>${z}</option>`).join("")}</select></label>
      <label>${t("Decision time after week two","第二周结束后的决策时点")}
        <input id="weeklyAsOf" required type="datetime-local" min="${day(s.end,1)}T00:00"></label>
    </div>
    <p>${definitions(s.sourceMapping)}</p><strong id="weeklyFormula" aria-live="polite"></strong>
    ${rules()}
    <label class="wkConsent"><input id="weeklyConfirm" required type="checkbox">
      ${t("I confirm these dates, currency, amounts, deadlines and definitions for this file.",
          "我已核对本次文件的日期范围、币种、金额、截止时间和计算口径。")}</label>
    <button id="weeklyCheck" type="submit" class="primary">${t("Confirm and check","确认并检查")}${glyph("right",16)}</button>
  </form>`;
}

const gaps={
  days0:["Prior week incomplete","上周缺日"],days1:["Current week incomplete","本周缺日"],
  cost0:["Prior cost missing","上周缺成本"],cost1:["Current cost missing","本周缺成本"],
  refund0:["Prior refund missing","上周缺退款"],refund1:["Current refund missing","本周缺退款"],
  rank:["Rank unavailable","排名待核"],deadline:["Deadline unknown","截止时间待核"]
};
function gapDetail(g){
  const reasons=g.reasons.map(r=>t(...gaps[r]));
  if(g.missingDates?.length)reasons.push(t("Missing dates ","缺少日期 ")+g.missingDates.join(", "));
  if(g.missingRows?.length)reasons.push(t("Check source rows ","核对原行 ")+g.missingRows.join(", "));
  return reasons.join(" · ");
}
const urgency={
  soon:["Due within 48 h","48 小时内截止"],later:["More than 48 h left","距截止超过 48 小时"],
  overdue:["Deadline passed","已过截止时间"],unknown:["Deadline unknown","截止时间待核"]
};
function evidenceLink(i,product){
  return `<button class="link" type="button" data-weekly-evidence="${i}" aria-controls="weeklyRows"
    aria-label="${esc(t("Source rows for ","查看原始记录 · ")+product)}">${t("Source rows","原始记录")}${glyph("right",14)}</button>`;
}

function finding(s,f){
  const risk=f.kind==="risk",index=s.items.findIndex(item=>item.product===f.product);
  const {weeks:[,week],rank,delta}=s.items[index];
  const next=advice(f);
  return `<article class="wkFinding ${risk?"wkRisk":"wkOpportunity"}">
    <div class="between wrap">
      <h3>${t(risk?"Risk":"Opportunity",risk?"风险":"机会")} · ${esc(f.product)}</h3>
      <b>${risk?t("Loss","亏损"):t("Increase in contribution","贡献增量")} ${esc(s.currency)} ${esc(f.impact)}</b>
    </div>
    <p>${t("Current units","本周销量")} ${esc(week.units)}${rank==null?"":" · "+t("Rank","排名")+" "+esc(rank)}
      · ${t("Contribution","贡献额")} ${esc(week.contribution)}
      ${delta==null?"":" · "+t("Change","变化")+" "+esc(delta)}</p>
    <p>${t(...urgency[f.urgency])} ${esc(f.deadline||"")} · ${next}</p>
    ${evidenceLink(index,f.product)}
  </article>`;
}

export function weeklyReport(s){
  const headline=s.status==="clear"?t("No matching risks or opportunities","未发现符合条件的风险或机会"):
    s.status==="insufficient"?t("Insufficient evidence","证据不足，暂不能下结论"):
    t("Priority findings","优先核对")+" · "+s.findings.length+" / "+s.totalFindings;
  const gapsByProduct=new Map(s.gaps.map(g=>[g.product,gapDetail(g)]));
  const headers=[t("Product","商品"),t("Current rank","本周排名"),t("Prior units","上周销量"),t("Current units","本周销量"),
    t("Prior contribution","上周贡献额"),t("Current contribution","本周贡献额"),t("Change","变化"),
    t("Days · prior/current","天数 · 上周/本周"),t("Deadline","截止时间"),t("To verify","待核实")];
  const body=s.items.map(({product,rank,weeks:[a,b],delta,deadline},i)=>{
    const values=[rank,a.units,b.units,a.contribution,b.contribution,delta,a.days+" / "+b.days,deadline,gapsByProduct.get(product)];
    return `<tr><th scope="row">${esc(product)} ${evidenceLink(i,product)}</th>
      ${values.map(value=>`<td>${esc(value??"—")}</td>`).join("")}</tr>`;
  });
  return `<section id="weeklyReport" tabindex="-1">
    <div class="between wrap"><h2>${headline}</h2>
      <button id="weeklyExport" type="button" class="border" aria-describedby="weeklyDownloadNote">${glyph("download",16)}${t("Two-week evidence · JSON","导出两周依据 · JSON")}</button></div>
    <p>${weeks(s)}</p><p>${source(s)} · ${t("As of","决策时点")} ${esc(s.asOf)} ${esc(s.zone)}</p>
    ${provenance(s.sourceMapping)}
    <h3>${t("Weekly report","经营周报")}</h3>
    ${brief(s.items,s.currency)}
    ${s.status==="clear"?`<p>${t("Keep these figures as a baseline. Check again after the next settlement.",
      "可保留本次结果作为基准，下一次结算后再核对。")}</p>`:""}
    ${s.gaps.length?`<div class="wkCaution">${t("Verify missing inputs. A missing day is not zero. Rankings and amounts are checked separately.",
      "请补核缺失项。缺日无法视为零销量，排名和金额分别核算。")}
      <ul>${s.gaps.slice(0,3).map(g=>`<li>${esc(g.product)} · ${esc(gapsByProduct.get(g.product))}
        ${evidenceLink(s.items.findIndex(i=>i.product===g.product),g.product)}</li>`).join("")}</ul>
      ${t("Check source records and fill any gaps before rerunning. Defer affected decisions.",
        "请核对原行，补齐缺口后重新检查。涉及缺失项的决策请暂缓。")}
      ${s.gaps.length>3?t("See all gaps in the product table.","其余缺口见商品明细。"):""}</div>`:""}
    ${s.findings.map(f=>finding(s,f)).join("")}
    ${s.totalFindings>3?`<p>${t("Only the first three are shown. Review all products below.","仅列优先级最高的三项，可在下表核对全部商品。")}</p>`:""}
    ${reviewPanel(s)}
    <h3>${t("All products","全部商品")} · ${esc(s.currency)}</h3>
    <small>${t("— means unavailable. Select source rows to verify a product.","— 表示无法核定。点击原始记录可复核对应商品。")}</small>
    <div class="wkGrid" role="region" aria-label="${t("Product comparison","商品对比")}" tabindex="0">
      <table><thead><tr>${headers.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead>
      <tbody>${body.join("")}</tbody></table></div>
    <div id="weeklyRows" tabindex="-1"></div>
    <p><b>${formula(s.basis,s)}</b> · ${sale(s.basis)} · ${esc(s.rule)}</p>
    <p>${definitions(s.sourceMapping)} ${t("Blank rows excluded","排除空白行")} · ${esc(s.excluded.join(", ")||"0")}</p>
    ${rules()}
    <small id="weeklyDownloadNote">${t("This file covers the original two weeks only. Decision notes and follow-up are excluded. Local copies remain after expiry.",
      "下载仅含原两周全部商品的依据，不含决策和第三周复盘。本地副本不会随检查过期而删除。")}</small>
  </section>`;
}

export function weeklyRows(s,product){
  const rows=s.records.filter(r=>r.product===product).map(r=>[
    r.row,r.week===0?t("Prior","上周"):t("Current","本周"),...r.values,r.contribution
  ]);
  const item=s.items.find(i=>i.product===product),gap=s.gaps.find(g=>g.product===product);
  return `<div class="between wrap"><h3>${esc(product)} · ${esc(s.sheet)} · ${esc(s.revision)}</h3>
    <button type="button" id="weeklyBack" class="link">${t("Back to comparison","返回对比")}</button></div>
    ${gap?`<p>${esc(gapDetail(gap))}</p>`:""}
    <p>${formula(s.basis,s)} · ${esc(s.currency)}</p>
    ${provenance(s.sourceMapping)}
    ${grid([t("Week","周期"),t("Units","销量"),"SalesAmount","RefundAmount","NetVariableCost",t("Contribution","贡献额")],
      item.weeks.map((w,i)=>[i===0?t("Prior","上周"):t("Current","本周"),w.units,w.sales,w.refund,w.cost,w.contribution]),t("Weekly sums","分周合计"))}
    ${grid([t("Source row","原行号"),t("Week","周期"),...s.headers,t("Contribution","贡献额")],rows,t("Source records","原始记录"))}`;
}


// The same file and confirmation are submitted on every evidence request.
// No branch of the UI can download stale report markup or cached source rows.
const fail=code=>{throw Object.assign(new Error("Weekly check unavailable"),{code:"weekly_"+code});};
export async function weeklyRequest(request,file,op,opts,signal){
  const fmt=file.name.toLowerCase().split(".").pop();
  if(!["csv","xlsx"].includes(fmt)||!file.size)fail("format");
  if(file.size>2*1024*1024)fail("limit");
  if(op!=="inspect"){
    if(!(opts.until*1000>Date.now()))fail("expired");
    if(!opts.ticket||opts.confirmed!==true||!["gross","net"].includes(opts.basis)||
       !zones.includes(opts.zone)||!opts.asOf)fail("confirm");
  }
  const result=await request("/weekly/"+fmt+"/"+op,{method:"POST",redirect:"error",signal,
    headers:{"Content-Type":"application/octet-stream","X-Weekly":JSON.stringify(opts)},body:file});
  signal.throwIfAborted();
  if(!(result?.until*1000>Date.now()))fail("expired");
  if(!result.ticket||!result.revision)fail("changed");
  if(op!=="inspect"||opts.mapping){
    if(!sameChoice(opts.mapping,result.sourceMapping)||opts.until!==result.until)fail("changed");
  }
  if(op!=="inspect"&&(!result.receipt||["ticket","until","basis","zone","asOf"].some(k=>result[k]!==opts[k])||
    (op==="evidence"&&result.receipt!==opts.receipt)))fail("changed");
  return result;
}

export function weeklyExport(result){
  const {ticket,...copy}=result;
  return JSON.stringify(copy,null,2);
}

// Present only in the disposable rehearsal. A File follows the normal signed
// workflow. Neither example sets a consent checkbox or submits a report.
export function weeklyExamples(meta){
  if(typeof meta?.content!=="string")return null;
  const parts=meta.content.split(".");
  if(parts.length!==2||parts.some(s=>!s||s.length>32768))return null;
  try{
    return parts.map((s,i)=>new File([Uint8Array.from(atob(s),c=>c.charCodeAt(0))],
      i?"third-week.csv":"two-weeks.csv",{type:"text/csv"}));
  }catch{return null;}
}

// The two rows of seven tiles echo the two complete weeks in the file.
function fortnight(){
  const row=(y,fill)=>Array.from({length:7},(_,i)=>
    `<rect x="${43+15*i}" y="${y}" width="11" height="11" rx="3" fill="${fill}"/>`).join("");
  return `<svg class="wkCalendar" aria-hidden="true" width="172" height="112" viewBox="0 0 188 118" fill="none">
    <defs>
      <linearGradient id="wkPaper" x2=".3" y2="1"><stop stop-color="white"/><stop offset="1" stop-color="#dceaff"/></linearGradient>
      <linearGradient id="wkCover" x2="1" y2=".4"><stop stop-color="#9dc6ef"/><stop offset="1" stop-color="#547fb9"/></linearGradient>
      <radialGradient id="wkOrb" cx=".26" cy=".23" r=".76"><stop stop-color="#fff9ee"/><stop offset="1" stop-color="#ed995d"/></radialGradient>
    </defs>
    <ellipse cx="94" cy="62" rx="91" ry="32" transform="rotate(-16 94 62)" stroke="#c1d6ee"/>
    <g transform="rotate(-5 94 59)">
      <rect x="30" y="24" width="128" height="82" rx="12" fill="#acc7eb" opacity=".38"/>
      <rect x="30" y="19" width="128" height="82" rx="12" fill="url(#wkPaper)" stroke="#afc7e7"/>
      <path d="M30 31Q30 19 42 19H146Q158 19 158 31V41H30Z" fill="url(#wkCover)"/>
      <path d="M56 13v13m76-13v13" stroke="#375e93" stroke-width="6" stroke-linecap="round"/>
      <path d="M55 14v10m76-10v10" stroke="#a2c2ed" stroke-width="2" stroke-linecap="round"/>
      ${row(53,"#93b8e5")}${row(74,"#efb388")}
    </g>
    <circle cx="158" cy="84" r="12" fill="url(#wkOrb)" stroke="white"/>
    <circle cx="17" cy="53" r="4" fill="#83a7d7" stroke="white"/>
  </svg>`;
}

function start(withJournal,withMonitor,diagnostics){
  const title=t("Weekly analysis","每周分析");
  const settings=t("Analysis settings","分析设置");
  const heading=diagnostics?`
    <header class="wkHeading wkDashboard">
      <h1>${title}</h1>
      <button type="button" class="border" id="wkSettings" aria-haspopup="dialog">${glyph("sliders",16)}${settings}</button>
    </header>
    <section class="wkDiagnostics" aria-labelledby="wkFocus">
      <div class="wkTarget">
        <div class="wkLead">
          <h2 id="wkFocus"><span id="wkCurrent"></span></h2>
          <p id="wkHint"></p>
          <div class="wkWorkspace">
            <button type="button" id="wkCheck" aria-haspopup="dialog" class="primary" hidden>${t("Choose what to analyze","选择分析范围")}${glyph("right",15)}</button>
            <label class="wkChoose" id="wkImport">${glyph("upload",16)}<span></span>
              <input type="file" id="wkUpload" accept=".csv,.xlsx" autocomplete="off" aria-describedby="wkHint"></label>
            <button type="button" class="link" id="wkExample" aria-haspopup="dialog">${glyph("eye",16)}${t("View sample report","查看示例报告")}</button>
          </div>
        </div>
        ${fortnight()}
      </div>
      <p id="wkFileError" role="alert"></p>
    </section>
    <div class="wkSupport">
      <small>${glyph("shield",15)}${t("Analyzed locally. No workbook sent to AI.","本机分析，原表不会发给大模型。")}</small>
      <details id="wkGuide">
        <summary>${t("What data can I use?","支持哪些数据？")}${glyph("down",15)}</summary>
        <div class="wkGuideBody">
          <p>${t("Use any of these tables. We match fields and show you what can be checked.",
            "有下面任意一种表就可以开始。系统会匹配字段，列出能做的分析。")}</p>
          <dl>
            <div><dt>${t("Sales","销售表")}</dt><dd>${t("Compare weekly sales and units. Line costs and refund details help identify loss-making products.",
              "看销量和销售额变化。日汇总里有成本和退款信息时，还能排查亏损商品。")}</dd></div>
            <div><dt>${t("Purchases","客户购买记录")}</dt><dd>${t("Find customers who have gone longer than expected without reordering.","找出超过预期周期仍未复购的客户。")}</dd></div>
            <div><dt>${t("Stock","库存表")}</dt><dd>${t("Check which batches have been on hand too long without recent shipments.","查看哪些批次存放时间较长、近期没有出库。")}</dd></div>
            <div><dt>${t("Invoices","应收账款表")}</dt><dd>${t("See overdue balances and separate disputed invoices.","核对逾期未收金额，单独列出有争议的账款。")}</dd></div>
          </dl>
          <small id="wkLimits"></small>
          ${withJournal?`<p>${t("For sales, save a two-week comparison to review the following week using this file or another one.",
            "保存两周销售结果后，可用同一文件或新文件跟进下一周。")}</p>`:""}
          <button type="button" id="wkDaily" class="link" aria-controls="wkCompare">${t("Compare two full weeks of daily product totals","用商品日汇总表对比两个完整周")}${glyph("right",14)}</button>
        </div>
      </details>
    </div>`:`
    <header class="wkHeading">
      <h1>${title}</h1>
      <p>${t("Compare two weeks to spot bestsellers losing money and products gaining momentum.",
        "对比连续两个经营周，找出亏损的畅销商品和增长机会，无需先提问。")}</p>
    </header>`;
  return `<div id="analysisModes" role="group" aria-label="${t("Analysis mode","分析模式")}">
    <button type="button" id="modeAnalyze" aria-pressed="true" aria-controls="rawGrid">${glyph("analyze",17)}${t("Analyze data","自由分析")}</button>
    <button type="button" id="modeWeekly" aria-pressed="false" aria-controls="weekly">${glyph("checks",17)}${title}</button>
  </div>
  <details id="weekly" aria-labelledby="modeWeekly">
    <summary hidden>${title}</summary>
    <div class="wkBody">
      ${heading}
      ${withMonitor?'<div id="wkMonitor"></div>':""}
      ${diagnostics?'<details id="wkReminder"></details>':""}
      ${withJournal&&diagnostics?'<details id="wkJournal" data-project></details>':""}
      ${diagnostics?`<details id="wkCompare">
        <summary>${glyph("layers",16)}${t("Daily product totals · Two weeks","商品日汇总对比 · 两周")}${glyph("down",15)}</summary>`:""}
      <div class="wkSource">
        ${diagnostics?"":fortnight()}
        <div class="wkIntro">
          <h2>${t("Drop your original spreadsheet here","拖入原始销售表")}</h2>
          <p>${t("Two full weeks · We’ll match the columns and ask about unclear fields.","连续两个完整周 · 自动识别列名，遇到歧义再请你确认")}</p>
        </div>
        <small id="weeklyInfo"></small>
        <div class="wkActions">
          <label class="wkChoose">${glyph("upload",16)}<span id="weeklyPick"></span>
            <input type="file" id="weeklyFile" accept=".csv,.xlsx" autocomplete="off"
              aria-label="${t("Weekly file","经营检查文件")}" aria-describedby="weeklyInfo"></label>
          ${diagnostics?`<button type="button" id="wkReuse" class="border" hidden>${t("Use current file","使用当前文件")}</button>`:""}
          <button class="link" type="button" id="weeklyClear">${t("Clear check","清除本次检查")}</button>
        </div>
      </div>
      <p id="weeklyAlert" role="alert"></p>
      <p id="weeklyStatus" role="status"></p>
      <div class="wkHelp">
        <button class="link" id="weeklyTemplate" type="button">${glyph("download",16)}${t("Optional CSV template","可选 CSV 模板")}</button>
        <details class="wkRules"><summary>${t("Supported data","支持的数据")}${glyph("down",15)}</summary>
          <p>${t("No fixed column order. Include dates, products, shipped units and discounted sales. Extra columns are fine. Optional fields are shown below. Missing costs or refunds are never treated as zero.",
            "无需改列名或顺序，允许多余列。至少提供商品、日期、发货件数和折后销售金额。无记录号时按日期与原行生成。退款或成本未知时保留缺口。")}</p>
          ${grid(columns,[weeklyTemplate().split("\r\n")[1].split(",")],t("Synthetic row","合成示例行"))}
          <p>${t("UTF-8 CSV or XLSX with up to 8 visible sheets. Use one product per day per row and verified values without formulas. Up to 100 products and 2,000 rows including blanks.",
            "UTF-8 CSV 或 XLSX，最多 8 张可见表。每个商品每天一行，使用已核实的值，不含公式。最多 100 种商品、含空白行共 2,000 行。")}</p>
          <p>${definitions()}</p>
          <p>${t("Use two consecutive Monday–Sunday weeks, one currency and at most two decimal places. Keep one local restock deadline per product or leave it blank. Missing costs or refunds may leave amounts unverified.",
            "连续两个周一至周日，每个商品统一填写当地补货截止时间或留空。使用单一币种，金额最多两位小数，缺成本或退款可能导致金额无法核定。")}</p>
        </details>
      </div>
      <small class="wkPrivacy">${glyph("shield",15)}${t("Column matching runs locally. Your workbook is never sent to a cloud model.","在本机识别字段并计算，工作簿不会发送给云端模型。")}</small>
      ${!diagnostics?'<details id="wkReminder"></details>':""}
      ${withJournal&&!diagnostics?'<details id="wkJournal"></details>':""}
      <div id="weeklyView"></div>
      ${diagnostics?"</details>":""}
    </div>
  </details>`;
}

export function mountWeekly(box,request,active){
  const examples=weeklyExamples(document.querySelector?.('meta[name="weekly-examples"]'));
  const scheduled=!!examples&&document.querySelector?.('meta[name="weekly-monitor"]')?.content==="project";
  const diagnostics=document.querySelector?.('meta[name="enterprise-demo"]')?.content==="synthetic";
  box.querySelector(".rawTitle").insertAdjacentHTML("beforebegin",start(!!examples,scheduled,diagnostics));
  const area=box.querySelector("#weekly"),get=id=>area.querySelector("#weekly"+id);
  const picker=get("File"),view=get("View"),alert=get("Alert"),status=get("Status");
  const modes=box.querySelector("#analysisModes"),analyze=box.querySelector("#modeAnalyze"),weekly=box.querySelector("#modeWeekly");
  mountReminder(area.querySelector("#wkReminder"));
  let uploadProject;
  function offerProject(host,file,continuation=false){
    if(!uploadProject||!host)return;
    host.textContent=continuation?t("This small-table review uses the original daily format. Large files need a project-file baseline.",
      "请沿用原来的商品日汇总格式。文件较大时，可从页面上方上传并另存两周结果。"):
      t("This file needs the project importer for large tables. ","文件超出了商品日汇总对比的限制，可在本页上方继续分析。");
    const move=document.createElement("button");
    move.type="button";move.className="link";
    move.textContent=continuation?t("Go to project file","前往项目文件"):t("Use this file in the project","转到项目并使用此文件");
    move.onclick=()=>{
      if(!valid())return;
      const target=area.querySelector(".wkDiagnostics");
      target.scrollIntoView({block:"center"});
      if(!continuation)uploadProject(file);
    };
    host.append(move);
  }
  const cancelNext=watchNext(area,(file,signal)=>weeklyRequest(request,file,"inspect",{},signal),weeklyError,diagnostics?offerProject:null);
  let pending,expiry,exampleButton,restoreImport;
  // Hiding a mode preserves this project's in-memory draft, but never pauses
  // the authorization clock. A real close still discards the weekly source.
  function display(show){
    area.hidden=area.open&&!show;
    analyze.ariaPressed=String(!show);
    weekly.ariaPressed=String(show);
  }
  function switching(busy){
    analyze.disabled=busy;
    if(diagnostics)for(const button of area.querySelectorAll("#wkCheck,#wkSettings,#wkUpload,#wkExample,#wkReuse,#wkDaily"))button.disabled=busy;
  }
  const journal=examples&&mountJournal(area.querySelector("#wkJournal"),request,()=>valid()&&!pending,weeklyError,examples[1],switching);
  // Poll the authenticated inbox only. The server clock owns the actual work.
  let monitor,interval,edit;
  function refreshMonitor(){
    if(!document.hidden&&active()&&!pending&&!journal?.busy())monitor?.refresh();
  }
  if(scheduled){
    const badge=document.createElement("span");
    badge.className="wkUnread";badge.hidden=true;badge.setAttribute("role","status");
    weekly.append(badge);
    monitor=mountMonitor(area.querySelector("#wkMonitor"),request,active,count=>{
      badge.hidden=count===0;
      badge.textContent=count?String(count):"";
      badge.setAttribute("aria-label",t(count+" unread notifications",count+" 条未读通知"));
    },diagnostics?()=>edit?.():null);
    document.addEventListener("visibilitychange",refreshMonitor);
    interval=window.setInterval(refreshMonitor,30000);
    refreshMonitor();
  }
  if(examples){
    exampleButton=document.createElement("button");
    exampleButton.type="button";exampleButton.className="border";
    exampleButton.textContent=t("Try sample data","体验合成示例");
    get("Clear").before(exampleButton);
    exampleButton.onclick=()=>choose(examples[0]);
  }
  function clear(message=""){
    cancelNext();
    journal?.reset();
    clearTimeout(expiry);
    pending?.abort();pending=null;
    if(exampleButton){exampleButton.hidden=false;exampleButton.disabled=false;}
    switching(false);view.ariaBusy="false";
    picker.value="";picker.disabled=false;get("Template").disabled=false;view.replaceChildren();
    get("Clear").disabled=false;
    area.querySelector(".wkHelp details").open=false;
    get("Pick").textContent=t("Choose file","选择文件");
    get("Info").textContent=t("Excel (.xlsx) or CSV · Up to 2 MB, 2,000 rows and 100 products","Excel 或 CSV · 建议 2 MB 以内，最多 2,000 行、100 种商品");
    status.textContent="";alert.textContent=message;
  }
  if(diagnostics){
    const guide=area.querySelector("#wkGuide"),compare=area.querySelector("#wkCompare");
    const settings=area.querySelector("#wkSettings"),reminder=area.querySelector("#wkReminder");
    area.querySelector("#wkDaily").onclick=()=>{
      guide.open=false;
      compare.open=true;
      compare.querySelector("summary").focus();
      compare.scrollIntoView({block:"nearest"});
    };
    compare.addEventListener?.("toggle",()=>{
      if(!compare.open&&valid()&&!view.innerHTML&&!alert.textContent&&!pending)guide.querySelector("summary").focus();
    });
    reminder.querySelector("summary").addEventListener?.("click",()=>{
      if(reminder.open&&valid())settings.focus();
    });
  }
  // Borrow the common importer’s live progress and announcement, without
  // a second clock, poller or upload. Put them back before a reset or retry.
  function importProgress(show){
    if(!diagnostics)return;
    restoreImport?.();restoreImport=null;
    if(!show)return;
    const header=area.querySelector(".wkDiagnostics");
    const strip=box.querySelector("#importActivity"),announcement=box.querySelector("#importAnnouncement");
    const anchor=strip.previousElementSibling;
    area.open=true;display(true);switching(true);
    header.setAttribute("aria-busy","true");
    header.append(strip);header.after(announcement);
    restoreImport=()=>{
      anchor.after(strip,announcement);
      header.removeAttribute("aria-busy");
      switching(false);
    };
  }
  function reset(){
    importProgress(false);
    clear();area.open=false;display(false);
    if(diagnostics){
      area.querySelector("#wkGuide").open=false;
      area.querySelector("#wkReminder").open=false;
      area.querySelector("#wkCompare").open=false;
      area.querySelector("#wkFileError").textContent="";
      area.querySelector("#wkCurrent").textContent="";
    }
  }
  function valid(){
    return active()&&area.isConnected&&area.open&&!area.hidden;
  }
  function showError(error){
    alert.textContent=weeklyError(error);
    alert.scrollIntoView({block:"nearest"});
  }
  async function run(file,op,opts,done){
    if(!valid()||pending||journal?.busy())return;
    switching(true);view.ariaBusy="true";
    const controller=pending=new AbortController();
    const controls=area.querySelectorAll("button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled)");
    for(const control of controls)control.disabled=true;
    alert.textContent="";
    status.textContent=op==="followup"?t("Checking the third week…","正在核对第三周…"):
      op==="inspect"?t("Reading file…","正在核对文件…"):op==="check"?
      t("Checking both weeks…","正在检查两周经营…"):t("Verifying source…","正在核对原始记录…");
    try{
      const result=op==="followup"?
        await requestNext(request,file,opts.next,opts.source,opts.asOf,controller.signal):
        await weeklyRequest(request,file,op,opts,controller.signal);
      if(!valid()||pending!==controller)return;
      status.textContent="";
      done(result);
    }catch(error){
      if(!valid()||pending!==controller)return;
      const message=weeklyError(error,op);
      if((op==="inspect"&&!opts.mapping)||["weekly_expired","weekly_changed"].includes(error.code)||[401,403,404,410].includes(error.status)){
        clear(message);
        if(op==="inspect"&&["weekly_format","weekly_schema"].includes(error.code)){
          area.querySelector(".wkHelp details").open=true;
        }
      }else{
        status.textContent="";alert.textContent=message;
        if(get("Confirm"))get("Confirm").checked=false;
        const consent=area.querySelector("#nextConfirm");
        if(consent)consent.checked=false;
        alert.scrollIntoView({block:"nearest"});
      }
      if(error.code==="weekly_limit"&&op!=="evidence")offerProject(alert,file,op==="followup");
    }finally{
      if(pending===controller){
        pending=null;switching(false);view.ariaBusy="false";
        for(const control of controls)control.disabled=false;
      }
    }
  }
  function inspect(file,scope,discovery=null){
    clearTimeout(expiry);
    expiry=setTimeout(()=>clear(weeklyError({code:"weekly_expired"})),scope.until*1000-Date.now());
    const proposal=scope.mapping?scope:discovery;
    if(exampleButton)exampleButton.hidden=true;
    area.querySelector(".wkHelp details").open=false;
    get("Pick").textContent=t("Change file","更换文件");
    get("Info").textContent=file.name+" · "+t("Available until ","有效期至 ")+new Date(scope.until*1000).toLocaleString(t("en-AU","zh-CN"))+t(" (device time)","（设备时间）");
    const match=(previous=null)=>{
      const apply=mapping=>run(file,"inspect",{ticket:proposal.ticket,until:proposal.until,mapping},
        resolved=>inspect(file,resolved,proposal));
      alert.textContent="";
      mapEditor(view,proposal.mapping,apply,previous);
      return apply;
    };
    if(scope.mapping){
      const apply=match(),choice=automatic(scope.mapping);
      // Release the inspection controller before checking the proposed fields.
      const panel=get("Map");
      if(choice)queueMicrotask(()=>{if(valid()&&panel.isConnected)apply(choice);});
      return;
    }
    view.innerHTML=weeklyForm(scope);
    if(proposal)get("Edit").onclick=()=>match(scope.sourceMapping);
    const form=get("Scope"),basis=get("Basis"),confirm=get("Confirm");
    form.oninput=e=>{
      if(e.target!==confirm)confirm.checked=false;
      get("Formula").textContent=basis.value?formula(basis.value,scope):"";
    };
    form.onsubmit=e=>{
      e.preventDefault();
      if(!confirm.checked||!form.reportValidity())return;
      const opts={ticket:scope.ticket,until:scope.until,confirmed:true,basis:basis.value,
        zone:get("Zone").value,asOf:get("AsOf").value};
      if(scope.sourceMapping)opts.mapping=choiceOf(scope.sourceMapping);
      run(file,"check",opts,result=>{
        if(result.revision!==scope.revision)fail("changed");
        view.innerHTML=weeklyReport(result);
        journal?.offer(file,{...opts,receipt:result.receipt});
        const report=get("Report"),rows=get("Rows");
        report.focus();
        function evidence(use){
          run(file,"evidence",{...opts,receipt:result.receipt},data=>{
            if(data.revision!==result.revision||data.rule!==result.rule||data.records?.length!==result.rows)fail("changed");
            use(data);
          });
        }
        bindReview(report,result,evidence,(next,asOf,done)=>
          run(file,"followup",{source:result,next,asOf},done),showError);
        const field=report.querySelector("#nextFile");
        if(field&&file===examples?.[0]&&opts.zone==="Asia/Shanghai"&&opts.basis==="gross"){
          const next=document.createElement("button");
          next.type="button";next.className="border";
          next.textContent=t("Load week three · Synthetic data","载入第三周合成数据");
          field.closest(".wkFields").before(next);
          next.onclick=()=>{
            const transfer=new DataTransfer();
            transfer.items.add(examples[1]);field.files=transfer.files;
            field.setCustomValidity("");
            field.form.querySelector(".wkNextMatch")?.remove();
            report.querySelector("#nextAsOf").value="2026-03-16T10:00";
            field.dispatchEvent(new Event("input",{bubbles:true}));
          };
        }
        for(const button of report.querySelectorAll("[data-weekly-evidence]")){
          button.onclick=()=>evidence(data=>{
            const item=result.items[Number(button.dataset.weeklyEvidence)];
            rows.innerHTML=weeklyRows(data,item.product);
            get("Back").onclick=()=>{rows.replaceChildren();button.focus();};
            rows.focus();rows.scrollIntoView({block:"start"});
          });
        }
        get("Export").onclick=()=>evidence(data=>{
          save(weeklyExport(data),"weekly-evidence.json","application/json");
          status.textContent=t("Download started. This copy includes the matched fields and original row numbers.","下载已开始。本地副本包含已匹配字段与原行号。");
        });
      });
    };
    if(file===examples?.[0]){
      basis.value="gross";get("Zone").value="Asia/Shanghai";get("AsOf").value="2026-03-09T10:00";
      get("Formula").textContent=formula(basis.value,scope);
    }
    basis.focus();
  }
  function choose(file){
    if(!file||pending||journal?.busy()||!valid())return;
    if(journal?.guard()){picker.value="";return;}
    if(uploadProject&&file.size>2*1024*1024){
      picker.value="";
      offerProject(alert,file);
      return;
    }
    clear();
    run(file,"inspect",{},scope=>inspect(file,scope));
  }
  clear();
  analyze.ariaPressed="true";weekly.ariaPressed="false";
  analyze.onclick=()=>{
    if(!pending&&!journal?.busy())display(false);
  };
  weekly.onclick=()=>{
    if(!active())return;
    area.open=true;display(true);
    if(monitor){
      if(weekly.querySelector(".wkUnread:not([hidden])"))monitor.open();
      refreshMonitor();
    }
  };
  get("Clear").onclick=()=>{
    if(!valid()||pending||journal?.busy()||journal?.guard())return;
    clear();
    picker.focus();
  };
  picker.onchange=()=>choose(picker.files[0]);
  const drop=area.querySelector(".wkSource");
  drop.ondragover=e=>{e.preventDefault();e.stopPropagation();drop.classList.add("wkOver");};
  drop.ondragleave=()=>drop.classList.remove("wkOver");
  drop.ondrop=e=>{
    e.preventDefault();e.stopPropagation();drop.classList.remove("wkOver");
    const files=e.dataTransfer.files;
    if(files.length===1)choose(files[0]);
    else alert.textContent=t("Drop one workbook at a time.","请一次拖入一份工作簿。");
  };
  get("Template").onclick=()=>save(weeklyTemplate(),"weekly-synthetic.csv","text/csv;charset=utf-8");
  area.ontoggle=()=>{
    if(area.open){if(!area.hidden)display(true);return;}
    if(active()&&journal?.guard()){area.open=true;area.querySelector("#wjDraft").focus();}
    else {clear();display(false);}
  };
  window.addEventListener("pagehide",reset);
  // A deliberate hand-off from the current project. Never replace an existing
  // check, a saved review draft or a pending request behind the user's back.
  function openFile(file){
    if(!file||!active()||!area.isConnected||pending||journal?.busy())return false;
    area.open=true;display(true);
    if(diagnostics){
      area.querySelector("#wkGuide").open=false;
      area.querySelector("#wkCompare").open=true;
    }
    if(view.innerHTML||area.querySelector("#wkJournal")?.open||journal?.guard()){
      alert.textContent=t("Your current weekly work is still here. Save any edits, then clear the check before opening another file.",
        "已保留当前周检，请先保存修改并清空本次检查，再打开其他文件。");
      alert.scrollIntoView?.({block:"nearest"});
      return false;
    }
    choose(file);
    return true;
  }
  function canUpload(){
    if(!valid()||restoreImport||pending||journal?.busy()||journal?.guard())return false;
    return !view.innerHTML||confirm(t("Uploading a new file will clear the current two-week comparison. Continue?",
      "上传新文件会清除本次两周对比，是否继续？"));
  }
  function attachReminders(pane){
    if(monitor)return monitor.attach(pane);
    const calendar=area.querySelector("#wkReminder"),anchor=calendar.nextSibling;
    pane.append(calendar);calendar.open=true;
    return ()=>{calendar.open=false;area.querySelector(".wkBody").insertBefore(calendar,anchor);};
  }
  return {reset,openFile,canUpload,importProgress,journal,attachReminders,editReminders(handler){edit=handler;},useProject(handler){uploadProject=handler;},busy(flag){modes.hidden=flag;},dispose(){
    if(monitor){
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange",refreshMonitor);
      monitor.dispose();
    }
    window.removeEventListener("pagehide",reset);
    reset();area.remove();modes.remove();
  }};
}
