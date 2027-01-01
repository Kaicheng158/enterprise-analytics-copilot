import {esc,t} from "./views.js";
import {glyph} from "./orbit.js";
import {journalRequest,rollingReport} from "./weekly-journal.js";
import {shift} from "./weekly-review.js";
import {transactionInsights} from "./weekly-insights.js";

const kinds=["products","stock","invoices","customers"];
const fields=()=>({
  price:t("Unit price","单价"),day:t("Date","日期"),sku:t("Product","商品"),qty:t("Shipped units","发货数量"),sales:t("Discounted sales","折后销售额"),
  refund:t("Settled refunds","已结算退款"),cost:t("Net variable cost · line","整行净变动成本"),
  currency:t("Currency","币种"),id:t("Row ID","行号"),customer:t("Customer ID","客户编号"),
  valid:t("Valid purchase","有效购买"),lot:t("Lot","批次"),received:t("Stock received","入库日期"),
  asof:t("Snapshot date","库存快照日"),onhand:t("Available","可售库存"),unit:t("Unit cost","单位成本"),
  shipped:t("14-day shipments","近 14 天出库量"),invoice:t("Invoice","发票"),due:t("Due date","到期日"),
  amount:t("Invoice amount","发票金额"),paid:t("Receipts applied","累计已核销收款"),
  credit:t("Credits applied","累计已核销贷项"),disputed:t("Disputed","争议状态")
});
const labels=()=>({products:t("Product contribution","商品贡献额"),stock:t("Inventory","库存积压"),
  invoices:t("Receivables","应收逾期"),customers:t("Repurchase","复购风险")});
const unique=values=>{const set=new Set(values.filter(Boolean));return set.size===1?[...set][0]:"";};
const hint=()=>({
  coverage:t("Check observation length and include every product-day, even zero sales.","核实观察期，补齐每件商品每天的记录，零销量也要保留。"),
  duplicate:t("Check duplicate IDs and product-days.","请核对重复编号和重复的商品日记录。"),
  period:t("Check the close and the selected date range.","请核实截止日与所选日期范围。"),
  date_measure:t("A date was used as a measure. Supply the verified number.","数值列误填日期，请核实后改为数字。"),
  currency:t("Separate currencies and confirm the currency again.","不同币种请分开，并核对币种。"),
  boolean:t("Replace booleans in the selected measures with verified numbers.","请检查布尔值并改为已核实的数字。"),
  formula:t("Replace formulas with verified values.","请核对公式，并将所选列另存为数值。"),
  date:t("Check the date or use YYYY-MM-DD.","请核对日期或使用 YYYY-MM-DD。"),
  money:t("Check unit price and exact line cents. Do not negate both price and quantity.","请核实成交单价及整行金额能否精确到分。单价和数量不能同时为负。"),
  transaction_cost:t("Net transactions only. Use daily sales and verified line costs for contribution.","此表可核算净交易额。计算贡献额还需要按商品汇总的每日销售和整行净变动成本。"),
  units:t("Check the quantity and its unit.","请核实数量及单位。"),
  missing:t("Supply missing costs, refunds or other required values. Blanks are not zeros.","请补齐成本、退款或其他缺值，空白不按零计算。"),
  limit:t("Split this sheet into smaller, complete scopes.","请按完整的业务范围拆分表格。"),
  flag:t("Use yes/no or 1/0 for flags.","状态字段请使用是、否或 1、0。")
});
function matches(option,n,only){
  const {kind,missing,title,columns,labels:titles,uncertain}=option;
  const ok=!missing.length, named=fields(), chosen=ok&&only;
  if(option.transactions)named.qty=t("Signed units","带符号数量");
  const mapping=Object.entries(columns).map(([key,indexes])=>{
    const choice=uncertain.includes(key);
    const opts=indexes.map(i=>`<option value="${i}">${esc(titles[i])} · #${i+1}</option>`).join("");
    return `<label>${esc(named[key])}<select data-key="${key}" ${choice?"required":""} ${chosen?"":"disabled"}>
       ${choice?`<option value="">${t("Check match","请确认匹配")}</option>`:""}${opts}</select></label>`;
  }).join("");
  return `<section class="opSheet" data-n="${n}">
    <label class="opPick"><input type="checkbox" ${chosen?"checked":""} ${ok?"":"disabled"}>
    <b>${option.transactions?t("Sales & reversals","销售与冲销"):labels()[kind]}</b><span>${esc(title)}</span></label>
    ${ok?`<details ${uncertain.length?"open":""}><summary>${uncertain.length?t("Review matches","需核实匹配"):t("Matched fields","已匹配字段")} · ${Object.keys(columns).length}</summary>
        <div class="opMapping">${mapping}</div></details>`:
      `<small>${t("Missing","缺少")} · ${esc(missing.map(k=>named[k]).join(" / "))}</small>`}
    ${option.transactions&&option.dateOrder?`<small>${option.dateOrder==="mdy"?
      t("Dates read as month/day/year. Check the range below.","日期按月/日/年读取，请核对下方范围。"):option.dateOrder==="dmy"?
      t("Dates read as day/month/year. Check the range below.","日期按日/月/年读取，请核对下方范围。"):
      t("Date order is ambiguous or inconsistent. Use YYYY-MM-DD in this column and upload again.","日期顺序不明确或格式冲突。请将该列统一为 YYYY-MM-DD 后重新上传。")}</small>`:""}
    ${kind==="products"&&!option.transactions&&ok&&(!columns.refund||!columns.cost)?`<small>${t("Contribution needs line cost and, for pre-refund sales, settled refunds.","计算贡献额需要整行净变动成本，退款前销售额还需要已结算退款。")}</small>`:""}
  </section>`;
}
const currencies=[
  ["CNY","Chinese yuan","人民币"],["USD","US dollar","美元"],["AUD","Australian dollar","澳元"],
  ["GBP","British pound","英镑"],["EUR","Euro","欧元"],["HKD","Hong Kong dollar","港币"],
  ["SGD","Singapore dollar","新加坡元"],["JPY","Japanese yen","日元"],["CAD","Canadian dollar","加元"],
  ["NZD","New Zealand dollar","新西兰元"],["XXX","Unspecified · original units","原表未注明 · 按原单位"]
];

function currencyPicker(defaults=false){
  return `<div class="opMoney">
    <select id="opCurrency" name="currency" ${defaults?'aria-describedby="opCurrencyHint"':"required"}>
      <option value="">${defaults?t("Ask each time","分析时确认"):t("Choose a currency","选择币种")}</option>
      ${currencies.map(([code,en,zh])=>`<option value="${code}">${t(en,zh)} · ${code}</option>`).join("")}
      <option value="other">${t("Other currency","其他币种")}</option>
    </select>
    <input name="currencyCode" aria-label="${t("Three-letter currency code","三位字母币种代码")}"
      autocomplete="off" autocapitalize="characters" placeholder="${t("Code, e.g. CHF","三位代码，如 CHF")}"
      pattern="[A-Z]{3}" maxlength="3" required hidden disabled>
  </div>`;
}
function setCurrency(v,value){
  const custom=!!value&&!currencies.some(([code])=>code===value);
  v.currency.value=custom?"other":value;
  v.currencyCode.value=custom?value:"";
  v.currencyCode.disabled=v.currencyCode.hidden=!custom;
}
function editCurrency(v,field){
  if(field===v.currency)v.currencyCode.disabled=v.currencyCode.hidden=field.value!=="other";
  if(field===v.currencyCode)field.value=field.value.replace(/[a-z]/g,c=>c.toUpperCase());
}
function currencyValue(v){
  return v.currency.value==="other"?v.currencyCode.value:v.currency.value;
}
function refunds(defaults=false){
  return `<select name="basis" ${defaults?'id="opRefunds" aria-describedby="opRefundHint"':"required"}>
    <option value="">${defaults?t("Ask each time","分析时确认"):t("Choose an option","请选择")}</option>
    <option value="gross">${t("Before refunds","未扣退款")}</option>
    <option value="net">${t("After refunds","已扣退款")}</option></select>`;
}
function days(stock){
  return `<input name="${stock?"age":"cycle"}" type="number" required min="${stock?14:7}" max="${stock?180:120}" value="${stock?60:30}">`;
}
function ruleFields(){
  return `<div class="opSettings">
    <div class="opRunCurrency"><label for="opCurrency">${t("Currency","币种")}</label>${currencyPicker()}</div>
    <label data-setting="products">${t("Sales basis","销售额口径")}${refunds()}</label>
    <label data-setting="stock">${t("Stock age in days","库存积压天数")}${days(true)}</label>
    <label data-setting="customers">${t("Days between purchases","复购间隔天数")}${days(false)}</label>
  </div>`;
}
function prefs(request,signal,op="load",body={}){
  return request("/operating-settings/"+op,{method:"POST",cache:"no-store",redirect:"error",signal,
    headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
}
function apply(form,rules,currency=""){
  const v=form.elements;
  v.age.value=rules?.age??60;v.cycle.value=rules?.cycle??30;
  setCurrency(v,currency||rules?.currency||"");v.basis.value=rules?.basis||"";
}
export function projectSettings(){
  return `<div class="opSections" role="group" aria-label="${t("Analysis settings","分析设置")}">
    <button type="button" id="opRulesTab" aria-pressed="true" aria-controls="opDefaults">${glyph("layers",16)}${t("Analysis rules","分析规则")}</button>
    <button type="button" id="opWeeklyTab" aria-pressed="false" aria-controls="opWeeklyPane">${glyph("bell",16)}${t("Weekly reminders","每周提醒")}</button>
  </div>
  <div id="opWeeklyPane" hidden></div>
  <form id="opDefaults">
    <div class="opSettingRow">
      ${glyph("coins")}
      <div><label for="opCurrency">${t("Default currency","默认币种")}</label>
        <small id="opCurrencyHint">${t("Used when a file has no currency. Amounts stay as entered.","表里没写币种时使用，不换算金额。")}</small></div>
      ${currencyPicker(true)}
    </div>
    <div class="opSettingRow">
      ${glyph("refund")}
      <div><label for="opRefunds">${t("Sales basis","销售额口径")}</label>
        <small id="opRefundHint">${t("For a sale of 100 and a refund of 20, choose “After refunds” if the sheet shows 80.","卖出 100，退款 20。表里记 80 就选「已扣退款」，避免重复扣款。")}</small></div>
      ${refunds(true)}
    </div>
    <details class="opThresholds">
      <summary>${glyph("layers")}<span>${t("Risk flags","风险提示")}</span><small class="opDays"></small>${glyph("down",16)}</summary>
      <div class="opThresholdFields">
        <label><span>${t("Slow-moving stock","库存积压")}<small>${t("Flag remaining stock held this long with no shipments in 14 days.","货物入库满这些天仍有库存，且近 14 天没有出库时提示。")}</small></span>
          <span>${days(true)}${t("days","天")}</span></label>
        <label><span>${t("Customers due to reorder","客户未复购")}<small>${t("Flag customers who have not bought again in this many days. This does not confirm churn.","老客户上次有效购买后，满这些天还没再买就提示，不代表已流失。")}</small></span>
          <span>${days(false)}${t("days","天")}</span></label>
      </div>
    </details>
    <details class="opHelpRules">
      <summary>${glyph("info",15)}${t("How settings work","设置说明")}</summary>
      <p>${t("The refund choice is for daily sales totals. Signed transactions already include reversals. Days use UTC.",
        "退款选项只用于每日销售汇总。交易明细按正负金额计算，退款只扣一次。日期按 UTC 划分。")}</p>
      <p>${t("Saved locally for up to 28 days. Edits do not extend this period. Renaming or moving the project to Trash clears its defaults. Past reports stay unchanged.",
        "设置在本机最多保存 28 天，修改不延期。重命名项目或将其移入回收站后，设置失效。历史报告不变。")}</p>
    </details>
    <div class="opPrefActions">
      <button type="button" class="opClear" hidden>${t("Restore defaults","恢复默认")}</button>
      <button type="button" class="opReload" hidden>${t("Reload settings","重新获取设置")}</button>
      <button class="labSave" type="submit" disabled>${t("Save settings","保存设置")}</button>
    </div>
    <p role="status" class="opNotice"></p>
  </form>`;
}

export function mountSettings(host,request,close,attachReminders,startWithReminders=false){
  const task=new AbortController();
  let version,waiting=false,last;
  host.innerHTML=projectSettings();
  const form=host.querySelector("#opDefaults"),v=form.elements,status=form.querySelector(".opNotice");
  const rulesTab=host.querySelector("#opRulesTab"),weeklyTab=host.querySelector("#opWeeklyTab"),pane=host.querySelector("#opWeeklyPane");
  let detach;
  function switchPanel(reminders){
    form.hidden=reminders;pane.hidden=!reminders;
    rulesTab.setAttribute("aria-pressed",String(!reminders));
    weeklyTab.setAttribute("aria-pressed",String(reminders));
    if(reminders&&!detach)detach=attachReminders(pane);
  }
  rulesTab.onclick=()=>switchPanel(false);
  weeklyTab.onclick=()=>switchPanel(true);
  if(startWithReminders)switchPanel(true);
  const clear=form.querySelector(".opClear"),reload=form.querySelector(".opReload"),save=form.querySelector(".labSave");
  const values=()=>({basis:v.basis.value,currency:currencyValue(v),zone:"UTC",age:+v.age.value,cycle:+v.cycle.value});
  function preview(){
    const age=v.age.value||"—",cycle=v.cycle.value||"—";
    form.querySelector(".opDays").textContent=t(`Stock · ${age} days / Reorder · ${cycle} days`,`库存积压 ${age} 天 · 未复购 ${cycle} 天`);
  }
  async function run(op,rules){
    if(waiting||(!version&&op!=="load"))return;
    waiting=true;form.inert=true;form.toggleAttribute("data-saving",op!=="load");
    status.textContent=op==="load"?t("Loading…","正在读取…"):t("Saving…","正在保存…");
    try{
      const doc=await prefs(request,task.signal,op,op==="load"?{}:{version,confirmed:true,rules});
      if(task.signal.aborted||!host.isConnected)return;
      version=doc.version;apply(form,doc.rules);
      last=JSON.stringify(values());
      delete form.dataset.dirty;
      preview();
      reload.hidden=true;clear.hidden=!doc.rules;
      status.textContent=doc.rules?
        ((op==="save"?t("Saved · ","已保存 · "):"")+t("Valid until ","有效至 ")+new Date(doc.expires*1000).toLocaleString()):
        op==="clear"?t("Defaults restored","已恢复默认设置"):"";
    }catch(e){
      if(task.signal.aborted)return;
      if([401,403,404,410].includes(e.status)){close();return;}
      version=null;reload.hidden=false;clear.hidden=true;
      status.textContent=e.status===409?t("Settings changed. Reload before editing.","设置已变更，请重新获取后再编辑。"):
        t("Settings unavailable. Reload to retry.","暂时无法读取或保存设置，请重新获取。");
    }finally{waiting=false;form.inert=false;delete form.dataset.saving;save.disabled=!version;}
  }
  form.onsubmit=e=>{e.preventDefault();run("save",values());};
  clear.onclick=()=>run("clear");
  reload.onclick=()=>{
    if(!form.hasAttribute("data-dirty")||window.confirm(t("Reload and discard your edits?","重新获取会放弃未保存的修改，继续吗？")))run("load");
  };
  form.oninput=form.onchange=e=>{
    editCurrency(v,e.target);
    preview();
    if(!version)return;
    const edited=last!==JSON.stringify(values())||(v.currency.value==="other"&&!v.currencyCode.value);
    form.toggleAttribute("data-dirty",edited);
    status.textContent=edited?t("Unsaved changes","修改尚未保存"):"";
  };
  form.addEventListener("invalid",e=>{
    const group=e.target.closest("details");
    if(group)group.open=true;
  },true);
  run("load");
  return ()=>{task.abort();detach?.();};
}

function inference(options){
  const daily=options.find(o=>o.kind==="products"),stock=options.find(o=>o.kind==="stock");
  const through=stock?.through||daily?.through||unique(options.map(o=>o.through));
  const span=(Date.parse(through)-Date.parse(daily?.from))/86400000+1;
  return {through:through||"",currency:unique(options.map(o=>o.currency)),
    period:span<=7?"single":span===14&&new Date(through).getUTCDay()===0&&!daily?.transactions?"pair":"recent"};
}
// No extra workbook copy or expanded rows are sent to the browser. The file
// ticket selects the immutable original. Replaying history always holds out
// the last seven days, so the decision week cannot see its own outcome.
export function weeklyWindow(through,period){
  const history=period==="history";
  const end=history?shift(through,-7):through;
  return {through:end,period:history?"recent":period,start:shift(end,period==="single"?-6:-13),
    review:history?{through,period:"single",start:shift(end,1)}:null};
}

export function matchForm(info,saved){
  const valid=info.options.filter(o=>!o.missing.length);
  const solo=o=>valid.filter(v=>o.kind===v.kind).length===1;
  const picked=valid.filter(solo);
  const {through}=inference(picked);
  const rows=info.options.map((o,n)=>matches(o,n,solo(o))).join("");
  const base=saved?.baseline;
  const canSave=saved&&!base&&!saved.incompatible;
  const history=canSave&&valid.some(o=>o.kind==="products"&&Date.parse(o.through)-Date.parse(o.from)>=20*86400000);
  return `<form id="opForm">
    <p>${t("Choose one sheet per check. Uses original records without Free analysis filters or exclusions.","每项选一张表。按原始记录核对，不沿用自由分析的筛选和排除。")}</p>
    <div class="opSources">${rows}</div>
    ${!valid.length?`<p role="alert">${t("No complete match. Check the first 20 rows for column names. Try Free analysis for pricing tables.","未找到完整匹配，请检查前 20 行的表头。只有价量表时，可用自由分析。")}</p>`:`
    <div id="opSaved"></div>
    <div class="opSettings opRange">
      <label>${t("Through · UTC","截止日 · UTC")}<input name="through" type="date" required value="${esc(through)}"></label>
      <label data-setting="products">${t("Sales period","销售分析周期")}<select name="period">
        <option value="single">${t("Last 7 days","截至当日的 7 天")}</option>
        <option value="recent">${t("Compare two 7-day periods","近 14 天 · 按周对比")}</option>
        <option value="pair">${t("Two full calendar weeks","两个完整自然周 · 周一至周日")}</option>
        ${history?`<option value="history">${t("Three weeks · review from one file","三周历史复盘 · 使用同一文件")}</option>`:""}
      </select></label>
    </div>
    ${history?`<button type="button" id="opHistory" aria-pressed="false" hidden>
      <strong>${t("Replay three weeks from this file","同文件三周复盘")}</strong>
      <span>${t("Use 14 days as the baseline, then review the last 7 days. Confirm each save separately.",
        "用前 14 天建立基准，再用最后 7 天复盘。每次保存都需确认。")}</span></button>`:""}
    <p class="opWindow"></p>
    <details class="opRules" open><summary>${t("Settings for this analysis","本次分析设置")}</summary>
      ${ruleFields()}
      <p class="opNotes opBasis"></p>
      <p class="opNotes opScopeHelp"></p>
    </details>
    <label class="opPick"><input required type="checkbox" name="confirmed">${t("I confirm the selected sheets, coverage, fields and units.","我确认已选工作表、覆盖范围、字段与单位。")}</label>
    <button class="labSave" type="submit">${t("Analyze now","立即分析")}</button>`}</form>`;
}

function bind(form,info,run,rules,saved){
  const lists=[...form.querySelectorAll(".opSheet")],v=form.elements;
  if(!v.confirmed)return;
  const box=s=>s.querySelector("input"), opt=s=>info.options[Number(s.dataset.n)];
  const picked=()=>lists.filter(s=>box(s).checked).map(opt);
  let signed=false;
  const edited=new Set();
  const base=saved?.baseline?.rule==="rolling-v1"?saved.baseline:null;
  apply(form,rules);
  const shortcut=form.querySelector("#opHistory");
  if(shortcut)shortcut.onclick=()=>{
    v.period.value=v.period.value==="history"?"recent":"history";
    v.period.dispatchEvent(new Event("change",{bubbles:true}));
  };
  function span(){
    shortcut?.setAttribute("aria-pressed",String(v.period.value==="history"));
    const line=form.querySelector(".opWindow");
    const end=Date.parse(v.through.value);
    if(!Number.isFinite(end)||v.period.disabled){line.textContent="";return;}
    const range=weeklyWindow(v.through.value,v.period.value);
    line.textContent=range.start+" – "+range.through+"  ·  "+(range.review?
      t("Save these two weeks first. Then review ","先分析并保存这两周，再复盘 ")+range.review.start+" – "+range.review.through:
      range.period==="pair"?t("Complete weeks required","须完整覆盖两个自然周"):
        t("Sales outside this window are excluded","仅统计区间内销售记录"));
  }
  function update(){
    const items=picked(),selected=items.map(o=>o.kind);
    const defaults=inference(items);
    const sales=items.find(o=>o.kind==="products");
    const review=base&&sales&&items.length===1;
    const history=v.period.querySelector('[value="history"]');
    if(history){
      history.disabled=!sales||items.length!==1||!(Date.parse(sales.through)-Date.parse(sales.from)>=20*86400000);
      if(history.disabled&&v.period.value==="history")edited.delete("period");
      history.hidden=history.disabled;
      shortcut.hidden=history.disabled;
    }
    if(!edited.has("through"))v.through.value=review?shift(base.end,7):defaults.through;
    if(!edited.has("period"))v.period.value=review?"single":defaults.period;
    if(!edited.has("currency"))setCurrency(v,defaults.currency||(review?base.currency:rules?.currency)||"");
    if(!edited.has("basis"))v.basis.value=(review?base.basis:rules?.basis)||"";
    signed=items.some(o=>o.transactions);
    for(const s of lists)for(const field of s.querySelectorAll("select"))field.disabled=!box(s).checked;
    for(const el of form.querySelectorAll("[data-setting]")){
      const field=el.querySelector("select,input");
      el.hidden=!selected.includes(el.dataset.setting)||(signed&&field===v.basis);
      field.disabled=el.hidden;
    }
    form.querySelector(".opBasis").textContent=signed?
      t("Confirm signed units × actual unit price. Negative amounts are reversals, deducted once. Without a row ID each line counts separately. No profit estimate.",
        "按数量 × 成交单价计算净交易额，负数只扣一次。没有行号时每行单独计算，不推算利润。"):
      selected.includes("products")?t("Use one row per product per day, including zero sales. Cost is the net variable cost for the whole line.",
        "每日每商品一行，零销售也需记录。成本为整行净变动成本。"):"";
    form.querySelector(".opScopeHelp").textContent=[
      selected.includes("stock")&&t("Stock uses shipments over the last 14 days.","库存按近 14 天出库量核对。"),
      selected.includes("invoices")&&t("Use payments applied by the closing date.","应收按截止日已核销金额计算。"),
      t("Amounts are not converted.","金额不换汇。")
    ].filter(Boolean).join(" ");
    form.querySelector(".labSave").disabled=!selected.length;
    span();
  }
  for(const s of lists)box(s).onchange=()=>{
    if(box(s).checked)for(const other of lists)if(s!==other&&opt(s).kind===opt(other).kind)box(other).checked=false;
    update();
  };
  update();
  form.oninput=form.onchange=e=>{
    if(e.target.name!=="confirmed"){
      editCurrency(v,e.target);
      if(e.target.name)edited.add(e.target===v.currencyCode?"currency":e.target.name);
      v.confirmed.checked=false;
      form.parentElement.querySelector(".opResult").replaceChildren();
      span();
    }
  };
  form.addEventListener("invalid",e=>{const group=e.target.closest("details");if(group)group.open=true;},true);
  form.onsubmit=e=>{
    e.preventDefault();
    const chosen={};
    for(const s of lists.filter(s=>box(s).checked)){
      const o=opt(s),mapping=Object.fromEntries([...s.querySelectorAll("select")].map(f=>[f.dataset.key,Number(f.value)]));
      chosen[o.kind]={sheet:o.sheet,mapping};
    }
    const {through,period,review}=weeklyWindow(v.through.value,chosen.products?v.period.value:"pair");
    run({chosen,through,period,currency:currencyValue(v),
      basis:signed?"net":v.basis.value||"gross",age:+v.age.value,cycle:+v.cycle.value,confirmed:v.confirmed.checked},review);
  };
}
export function weeklyTotals(data){
  if(!data?.weeks?.length)return "";
  const n=v=>v==null?"—":v.toLocaleString("en-AU");
  const cash=v=>v==null?"—":(v/100).toLocaleString("en-AU",{minimumFractionDigits:2,maximumFractionDigits:2});
  const signed=data.transactions;
  const headers=[t("Period","日期范围"),t("Days with records","有记录天数"),t("Products","商品数"),
    signed?t("Positive units","正向件数"):t("Units","销量"),signed?t("Net amount","净交易额"):t("Net sales","净销售额")];
  if(!signed)headers.push(t("Contribution","贡献额"));
  const rows=data.weeks.map(w=>[w.week+" – "+w.through,n(w.days),n(w.items),n(w.qty),cash(w.net),...(signed?[]:[cash(w.contribution)])]);
  return `<section class="opTotals"><div class="labLine"><b>${t("Weekly totals","每周汇总")}</b>
      <span>${t("Included","纳入")} ${n(data.included)} / ${n(data.rows)} ${t("rows","行")}${data.excluded?" · "+t("Outside period","区间外")+" "+n(data.excluded):""}</span></div>
      <div class="labScroll" tabindex="0"><table><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
        <tbody>${rows.map(row=>`<tr>${row.map((v,i)=>`<td><span aria-hidden="true">${esc(headers[i])}</span>${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody>
      </table></div>
      ${data.normalizedPrices?`<small>${t("Excel unit prices adjusted for floating-point precision","已校正 Excel 浮点尾差的单价")} · ${n(data.normalizedPrices)}</small>`:""}
    </section>`;
}

// Compare server results only within one confirmed scope and one open dialog.
export function ruleDelta(previous,report){
  const changed=[];
  for(const [kind,keys,measure] of [
    ["products",["week","sku"],"contribution"],
    ["stock",["id"],"state"],["customers",["customer"],"state"]
  ]){
    const id=row=>keys.map(key=>row[key]);
    const before=new Map(previous[kind].map(r=>[JSON.stringify(id(r)),r[measure]]));
    for(const row of report[kind]){
      const key=JSON.stringify(id(row));
      if(before.has(key)&&before.get(key)!==row[measure])
        changed.push([kind,id(row).join(" · "),measure,before.get(key),row[measure]]);
    }
  }
  return changed;
}

export function rollingAction(state,choices,transactions){
  if(!state||state.incompatible||!choices?.chosen?.products||choices.confirmed!==true)return null;
  const base=state.baseline;
  if(!base)return ["recent","pair"].includes(choices.period)?"save":null;
  if(base.rule!=="rolling-v1"||choices.period!=="single"||choices.through!==shift(base.end,7))return null;
  if(base.currency!==choices.currency||base.basis!==choices.basis||base.transactions!==!!transactions)return null;
  return "next";
}

export function rollingForm(op,through,updating=false){
  const save=op==="save",box=save?"opConsent":"opReviewConsent";
  return `<div class="opCommit">
    <strong>${save?t("Keep these two weeks as a baseline","保留两周基准"):updating?
      t("Check revised week three","订正第三周"):t("Review week three","复盘第三周")} · ${shift(through,save?-13:-6)} – ${esc(through)}</strong>
    <label class="opPick"><input type="checkbox" required id="${box}"><span>${save?
      t("Save sales summaries, watchlist, row references and duplicate checks locally for up to 28 days. No raw rows. Access ends at expiry. Records are cleared on next access.",
        "同意在本机保存销售汇总、跟踪商品、原行位置和查重标识，最多 28 天，不保存原始行。到期后无法读取，下次访问时清理。"):
      t("I confirm the same scope, currency and sales rules. Save this week’s summary and row references. Keep earlier reviews. Access ends at the original expiry and records clear on next access.",
        "我已核实范围、币种和销售口径一致，同意保存本周汇总和原行位置。保留此前复盘，按原期限到期后无法读取，下次访问时清理。")}</span></label>
    <button type="button" class="labSave" id="${save?"opSave":"opReview"}" disabled>${save?t("Save baseline","保存基准"):t("Save and compare","保存并复盘")}</button>
    <p class="opNotice" role="status"></p>
  </div>`;
}

export async function writeRolling(request,id,ticket,state,choices,transactions,op,consent,signal){
  signal.throwIfAborted();
  if(consent!==true||!ticket||!["save","next"].includes(op)||rollingAction(state,choices,transactions)!==op||
    (op==="next"&&(!state.version||!(state.expires*1000>Date.now()))))throw Object.assign(Error("Check scope"),{code:"weekly_changed"});
  const result=await request("/"+id+"/operating/"+op,{
    method:"POST",cache:"no-store",redirect:"error",signal,headers:{"Content-Type":"application/json"},
    body:JSON.stringify({ticket,choices,consent,version:op==="save"?"":state.version})
  });
  signal.throwIfAborted();
  if(!result?.version||!(result.expires*1000>Date.now())||result.baseline?.rule!=="rolling-v1"||
    !Array.isArray(result.records)||!Array.isArray(result.reports)||op==="next"&&!result.reports.length)
    throw Object.assign(Error("Check saved work"),{code:"weekly_changed"});
  return result;
}

export function saveError(e){
  const notes={
    duplicate:t("Check for duplicate row IDs within or across weeks. Saved results are unchanged.","请检查行号是否在周内重复或与其他周重叠，原记录未改。"),
    coverage:t("Check the selected dates. The file must contain records for each week.","请核实所选日期，每周都应有记录。"),
    period:t("Use the seven days immediately after the baseline.","请使用紧接基准结束日的 7 天。"),
    early:t("Wait until this week ends before reviewing it.","待该周结束后再复盘。"),
    rule:t("Check the original sales basis, currency and type of records.","请核对原基准的销售口径、币种与记录类型。"),
    full:t("Version limit reached. Use a new project to preserve this history.","已达到版本上限，请用新项目接续以保留此处历史。"),
    busy:t("Another check is running. Wait for it to finish, then retry.","正在执行其他检查，结束后再试。"),
    expired:t("Access expired. Check the file and saved baseline again.","授权已过期，请重新核实项目文件和基准。")
  };
  if(e.code==="operating_issue"&&Object.hasOwn(hint(),e.reason)){
    const cell=/^[A-Z]{0,2}[1-9][0-9]{0,6}$/.test(e.cell)?e.cell+" · ":"";
    return cell+(notes[e.reason]||hint()[e.reason])+" "+t("Correct the file and upload again.","订正文件后重新上传。");
  }
  const code=e.code?.replace(/^(weekly_|preview_)/,"");
  return Object.hasOwn(notes,code)?notes[code]:t("Save unconfirmed. Reopen the project file and check saved work before trying again.",
     "保存结果未确认，请重新打开项目文件，核实已存记录后再试。");
}

export function mountFileCheck(host,current,request,render,table,close,journal){
  const {id,title,weekly}=current;
  const task=new AbortController();
  let expire,last,info,timer,saved;
  host.innerHTML=`<div class="labLine"><b>${esc(title)}</b><span>${t("Original file","原始文件")}</span></div>
    <p class="opNotice" role="status"></p><div class="opMain"></div>`;
  const notice=host.querySelector(".opNotice"), main=host.querySelector(".opMain");
  function savedLink(){
    const node=main.querySelector("#opSaved");
    if(!node||!saved?.baseline&&!saved?.incompatible)return;
    const base=saved.baseline;
    node.innerHTML=`<div class="opJournalLink"><span>${base?.rule==="rolling-v1"?
      t("Baseline","基准")+" · "+esc(base.start)+" – "+esc(base.end)+" / "+t("Week three","第三周")+" · "+shift(base.end,1)+" – "+shift(base.end,7)+" · "+esc(base.currency):
      t("This project has a separate daily comparison. Continue it under saved work.","此项目已有单独的每日明细对比，请在已存记录中接续。")}</span>
      <button type="button" id="opOpenJournal">${t("Saved work & decisions","跨周记录与决策")}</button></div>`;
    node.querySelector("button").onclick=()=>{close();journal.reveal();};
  }
  function offer(node,choices,transactions,review){
    const op=rollingAction(saved,choices,transactions);
    if(!op){
      if(!saved.baseline&&!saved.incompatible)node.textContent=t("Choose two weeks to save a baseline.","选择两周对比后可保存基准。");
      if(saved?.baseline?.rule==="rolling-v1")node.textContent=t("To review week three, choose the next 7 days with the same type of sales, currency and refund rules.",
        "如要复盘第三周，请选择紧接基准的 7 天，并核对销售类型、币种与退款口径。");
      return;
    }
    node.innerHTML=rollingForm(op,choices.through,saved.reports.length>0);
    const checkbox=node.querySelector("input"),button=node.querySelector("button"),line=node.querySelector(".opNotice");
    checkbox.onchange=()=>{button.disabled=!checkbox.checked;};
    button.onclick=async()=>{
      if(!checkbox.checked||button.disabled||main.inert||task.signal.aborted)return;
      main.inert=true;button.disabled=true;
      const started=Date.now();
      const pending=()=>{line.textContent=(op==="save"?t("Checking and saving the baseline…","正在复核并保存基准…"):
        t("Checking week three and comparing results…","正在核对第三周并比较结果…"))+" "+Math.floor((Date.now()-started)/1000)+"s";};
      line.setAttribute("aria-busy","true");pending();timer=setInterval(pending,1000);
      try{
        const result=await writeRolling(request,id,info.ticket,saved,choices,transactions,op,checkbox.checked,task.signal);
        if(!node.isConnected||task.signal.aborted)return;
        const matched=result.matchedRevision;
        const message=op==="save"?t("Two-week baseline saved.","已保存两周基准。"):
          matched>0&&matched<result.reports.length?t("An earlier revision matched. Showing the latest saved review.","与历史版本一致，保留并展示最新复盘。"):
          result.version===saved.version?t("Already saved. No duplicate added.","已保存过，未重复登记。"):t("Review saved.","复盘已保存。");
        saved=result;
        if(op==="next"&&node.classList.contains("opFollow"))node.closest(".opRolling").replaceChildren(node);
        savedLink();
        journal.accept(result,message);
        node.innerHTML=`<div class="opJournalLink" role="status"><strong>${message}</strong>
          <button type="button">${t("Decisions & history","决策与历史版本")}</button></div>
          ${op==="next"?`<div class="opJournalReport">${rollingReport(result.baseline,result.reports.at(-1))}
            <p>${t("Changes do not prove that an action caused the outcome.","前后变化不能证明由行动所致。")}</p></div>`:
            review?'<div class="opFollow"></div>':`<p>${t("Return with the next project file for week three.","下次上传第三周的项目文件，即可复盘。")}</p>`}`;
        node.querySelector("button").onclick=()=>{close();journal.reveal();};
        if(op==="save"&&review)offer(node.querySelector(".opFollow"),{...choices,period:"single",through:review.through},transactions,null);
        node.scrollIntoView({block:"nearest"});
      }catch(e){
        if(task.signal.aborted)return;
        checkbox.checked=false;
        line.textContent=saveError(e);
        if([401,403,404,409,410].includes(e.status)&&e.code!=="preview_busy"||!e.status){
          saved=null;
          journal.reset();
          main.replaceChildren();
          notice.textContent=saveError(e);
          notice.scrollIntoView({block:"nearest"});
        }
      }finally{clearInterval(timer);main.inert=false;line.removeAttribute("aria-busy");}
    };
  }
  async function send(choices,review){
    const inspect=!choices;
    main.inert=true;notice.setAttribute("aria-busy","true");
    main.querySelector(".opResult")?.replaceChildren();
    notice.textContent=inspect?t("Reading visible sheets and matching columns…","正在识别可见工作表与字段…"):t("Checking rows and reconciling amounts…","正在核对原始行与金额…");
    const start=Date.now();
    const elapsed=document.createElement("span");
    elapsed.setAttribute("aria-hidden","true");notice.append(elapsed);
    timer=setInterval(()=>{elapsed.textContent=" "+Math.floor((Date.now()-start)/1000)+"s";},1000);
    if(!inspect)notice.scrollIntoView({block:"nearest"});
    try{
      const response=await request("/"+id+"/operating/"+(inspect?"inspect":"check"),{
        method:"POST",cache:"no-store",redirect:"error",signal:task.signal,headers:{"Content-Type":"application/json"},
        body:JSON.stringify(inspect?{}:{ticket:info.ticket,choices})
      });
      if(inspect){
        try{response.defaults=(await prefs(request,task.signal)).rules;}
        catch(e){if([401,403,404,410].includes(e.status))throw e;response.unavailable=true;}
        if(journal&&response.options.some(o=>o.kind==="products"&&!o.missing.length)){
          try{saved=await journalRequest(request,"load",{},task.signal);}
          catch(e){if([401,403].includes(e.status))throw e;response.journalUnavailable=true;}
        }
      }
      if(task.signal.aborted||!host.isConnected)return;
      if(response.until*1000<=Date.now()){close();return;}
      clearTimeout(expire);
      expire=setTimeout(close,Math.min(response.until,saved?.expires||Infinity)*1000-Date.now());
      notice.textContent="";
      if(inspect){
        info=response;
        main.innerHTML=matchForm(info,saved)+'<div class="opResult" tabindex="-1"></div>';
        bind(main.querySelector("form"),info,send,info.defaults,saved);
        savedLink();
        if(info.journalUnavailable)notice.textContent=t("Saved work unavailable. Reopen before saving a new comparison.","暂时无法核实已存记录，保存跨周分析前请重新打开。");
        if(info.unavailable)notice.textContent=t("Saved settings unavailable. Check these values manually.","项目口径暂不可用，请手动核实本次设置。");
      }else{
        const {report,gaps,evidence,gapCount}=response;
        const scope=JSON.stringify([response.revision,choices.chosen,choices.currency,choices.through,choices.period]);
        const rules=JSON.stringify([choices.basis,choices.age,choices.cycle]);
        const compare=last?.scope===scope&&last.rules!==rules?last.report:null;
        const changes=compare?ruleDelta(compare,report):[];
        const result=main.querySelector(".opResult");
        const sales=report.summary?.products;
        const canReview=!!rollingAction(saved,choices,sales?.transactions);
        const insights=transactionInsights(sales,evidence.products,table,canReview);
        // A signed transaction sheet never establishes profit. Show this
        // permanent limitation once, separate from correctable input errors.
        const errors=gaps.filter(([k,,code])=>!(insights&&k==="products"&&code==="transaction_cost")).map(([k,cell,code])=>{
          const explanation=k==="customers"&&code==="coverage"?
            t("Check for valid orders and enough purchase history to cover the reorder cycle.","请检查是否有有效购买记录，以及观察期是否覆盖复购周期。"):
            hint()[code]||t("Check IDs, amounts and dates in this sheet.","请核实这张表的编号、金额和日期。");
          return `<li>${esc(evidence[k].sheet)} ${esc(cell)} · ${esc(explanation)}</li>`;
        });
        const sources=k=>`<details><summary>${k==="products"&&report.summary?.products?.transactions?t("Sales & reversals","销售与冲销"):labels()[k]} · ${esc(evidence[k].sheet)}</summary>
          ${evidence[k].total>evidence[k].rows.length?`<p>${t("Source sample","原行示例")} · ${evidence[k].rows.length} / ${evidence[k].total}</p>`:""}
          ${table(["#",...evidence[k].columns],evidence[k].rows)}</details>`;
        const partial=changes.length&&Object.keys(choices.chosen).some(k=>
          report.summary?.[k]?.groups>report[k].length||compare?.summary?.[k]?.groups>compare[k].length);
        const formula=sales?.transactions?t("Net amount = signed quantities × unit price, summed by week.","净交易额按带符号数量 × 单价，逐行计算后按周相加。"):choices.basis==="gross"?t("Sales − settled refunds − line cost","折后销售额 − 已结算退款 − 整行净变动成本"):t("Net sales − line cost. Refunds are already deducted.","净销售额 − 整行净变动成本。退款已扣除。");
        const currency=choices.currency==="XXX"?t("Original units · currency unspecified","原表单位 · 币种未注明"):esc(choices.currency);
        result.innerHTML=`<div class="labLine"><b>${t("Priority review","优先核查")} · ${currency}</b>
            <span>${esc(choices.through)} · ${esc(response.revision)}</span></div>
          ${compare?`<p>${t("Same file · flags before and after the rule change","同一文件 · 口径调整前后的提示数")}　${compare.total} → ${report.total}</p>`:""}
          ${partial?`<small>${t("Row-level changes compare only groups visible in both previews.","明细差异仅对照两次预览中都可见的分组。")}</small>`:""}
          ${insights}
          ${errors.length?`<ul class="opGaps">${errors.join("")}${gapCount>gaps.length?`<li>${t("Total issues","共需核实")} · ${gapCount}</li>`:""}</ul>`:""}
          ${weeklyTotals(sales)}
          ${choices.chosen.products?`<p class="opNotes">${formula}</p>`:""}
          ${render(report,choices,changes)}
          <details class="opRaw"><summary>${t("Check original records","核对原始记录")}</summary>
          ${Object.keys(evidence).map(sources).join("")}</details>
          ${saved&&sales?.weeks?.length?'<div class="opRolling" tabindex="-1"></div>':""}
          ${weekly&&sales?.weeks?.length===2&&!sales.transactions&&choices.period==="pair"&&sales.rows<=2000&&sales.weeks.every(w=>w.items<=100)?`<button type="button" class="opWeekly">${t("Compare daily product totals","查看商品日汇总对比")}</button>`:""}`;
        last={scope,rules,report};
        const rolling=result.querySelector(".opRolling");
        if(rolling)offer(rolling,choices,sales.transactions,review);
        const jump=result.querySelector(".opGoReview");
        if(jump&&rolling)jump.onclick=()=>{
          // Navigate only. Both the baseline and the review still need explicit consent.
          (rolling.querySelector("input,button")||rolling).focus({preventScroll:true});
          rolling.scrollIntoView({block:"nearest"});
        };
        const next=result.querySelector(".opWeekly");
        if(next)next.onclick=()=>{close();weekly();};
        main.inert=false;
        result.focus({preventScroll:true});result.scrollIntoView({block:"start"});
      }
    }catch(e){
      if(task.signal.aborted)return;
      if([401,403,404,409,410].includes(e.status)&&e.code!=="preview_busy"){
        saved=null;
        journal?.reset();
        main.replaceChildren();
      }
      notice.textContent=e.status===413?t("Check file, row and column limits or split by complete periods.","请核实文件大小、行列及字段长度，或按完整周期拆分。"):
        e.code==="preview_busy"?t("Another check is running. Reopen after it finishes.","正在处理其他任务，请在完成后重新打开。"):
        t("Check the file version, column types and access, then reopen.","请核实文件有效期、字段类型及访问权限后重开。");
    }finally{clearInterval(timer);main.inert=false;notice.removeAttribute("aria-busy");}
  }
  send();
  return ()=>{task.abort();clearInterval(timer);clearTimeout(expire);};
}
