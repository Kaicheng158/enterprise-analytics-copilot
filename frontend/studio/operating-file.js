import {esc,t} from "./views.js";

const kinds=["products","stock","invoices","customers"];
const fields=()=>({
  day:t("Date","日期"),sku:t("Product","商品"),qty:t("Shipped units","发货数量"),sales:t("Discounted sales","折后销售额"),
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
  period:t("Use 14 days from Monday through Sunday ending on the closing date.","核实截止日，销售表需覆盖连续两个周一至周日。"),
  date_measure:t("A date was used as a measure. Supply the verified number.","数值列误填日期，请核实后改为数字。"),
  currency:t("Separate currencies and confirm the currency again.","不同币种请分开，并核对币种。"),
  boolean:t("Replace booleans in the selected measures with verified numbers.","请检查布尔值并改为已核实的数字。"),
  formula:t("Replace formulas with verified values.","请核对公式，并将所选列另存为数值。"),
  date:t("Check the date or use YYYY-MM-DD.","请核对日期或使用 YYYY-MM-DD。"),
  missing:t("Supply missing costs, refunds or other required values. Blanks are not zeros.","请补齐成本、退款或其他缺值，空白不按零计算。"),
  limit:t("Split this sheet into smaller, complete scopes.","请按完整的业务范围拆分表格。"),
  flag:t("Use yes/no or 1/0 for flags.","状态字段请使用是、否或 1、0。")
});
function matches(option,n,only){
  const {kind,missing,title,columns,labels:titles,uncertain}=option;
  const ok=!missing.length, named=fields(), chosen=ok&&only;
  const mapping=Object.entries(columns).map(([key,indexes])=>{
    const choice=uncertain.includes(key);
    const opts=indexes.map(i=>`<option value="${i}">${esc(titles[i])} · #${i+1}</option>`).join("");
    return `<label>${esc(named[key])}<select data-key="${key}" ${choice?"required":""} ${chosen?"":"disabled"}>
       ${choice?`<option value="">${t("Check match","请确认匹配")}</option>`:""}${opts}</select></label>`;
  }).join("");
  return `<section class="opSheet" data-n="${n}">
    <label class="opPick"><input type="checkbox" ${chosen?"checked":""} ${ok?"":"disabled"}>
    <b>${labels()[kind]}</b><span>${esc(title)}</span></label>
    ${ok?`<details ${uncertain.length?"open":""}><summary>${uncertain.length?t("Review matches","需核实匹配"):t("Matched fields","已匹配字段")} · ${Object.keys(columns).length}</summary>
        <div class="opMapping">${mapping}</div></details>`:
      `<small>${t("Missing","缺少")} · ${esc(missing.map(k=>named[k]).join(" / "))}</small>`}
    ${kind==="products"&&ok&&(!columns.refund||!columns.cost)?`<small>${t("Contribution needs line cost and, for pre-refund sales, settled refunds.","计算贡献额需要整行净变动成本，退款前销售额还需要已结算退款。")}</small>`:""}
  </section>`;
}
export function matchForm(info){
  const valid=info.options.filter(o=>!o.missing.length);
  const solo=o=>valid.filter(v=>o.kind===v.kind).length===1;
  const picked=valid.filter(solo);
  const date=unique(picked.map(o=>o.through)), currency=unique(picked.map(o=>o.currency));
  const rows=info.options.map((o,n)=>matches(o,n,solo(o))).join("");
  return `<form id="opForm">
    <p>${t("Choose one sheet per check. Uses the original rows, independently of Free analysis filters.","每项选择一张表。直接核对原始记录，不沿用自由分析的筛选或排除。")}</p>
    <div class="opSources">${rows}</div>
    ${!valid.length?`<p role="alert">${t("No complete match. Check the first 20 rows for column names. Pricing alone can still be explored in Free analysis.","未找到完整匹配，请检查前 20 行的表头。只有价量表时，仍可在自由分析中调查经营变化。")}</p>`:`
    <div class="opSettings">
    <label>${t("Through · UTC","截止日 · UTC")}<input name="through" type="date" required value="${esc(date)}"></label>
    <label>${t("Currency","币种")}<input name="currency" placeholder="AUD" required pattern="[A-Z]{3}" maxlength="3" value="${esc(currency)}"></label>
    <label data-setting="products">${t("Sales basis","销售额口径")}<select name="basis" required>
      <option value="">${t("Confirm refunds","确认退款口径")}</option>
      <option value="gross">${t("Before refunds","未扣退款")}</option><option value="net">${t("Refunds deducted","已扣退款")}</option></select></label>
    <label data-setting="stock">${t("Stock age · days","积压库龄 · 天")}<input name="age" type="number" required min="14" max="180" value="60"></label>
    <label data-setting="customers">${t("Reorder · days","复购周期 · 天")}<input name="cycle" type="number" required min="7" max="120" value="30"></label></div>
    <p class="opNotes">${t("Use daily product totals for two complete Monday–Sunday weeks, net cost per line, stock with 14-day shipments, and applied invoice totals as of the close. No currency conversion.","按商品汇总连续两个周一至周日的每日销量，成本为整行净额。库存按近 14 天出库，发票按截至当日已核销金额。币种不换算。")}</p>
    <label class="opPick"><input required type="checkbox" name="confirmed">${t("I confirm the selected sheets, coverage, fields and units.","我确认已选工作表、覆盖范围、字段与单位。")}</label>
    <button class="labSave" type="submit">${t("Check this file","开始诊断")}</button>`}</form>`;
}

function bind(form,info,run){
  const lists=[...form.querySelectorAll(".opSheet")];
  const box=s=>s.querySelector("input"), opt=s=>info.options[Number(s.dataset.n)];
  function update(){
    const selected=lists.filter(s=>box(s).checked).map(s=>opt(s).kind);
    for(const s of lists)for(const field of s.querySelectorAll("select"))field.disabled=!box(s).checked;
    for(const el of form.querySelectorAll("[data-setting]")){
      el.hidden=!selected.includes(el.dataset.setting);
      el.querySelector("select,input").disabled=el.hidden;
    }
    const button=form.querySelector("button");
    if(button)button.disabled=!selected.length;
  }
  for(const s of lists)box(s).onchange=()=>{
    if(box(s).checked)for(const other of lists)if(s!==other&&opt(s).kind===opt(other).kind)box(other).checked=false;
    update();
  };
  update();
  form.onchange=e=>{
    if(e.target.name!=="confirmed"){
      form.elements.confirmed.checked=false;
      form.parentElement.querySelector(".opResult").replaceChildren();
    }
  };
  form.addEventListener("invalid",e=>{const group=e.target.closest("details");if(group)group.open=true;},true);
  form.onsubmit=e=>{
    e.preventDefault();
    const chosen={};
    for(const s of lists.filter(s=>box(s).checked)){
      const o=opt(s),mapping=Object.fromEntries([...s.querySelectorAll("select")].map(v=>[v.dataset.key,Number(v.value)]));
      chosen[o.kind]={sheet:o.sheet,mapping};
    }
    const v=Object.fromEntries(new FormData(form));
    run({chosen,through:v.through,currency:v.currency,basis:v.basis||"gross",age:Number(v.age||60),cycle:Number(v.cycle||30),confirmed:v.confirmed==="on"});
  };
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

export function mountFileCheck(host,current,request,render,table,close){
  const {id,title,weekly}=current;
  const task=new AbortController();
  let expire,last,info;
  host.innerHTML=`<div class="labLine"><b>${esc(title)}</b><span>${t("Original file","原始文件")}</span></div>
    <p class="opNotice" role="status"></p><div class="opMain"></div>`;
  const notice=host.querySelector(".opNotice"), main=host.querySelector(".opMain");
  async function send(choices){
    const inspect=!choices;
    main.inert=true;
    notice.textContent=inspect?t("Reading visible sheets and matching columns…","正在识别可见工作表与字段…"):t("Checking rows and reconciling amounts…","正在核对原始行与金额…");
    try{
      const response=await request("/"+id+"/operating/"+(inspect?"inspect":"check"),{
        method:"POST",cache:"no-store",redirect:"error",signal:task.signal,headers:{"Content-Type":"application/json"},
        body:JSON.stringify(inspect?{}:{ticket:info.ticket,choices})
      });
      if(task.signal.aborted||!host.isConnected)return;
      if(response.until*1000<=Date.now()){close();return;}
      clearTimeout(expire);expire=setTimeout(close,response.until*1000-Date.now());
      notice.textContent="";
      if(inspect){
        info=response;
        main.innerHTML=matchForm(info)+'<div class="opResult" tabindex="-1"></div>';
        bind(main.querySelector("form"),info,send);
      }else{
        const {report,gaps,evidence}=response;
        const scope=JSON.stringify([response.revision,choices.chosen,choices.currency,choices.through]);
        const rules=JSON.stringify([choices.basis,choices.age,choices.cycle]);
        const compare=last?.scope===scope&&last.rules!==rules?last.report:null;
        const changes=compare?ruleDelta(compare,report):[];
        const result=main.querySelector(".opResult");
        const errors=gaps.map(([k,cell,code])=>`<li>${esc(evidence[k].sheet)} ${esc(cell)} · ${hint()[code]||t("Check IDs, amounts and dates in this sheet.","请核实这张表的编号、金额和日期。")}</li>`);
        const sources=k=>`<details><summary>${labels()[k]} · ${esc(evidence[k].sheet)}</summary>
          ${table(["#",...evidence[k].columns],evidence[k].rows)}</details>`;
        const formula=choices.basis==="gross"?t("Sales − settled refunds − line cost","折后销售额 − 已结算退款 − 整行净变动成本"):t("Net sales − line cost. Refunds are already deducted.","净销售额 − 整行净变动成本。退款已扣除。");
        result.innerHTML=`<div class="labLine"><b>${t("Priority review","优先核查")} · ${esc(choices.currency)}</b>
            <span>${esc(choices.through)} · ${esc(response.revision)}</span></div>
          ${compare?`<p>${t("Same file · flags before and after the rule change","同一文件 · 口径调整前后的提示数")}　${compare.total} → ${report.total}</p>`:""}
          ${errors.length?`<ul class="opGaps">${errors.join("")}</ul>`:""}
          ${choices.chosen.products?`<p>${formula}</p>`:""}
          ${render(report,choices,changes)}
          <details class="opRaw"><summary>${t("Check original records","核对原始记录")}</summary>
          ${Object.keys(evidence).map(sources).join("")}</details>
          ${weekly&&choices.chosen.products?`<button type="button" class="opWeekly">${t("Open the same file in Weekly check","用同一文件继续周检")}</button>`:""}`;
        last={scope,rules,report};
        const next=result.querySelector(".opWeekly");
        if(next)next.onclick=()=>{close();weekly();};
        main.inert=false;
        result.focus({preventScroll:true});result.scrollIntoView({block:"start"});
      }
    }catch(e){
      if(task.signal.aborted)return;
      if([401,403,404,409,410].includes(e.status)&&e.code!=="preview_busy")main.replaceChildren();
      notice.textContent=e.status===413?t("Use a smaller file, up to 8 MiB and 2,000 records per sheet.","请缩小文件，最多 8 MiB，每表 2,000 条记录。"):
        e.code==="preview_busy"?t("Another check is running. Reopen after it finishes.","正在处理其他任务，请在完成后重新打开。"):
        t("Check the file version, column types and access, then reopen.","请核实文件有效期、字段类型及访问权限后重开。");
    }finally{main.inert=false;}
  }
  send();
  return ()=>{task.abort();clearTimeout(expire);};
}
