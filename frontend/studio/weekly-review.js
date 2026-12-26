// Ephemeral rehearsal. No free text, owner labels or actions leave this view.
import {choiceOf,letter,mappingFor,sameChoice} from "./weekly-fields.js";
import {t,esc} from "./views.js";

export function shift(day,offset){
  return new Date(Date.parse(day+"T00:00:00Z")+offset*86400000).toISOString().slice(0,10);
}
const invalid=code=>{throw Object.assign(Error("Review unavailable"),{code:"weekly_"+code});};
function cents(value){
  const [whole,part=""]=value.split(".");
  return BigInt(whole+part.padEnd(2,"0"));
}
function decimal(v){
  const sign=v<0n?"-":"",n=v<0n?-v:v;
  return sign+n/100n+"."+String(n%100n).padStart(2,"0");
}
function compare(a,b,render){
  if(a===null||b===null)return {delta:null,percent:null};
  const change=b-a,abs=change<0n?-change:change;
  // A zero or negative base has no ordinary growth rate.
  const percent=a>0n?(change<0n?"−":"")+decimal((abs*10000n+a/2n)/a)+"%":null;
  return {delta:render(change),percent};
}

export function totals(items,metric){
  const units=metric==="units",show=units?String:decimal;
  function sum(index){
    let value=0n;
    for(const item of items){
      const week=item.weeks[index];
      if(week.days!==7||week[metric]==null)return null;
      value+=units?BigInt(week.units):cents(week[metric]);
    }
    return items.length?value:null;
  }
  const a=sum(0),b=sum(1);
  return {prior:a===null?null:show(a),current:b===null?null:show(b),...compare(a,b,show)};
}

export function brief(items,currency){
  const line=(key,label)=>{
    const v=totals(items,key);
    return `<div><small>${label}</small><strong>${esc(v.current??"—")}</strong>
      <span>${t("Previous","上期")} ${esc(v.prior??"—")} · ${t("Change","变化")} ${esc(v.delta??"—")}
      · ${esc(v.percent??"—")}</span></div>`;
  };
  return `<div class="wkNumbers">
      ${line("units",t("Units shipped","发货件数"))}
      ${line("contribution",t("Contribution","贡献额")+" · "+esc(currency))}
    </div>
    <small>${t("All listed products. Incomplete totals are withheld. Growth requires a positive baseline.",
      "汇总全部列示商品。数据不全时不报该项合计，基准为零或负数时不报增长率。")}</small>`;
}

export function advice(f){
  return f.urgency==="overdue"?t("Confirm the next ordering window before acting.","请先核实下一次补货窗口。"):
    f.kind==="risk"?t("Reconcile costs and refunds before reordering.","补货前先核对成本与退款。"):
      t("Verify demand and stock before considering a small trial.","先核对需求和库存，再考虑小范围试验。");
}

const choices={
  accept:["Accept","采纳"],modify:["Modify","调整后采纳"],defer:["Defer","暂缓"],reject:["Reject","拒绝"]
};
const acts=c=>["accept","modify"].includes(c);
const option=([key,label])=>`<option value="${key}">${t(...label)}</option>`;
const period=s=>shift(s.end,1)+" – "+shift(s.end,7);

export function decision(s,f,values){
  const item=s.items.find(i=>i.product===f.product);
  if(!s.findings.includes(f)||!item||!Object.hasOwn(choices,values.choice)||!values.reason?.trim()||
    !values.owner?.trim()||(values.choice==="modify"&&!values.plan?.trim())||
    (values.target&&!/^-?\d{1,16}(?:\.\d{1,2})?$/.test(values.target)))invalid("decision");
  return {product:f.product,kind:f.kind,advice:advice(f),receipt:s.receipt,version:s.revision,rule:s.rule,
    owner:values.owner.trim(),choice:values.choice,reason:values.reason.trim(),
    plan:values.choice==="modify"?values.plan.trim():null,target:values.target?decimal(cents(values.target)):null,
    baseline:item.weeks[1].contribution,currency:s.currency,period:period(s),executed:false};
}

export function recordAction(s,d,values){
  if(d.receipt!==s.receipt||!acts(d.choice)||d.executed||!values.proof?.trim()||!values.action?.trim()||
    !/^\d{4}-\d{2}-\d{2}$/.test(values.date)||values.date<s.asOf.slice(0,10)||values.date>shift(s.end,7)||
    !Number.isFinite(Date.parse(values.date))||shift(values.date,0)!==values.date)invalid("execution");
  return {...d,executed:true,date:values.date,action:values.action.trim(),proof:values.proof.trim()};
}

function entryForm(s,f,index){
  const id="entry"+index;
  return `<details class="wkEntry" id="${id}"><summary>${t("Record a decision","记录决策")} · ${esc(f.product)}</summary>
    <form autocomplete="off">
      <p>${esc(advice(f))} · ${t("Review week","复盘周")} ${period(s)}</p>
      <div class="wkFields">
        <label>${t("Decision","选择")}<select name="choice" required>
          <option value="">${t("Choose","请选择")}</option>${Object.entries(choices).map(option).join("")}</select></label>
        <label>${t("Owner alias","负责人代号")}<input name="owner" maxlength="32" required></label>
        <label>${t("Target contribution, optional","目标贡献额，可选")} · ${esc(s.currency)}
          <input name="target" inputmode="decimal" maxlength="20" placeholder="0.00"></label>
      </div>
      <label class="wkLine" hidden>${t("Revised plan","调整后的计划")}<input name="plan" maxlength="160"></label>
      <label class="wkLine">${t("Reason","选择理由")}<input name="reason" maxlength="160" required></label>
      <button type="submit" class="border">${t("Record choice","记录选择")}</button>
    </form></details>`;
}

function actionForm(s){
  return `<form autocomplete="off"><div class="wkFields">
    <label>${t("Action taken","实际行动")}<input name="action" required maxlength="160"></label>
    <label>${t("Action date","行动日期")}<input type="date" name="date" min="${esc(s.asOf.slice(0,10))}" max="${shift(s.end,7)}" required></label>
    <label>${t("Evidence reference","凭据编号")}<input name="proof" required maxlength="64"></label>
    </div><button type="submit" class="border">${t("Record execution","登记已执行")}</button></form>`;
}

function logText(d){
  return `<p><b>${esc(d.product)} · ${t(...choices[d.choice])}</b> · ${esc(d.owner)} · ${esc(d.reason)}</p>
    <p>${esc(d.advice)} ${esc(d.plan||"")}</p>
    <p>${t("Baseline","基准贡献额")} ${esc(d.baseline??"—")} ${esc(d.currency)} · ${t("Target","目标")} ${esc(d.target??"—")}
       · ${d.period} · ${esc(d.version)}</p>
    <p>${d.executed?t("Execution recorded","已登记执行")+" · "+esc(d.date)+" · "+esc(d.action)+" · "+esc(d.proof):
        t("No execution recorded","尚未登记执行")}</p>`;
}

export function reviewPanel(s){
  const complete=s.items.every(item=>item.weeks.every(w=>w.days===7));
  if(!complete||s.asOf.slice(0,10)>shift(s.end,7))return `<p>${t(
    "To review another week, supply complete days and a decision time in the next week.",
    "要复盘下一周，请补齐两周的经营日，并将决策时点设在紧接着的一周内。")}</p>`;
  return `<section id="wkReview">
    <h3>${t("Decisions & review","决策与复盘")}</h3>
    <small>${t("Rehearsal only. Use aliases and references. Notes stay in this panel and clear when closed, replaced or expired.",
      "仅供演练。请使用代号和凭据编号。记录只在本面板内，收起周检查、换文件或过期即清除。")}</small>
    ${s.findings.map((f,i)=>entryForm(s,f,i)).join("")}
    <details id="wkNext"><summary>${t("Review the following week","导入第三周并复盘")} · ${period(s)}</summary>
    <p>${t("Record decisions and actions first. The review locks these entries. Upload the following seven days for the same products. Columns are matched again.",
      "请先记录决策和已执行的行动，复盘完成后锁定记录。上传同一批商品接下来的完整七天，系统会重新匹配字段。")}</p>
    <form id="nextForm" autocomplete="off">
      <div class="wkFields">
        <label>${t("Next week · CSV / XLSX","第三周 · CSV / XLSX")}<input type="file" id="nextFile" accept=".csv,.xlsx" required></label>
        <label>${t("Review time","复盘时点")} · ${esc(s.zone)}<input id="nextAsOf" type="datetime-local" min="${shift(s.end,8)}T00:00" required></label>
      </div>
      <label class="wkLine">${t("Other influences · promotion, stock, traffic or unknown","其他影响因素，如促销、库存、客流或未知")}
        <input name="factors" maxlength="180" required></label>
      <label class="wkConsent"><input type="checkbox" id="nextConfirm" required>
        ${t("I verified the same products, units, sales and refund basis, costs, currency and time zone.",
          "我已确认商品范围、单位、销售与退款口径、成本、币种和时区一致。")}</label>
      <button class="primary" type="submit">${t("Compare weeks","生成复盘")}</button>
    </form></details><div id="wkOutcome" tabindex="-1"></div>
  </section>`;
}

// An unlocatable missing amount must not be shown as a completed review.
function checkLocations(result){
  const {items,nextStart,nextRows,nextGaps=[]}=result;
  if(!Array.isArray(nextGaps)||nextGaps.length>nextRows*2)invalid("changed");
  const current=new Map(items.map(i=>[i.product,i.current]));
  const days=new Set(Array.from({length:7},(_,i)=>shift(nextStart,i)));
  const cells=new Set(),products=new Set();
  const coordinate=i=>letter(result.nextMapping?result.nextMapping.cols[i]:i);
  for(const gap of nextGaps){
    const {product,date,row,column,field,reason}=gap??{};
    const value=current.get(product);
    if(!value||value.contribution!==null||!days.has(date)||!Number.isInteger(row)||row<2||row>2001||
       !((column===coordinate(6)&&field==="NetVariableCost"&&reason==="missing_cost"&&value.cost==null)||
         (column===coordinate(5)&&field==="RefundAmount"&&reason==="missing_refund"&&result.basis==="gross"&&value.refund==null))||
       cells.has(field+row))invalid("changed");
    cells.add(field+row);
    products.add(product);
  }
  if(items.some(i=>i.current.contribution===null&&!products.has(i.product)))invalid("changed");
}

export async function requestNext(request,file,next,s,asOf,signal){
  const extension=f=>f?.name.split(".").pop().toLowerCase();
  const fmt=extension(file),nextFormat=extension(next);
  for(const source of [file,next]){
    if(!["csv","xlsx"].includes(extension(source))||!source.size)invalid("format");
    if(source.size>2*1024**2)invalid("limit");
  }
  if(!(s.until*1000>Date.now()))invalid("expired");
  const {ticket,until,basis,zone,receipt}=s;
  const options={ticket,until,basis,zone,asOf:s.asOf,confirmed:true,receipt,
    nextConfirmed:true,nextFormat,split:file.size,nextAsOf:asOf};
  if(s.sourceMapping)options.mapping=choiceOf(s.sourceMapping);
  if(mappingFor(next))options.nextMapping=mappingFor(next);
  const out=await request("/weekly/"+fmt+"/followup",{method:"POST",redirect:"error",signal,
    headers:{"Content-Type":"application/octet-stream","X-Weekly":JSON.stringify(options)},body:new Blob([file,next])});
  signal.throwIfAborted();
  if(!(s.until*1000>Date.now()))invalid("expired");
  const fields=["ticket","until","basis","zone","asOf","receipt","revision","rule","currency"];
  if(!out||!sameChoice(options.nextMapping,out.nextMapping)||fields.some(k=>out[k]!==s[k])||!out.followupReceipt||!out.nextRevision||
    out.nextStart!==shift(s.end,1)||out.nextEnd!==shift(s.end,7)||out.nextAsOf!==asOf||
    out.nextRows!==s.items.length*7||out.items?.length!==s.items.length||
    s.items.some(({product,weeks},i)=>{
      const item=out.items[i];
      return item?.product!==product||item.current?.days!==7||
        Object.keys(weeks[1]).some(k=>weeks[1][k]!==item.baseline?.[k]);
    }))invalid("changed");
  checkLocations(out);
  return out;
}

export function missingInputs(gaps){
  if(!gaps?.length)return "";
  const headers=t(["Product","Date","Cell","Column","Reason"],["商品","日期","单元格","字段","原因"]);
  const label=t("Missing inputs in week three","第三周待补数据");
  return `<div class="wkCaution wkMissing">
    <strong>${label} · ${gaps.length}</strong>
    <p>${t("Verify these cells in the source. Leave unknown amounts blank. Only enter zero for a confirmed zero.",
      "请在第三周文件中核对以下单元格。未知金额请留空，只有确认金额为零时才填 0。")}</p>
    <div class="wkGrid" role="region" aria-label="${label}" tabindex="0"><table>
      <thead><tr>${headers.map(v=>`<th scope="col">${v}</th>`).join("")}</tr></thead>
      <tbody>${gaps.map(g=>`<tr><th scope="row">${esc(g.product)}</th><td>${esc(g.date)}</td>
        <td><b>${g.column?esc(g.column):t("Column absent · row ","无对应列 · 行 ")}${esc(g.row)}</b></td><td>${esc(g.field)}</td>
        <td>${g.reason==="missing_cost"?t("Missing net variable cost","缺少净变动成本"):
          t("Missing settled refund","缺少已结算退款")}</td></tr>`).join("")}</tbody>
    </table></div>
  </div>`;
}

function correctionForm(){
  return `<form id="wkCorrection" autocomplete="off">
    <strong>${t("Recheck week three","订正第三周并重验")}</strong>
    <p>${t("Use the same products and dates. Decisions, actions, review time and other influences stay locked. Previous results remain available in this panel.",
      "请保持商品和日期范围一致。决策、行动、复盘时点和其他影响因素已锁定。旧结果会保留在本面板内。")}</p>
    <div class="wkFields"><label>${t("Corrected file · CSV / XLSX","订正文件 · CSV / XLSX")}
      <input id="correctedFile" type="file" accept=".csv,.xlsx" required></label></div>
    <label class="wkConsent"><input id="nextConfirm" type="checkbox" required>
      ${t("I verified the corrections and the original units, sales, refund, cost, currency and time zone definitions.",
        "我已核实订正值，确认单位、销售、退款、成本、币种和时区口径不变。")}</label>
    <button class="primary" type="submit">${t("Recheck corrected file","重新检查订正文件")}</button>
    <p id="wkRepeat" role="alert"></p>
  </form>`;
}

export function outcome(result,entries,factors){
  const items=result.items.map(i=>({product:i.product,weeks:[i.baseline,i.current]}));
  const rows=items.map(item=>{
    const v=totals([item],"contribution"),d=entries.get(item.product);
    const actual=v.current!==null&&v.prior!==null;
    const execution=d?.executed?t("Execution recorded","已登记执行"):
      d?t("No execution recorded","尚未登记执行"):t("No decision","未记录决策");
    const missing=v.prior===null&&v.current===null?t("Missing evidence in both weeks","基期和第三周均证据不足"):
      v.prior===null?t("Missing baseline evidence","基期证据不足"):t("Missing evidence in week three","第三周证据不足");
    const note=!actual?missing:d?.executed&&d.target!=null?
      (cents(v.current)>=cents(d.target)?t("Target reached","达到目标"):t("Below target","未达目标")):"—";
    return `<tr><th scope="row">${esc(item.product)}</th>${[execution,v.prior,d?.target,v.current,v.delta,v.percent,note]
      .map(value=>`<td>${esc(value??"—")}</td>`).join("")}</tr>`;
  });
  const headers=t(["Product","Action","Baseline","Target","Actual","Change","Change %","Review"],
    ["商品","行动","基准贡献额","目标","实际贡献额","变化","变化率","复盘"]);
  return `<h3>${t("Follow-up","第三周复盘")} · ${esc(result.currency)}</h3>
    <p>${esc(result.nextStart)} – ${esc(result.nextEnd)} · ${esc(result.nextRows)} ${t("rows","行")} ·
      ${esc(result.revision)} → ${esc(result.nextRevision)} · ${esc(result.nextAsOf)} ${esc(result.zone)}</p>
    ${missingInputs(result.nextGaps)}
    ${brief(items,result.currency)}
    <p>${t("Other influences","其他影响因素")} · ${esc(factors)}</p>
    <p class="wkCaution">${t("These are full-week observations, including days before any action. They cannot establish cause or return on investment.",
      "按整周对比，可能含行动前的日期。前后变化不能证明行动造成了结果，也不能据此推算投资回报。")}</p>
    <div class="wkGrid" role="region" aria-label="${t("Follow-up by product","商品复盘")}" tabindex="0"><table>
      <thead><tr>${headers.map(v=>`<th scope="col">${v}</th>`).join("")}</tr></thead>
      <tbody>${rows.join("")}</tbody></table></div>`;
}

export function bindReview(report,s,evidence,followup,showError){
  const el=id=>report.querySelector("#"+id);
  const next=el("nextForm");
  if(!next)return;
  const entries=new Map();
  let locked=false;
  function bind(form,build,done){
    form.onsubmit=e=>{
      e.preventDefault();
      if(locked||!form.reportValidity())return;
      try{
        const values=Object.fromEntries(new FormData(form));
        const record=build(values);
        evidence(()=>done(record));
      }catch(err){showError(err);}
    };
  }
  s.findings.forEach((f,i)=>{
    const entry=el("entry"+i);
    const form=entry.querySelector("form"),{choice,plan}=form.elements;
    choice.onchange=()=>{
      plan.closest("label").hidden=choice.value!=="modify";
      plan.required=choice.value==="modify";
      if(!plan.required)plan.value="";
    };
    function display(d){
      entries.set(d.product,d);
      entry.innerHTML=`<summary>${esc(d.product)} · ${t(...choices[d.choice])} ·
        ${d.executed?t("Execution recorded","已登记执行"):t("Choice recorded","选择已记录")}</summary>
        ${logText(d)} ${acts(d.choice)&&!d.executed?actionForm(s):""}`;
      const action=entry.querySelector("form");
      if(action)bind(action,values=>recordAction(s,d,values),display);
      entry.querySelector("summary").focus();
    }
    bind(form,values=>decision(s,f,values),display);
  });
  // Store only the already-rendered, escaped result. No raw file, ticket or
  // editable decision form enters the history of this temporary panel.
  const versions=[];
  function displayReview(result,factors,asOf){
    const output=el("wkOutcome");
    const hash=result.nextRevision,receipt=result.followupReceipt;
    if(versions.some(v=>v.hash===hash&&v.receipt===receipt)){
      el("correctedFile").value="";
      el("wkRepeat").textContent=t("Already reviewed this file. Select a different corrected copy.",
        "该文件已复盘，请选择内容已订正的文件。");
      return;
    }
    const html=outcome(result,entries,factors);
    const older=versions.map(({hash,html})=>
      `<details><summary>${t("Previous result","先前结果")} · ${esc(hash)}</summary>${html}</details>`).join("");
    output.innerHTML=html+older;
    versions.unshift({hash,html,receipt});
    if(result.nextGaps?.length){
      output.querySelector(".wkMissing").insertAdjacentHTML("afterend",correctionForm());
      const form=el("wkCorrection"),file=el("correctedFile"),confirm=el("nextConfirm");
      form.oninput=e=>{
        if(e.target!==confirm)confirm.checked=false;
        el("wkRepeat").textContent="";
      };
      form.onsubmit=e=>{
        e.preventDefault();
        if(!confirm.checked||!form.reportValidity())return;
        confirm.checked=false;
        followup(file.files[0],asOf,revised=>displayReview(revised,factors,asOf));
      };
    }
    output.focus();
    output.scrollIntoView({block:"start"});
  }
  const consent=el("nextConfirm");
  next.oninput=e=>{if(e.target!==consent)consent.checked=false;};
  next.onsubmit=e=>{
    e.preventDefault();
    if(locked||!consent.checked||!next.reportValidity())return;
    const factors=next.elements.factors.value.trim();
    if(!factors)return showError({code:"weekly_factors"});
    const pending=[...el("wkReview").querySelectorAll(".wkEntry form")].some(form=>
      [...new FormData(form).values()].some(v=>v.trim()));
    if(pending)return showError({code:"weekly_unsaved"});
    const asOf=el("nextAsOf").value;
    followup(el("nextFile").files[0],asOf,result=>{
      locked=true;
      s.findings.forEach((f,i)=>{
        const entry=el("entry"+i);
        if(entries.has(f.product))entry.querySelector("form")?.remove();
        else entry.remove();
      });
      el("wkNext").remove();
      displayReview(result,factors,asOf);
    });
  };
}
