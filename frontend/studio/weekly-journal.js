// Disposable rehearsal only. A saved baseline and its actions require separate
// consent. Never read the unsaved notes in the one-session review panel.
import {transactionInsights} from "./weekly-insights.js";
import {mappingFor} from "./weekly-fields.js";
import {esc,t} from "./views.js";
import {glyph} from "./orbit.js";
import {advice,brief,missingInputs,shift} from "./weekly-review.js";

const choices={accept:["Accept","采纳"],modify:["Modify","调整后采纳"],defer:["Defer","暂缓"],reject:["Reject","拒绝"]};
const states={superseded:["Earlier revision","已有修订"],unexecuted:["No execution recorded","未登记执行"],pending:["Awaiting review","待复盘"],
  insufficient:["Missing evidence","证据不足"],observed:["Observed change","观察到的变化"]};
const stamp=x=>new Date(x*1000).toLocaleString(t("en-AU","zh-CN"));
const consent=(name,text)=>`<label class="wkConsent"><input type="checkbox" required name="${name}">${text}</label>`;
const submit=caption=>`<button type="submit" class="primary">${caption}</button>`;
const field=(name,label,length,required=false)=>`<label>${label}<input name="${name}" maxlength="${length}" ${required?"required":""}></label>`;
const invalid=code=>{throw Object.assign(Error("Journal unavailable"),{code:"weekly_"+code});};

export async function journalRequest(request,op,data,signal,file=null){
  signal.throwIfAborted();
  const init={method:"POST",redirect:"error",cache:"no-store",signal};
  let path="/weekly-journal/"+op;
  if(op==="save"||op==="next"){
    const fmt=file?.name?.split(".").pop().toLowerCase();
    if(!["csv","xlsx"].includes(fmt)||!file.size)invalid("format");
    if(file.size>2*1024*1024)invalid("limit");
    if(data.confirmed!==true)invalid("confirm");
    if(op==="next"&&mappingFor(file))data={...data,mapping:mappingFor(file)};
    init.headers={"Content-Type":"application/octet-stream","X-Weekly":JSON.stringify(data)};
    if(op==="save"){
      if(!(data.until*1000>Date.now()))invalid("expired");
      init.headers["X-Retain"]="summary-28d";
    }
    init.body=file;
    path+="/"+fmt;
  }else{
    if(op==="record"&&data.consent!==true)invalid("confirm");
    if(["forget-actions","erase"].includes(op)&&data.confirmed!==true)invalid("confirm");
    if(!["load","record","forget-actions","erase"].includes(op))invalid("changed");
    init.headers={"Content-Type":"application/json"};
    init.body=JSON.stringify(data);
  }
  const result=await request(path,init);
  signal.throwIfAborted();
  if(!result||!Array.isArray(result.reports)||!Array.isArray(result.records))invalid("changed");
  if(result.baseline){
    if(!result.version||!(result.expires*1000>Date.now()))invalid("expired");
  }else if(!["load","erase"].includes(op)||result.records.length||result.reports.length)invalid("changed");
  return result;
}

const rolling=b=>b?.rule==="rolling-v1";
function recommendation(base,f){
  if(!rolling(base))return advice(f);
  if(base.transactions)return t("Check reversals and missing trading days before changing orders. Net amount is not profit.",
    "先核对冲销与交易日覆盖，再调整订货。净交易额不能说明盈亏。");
  return f.kind==="risk"?advice(f):t("Verify demand and line costs before changing stock.","先核对需求与整行成本，再决定是否调整库存。");
}

function decisionForm(base){
  if(!base.findings.length)return "";
  return `<details><summary>${t("Record or update a decision","登记或修改决策")}</summary>
    <form id="wjRecord" autocomplete="off">
      <p>${t("Actions are self-reported. To compare against a target, save the execution and target before both the end of week three and its first import.",
        "行动为自行登记。只有在第三周结束前，且在首次导入该周数据前登记执行和目标，才判断是否达标。")}</p>
      <div class="wkFields">
        <label>${t("Finding","发现")}<select name="product">${base.findings.map(f=>`<option value="${esc(f.product)}">${esc(f.product)}</option>`).join("")}</select></label>
        <label>${t("Decision","选择")}<select name="choice" required><option value="">${t("Choose","请选择")}</option>
          ${Object.entries(choices).map(([key,v])=>`<option value="${key}">${t(...v)}</option>`).join("")}</select></label>
        ${field("owner",t("Owner alias","负责人代号"),32,true)}
      </div>
      <p id="wjAdvice"></p>
      <div class="wkFields">
        ${field("reason",t("Reason","选择理由"),160,true)}
        ${field("plan",t("Revised plan","调整后的计划"),160)}
        ${field("target",(base.transactions?t("Target net amount (optional)","目标净交易额（可选）"):t("Target contribution (optional)","目标贡献额（可选）"))+" · "+esc(base.currency),20)}
      </div>
      <div id="wjExecution" hidden>
        <small>${t("Only complete these fields for an action already taken. Include its reference and other influences.",
          "仅在已执行时填写以下四项，请提供凭据和其他影响因素。")}</small>
        <div class="wkFields">
          ${field("action",t("Action taken","实际行动"),160)}
          <label>${t("Action date","行动日期")}<input name="date" type="date" min="${esc(base.asOf.slice(0,10))}" max="${shift(base.end,7)}"></label>
          ${field("proof",t("Evidence reference","凭据编号"),64)}
          ${field("factors",t("Other influences or unknown","其他影响因素或未知"),160)}
        </div>
      </div>
      ${consent("consent",t("Save this decision and any execution details with this baseline. Keep earlier versions until removal or expiry.",
        "同意将本次决策和已填执行信息随基准保存，保留历次版本至删除或过期。"))}
      ${submit(t("Save decision","保存决策"))}
      <button id="wjDiscard" type="button" class="border">${t("Discard unsaved edits","放弃未保存的修改")}</button>
      <p id="wjDraft" role="alert" tabindex="-1"></p>
    </form></details>`;
}

function history(entry,base,current){
  const f=base.findings.find(v=>v.product===entry.product);
  const observed=current&&entry.status==="observed"&&entry.delta!=null;
  return `<article>
    <strong>${esc(entry.product)} · ${t(...choices[entry.choice])} · ${esc(entry.owner)}</strong>
    <small>${esc(stamp(entry.recordedAt))}${entry.afterReport?t(" · Recorded after results"," · 结果出具后补录"):""}
      ${entry.late?t(" · Retroactive entry · no target verdict"," · 期后补录，不判断达标"):""}</small>
    <p>${esc(recommendation(base,f))} ${esc(entry.plan||"")} · ${esc(entry.reason)}</p>
    ${entry.action?`<p>${esc(entry.date)} · ${esc(entry.action)} · ${t("Reference","凭据")} ${esc(entry.proof)} · ${t("Other influences","其他影响")} ${esc(entry.factors)}</p>`:""}
    <p>${t("Review due","复盘日")} ${esc(entry.reviewOn)} · ${t("Target","目标")} ${esc(entry.target||"—")} ${esc(base.currency)}
      ${current?" · "+t(...states[entry.status]):""}
      ${observed?esc(entry.delta)+" "+esc(base.currency)+(entry.late||entry.afterReport||entry.met==null?"":" · "+(entry.met?t("Target reached","达到目标"):t("Below target","未达目标"))):""}</p>
  </article>`;
}

function report(base,r,previous){
  const old=new Map(previous?.items.map(i=>[i.product,i.weeks[1]]));
  const headers=t(["Product","Baseline","Week three","Change","Units"],["商品","基准贡献额","第三周贡献额","贡献额变化","第三周销量"]);
  const metric={units:t("Units","销量"),cost:t("Cost","成本"),sales:t("Sales","销售额"),refund:t("Refund","退款"),contribution:t("Contribution","贡献额")};
  if(previous)headers.push(t("Revision · before → after","修订前 → 修订后"));
  return `<p>${esc(r.nextStart)} – ${esc(r.nextEnd)} · ${esc(r.nextAsOf)} · ${esc(r.revision)}</p>
    ${brief(r.items,base.currency)}
    ${missingInputs(r.nextGaps)}
    <div class="wkGrid" tabindex="0" role="region" aria-label="${t("Week three","第三周")}">
      <table><thead><tr>${headers.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>
      ${r.items.map(({product,weeks:[a,b],delta})=>{
        const prior=old.get(product);
        const changes=prior?Object.keys(metric).filter(k=>b[k]!==prior[k]).map(k=>
          metric[k]+" "+esc(prior[k]??"—")+" → "+esc(b[k]??"—")):[];
        return `<tr><th scope="row">${esc(product)} ${changes.length?t("· Revised","· 已修订"):""}</th>
          ${[a.contribution,b.contribution,delta,b.units].map(v=>`<td>${esc(v??"—")}</td>`).join("")}
          ${prior?`<td>${changes.join("<br>")||"—"}</td>`:""}</tr>`;
      }).join("")}
    </tbody></table></div>`;
}

// A project-file journal retains full-scope totals and a small watchlist.
// A missing day or absent product must never be rendered as zero.
function amount(cents){
  if(!Number.isSafeInteger(cents))return "—";
  const n=Math.abs(cents);
  return (cents<0?"-":"")+Math.floor(n/100).toLocaleString("en-AU")+"."+String(n%100).padStart(2,"0");
}
const savedUnit=base=>base.currency==="XXX"?t("Original units · currency unspecified","原表单位 · 币种未注明"):esc(base.currency);
function savedTable(headers,rows){
  return `<div class="wkGrid" tabindex="0" role="region" aria-label="${esc(headers[0])}">
    <table><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(([key,...cells])=>`<tr><th scope="row">${esc(key)}</th>${cells.map(v=>`<td>${esc(v??"—")}</td>`).join("")}</tr>`).join("")}</tbody></table>
  </div>`;
}

export function rollingReport(base,review){
  const scope=review||base,tx=base.transactions;
  const net=tx?t("Net amount","净交易额"):t("Net sales","净销售额");
  const metric=tx?net:t("Contribution","贡献额");
  const weeks=review?[base.weeks[1],review.week]:base.weeks;
  const headings=[t("Period","日期范围"),t("Days recorded","有记录天数"),t("Products","商品数"),
    tx?t("Positive units","正向件数"):t("Units","销量"),net,...(tx?[]:[metric])];
  const total=savedTable(headings,weeks.map(w=>[w.week+" – "+w.through,w.days,w.items,w.qty,amount(w.net),...(tx?[]:[amount(w.contribution)])]));
  const list=scope.items.map(({product,weeks:[a,b],delta})=>[
    product,amount(a?.[base.metric]),amount(b?.[base.metric]),...(review?[scope.comparable?delta:null]:[])
  ]);
  const reasons={coverage:t("Missing dates","日期覆盖不完整"),products:t("Product coverage changed","商品范围有变动"),
    missing:t("Missing amounts","金额缺失"),
    transaction_cost:t("No verified costs. Only the net amount is available.","缺少已核实成本，仅可核算净交易额。")};
  const explain=code=>Object.hasOwn(reasons,code)?reasons[code]:t("Check source coverage and values","请核实数据范围与取值");
  const gaps=scope.gaps||[];
  return `${review?`<p>${esc(review.nextStart)} – ${esc(review.nextEnd)} · ${esc(review.revision)}</p>`:""}
    ${tx&&base.currency==="XXX"?`<p class="wjCaution">${t("Currency unspecified. Check that all amounts share one unit.","原表未注明币种。请核对金额单位是否一致。")}</p>`:""}
    ${transactionInsights({transactions:tx,weeks,investigation:scope.investigation})}
    ${total}
    ${tx?`<small>${t("Net transaction amounts include reversals. Profit cannot be inferred.","净交易额已计入冲销，不能据此推断利润。")}</small>`:""}
    ${scope.comparable?"":`<p class="wjCaution">${t("Not comparable","暂不可比")} · ${esc((scope.reasons||[]).map(explain).join(" / "))}
      ${t("Check missing days and amounts. A dash means unknown.","请核实缺少的日期或金额，横线表示未知。")}</p>`}
    ${gaps.length?`<details><summary>${t("Check source cells","需核实原表")} · ${scope.gapCount}</summary>
      ${gaps.map(([,cell,code])=>`<p>${cell?esc(cell)+" · ":""}${esc(explain(code))}</p>`).join("")}</details>`:""}
    ${list.length?`<p>${t("Week two watchlist · up to three products","第二周跟踪商品 · 最多三项")} · ${metric} · ${savedUnit(base)}</p>
      ${savedTable([t("Product","商品"),...weeks.map(w=>w.week),...(review?[t("Change","变化")]:[])],list)}`:""}
    ${review?"":base.findings.map(f=>`<p><strong>${esc(f.product)} · ${f.kind==="risk"?t("Check","待核实"):t("Watch","跟踪")}</strong> ${esc(recommendation(base,f))}</p>`).join("")}`;
}

function eraseForm(id,text){
  return `<form id="${id}" autocomplete="off">
    ${consent("confirmed",text)}
    <button type="submit" class="border">${id==="wjForget"?t("Delete decisions and actions","删除决策和行动"):t("Delete all saved weeks","删除全部跨周记录")}</button>
  </form>`;
}

export function journalView({baseline:b,expires,reports,records}){
  const last=reports.at(-1);
  const project=rolling(b);
  const show=(r,i)=>project?rollingReport(b,r):report(b,r,reports[i-1]);
  const latest=new Map(records.map(e=>[e.product,e]));
  const earlier=records.filter(e=>latest.get(e.product)!==e);
  const example=b.end==="2026-03-08"&&b.currency==="CNY"&&b.basis==="gross"&&b.zone==="Asia/Shanghai";
  return `<div class="wjSaved">
    <h3>${t("Saved baseline","已保存的基准")} · ${esc(b.revision)}</h3>
    <p>${esc(b.start)} – ${esc(b.end)} · ${savedUnit(b)} · ${esc(b.zone)} · ${esc(b.rule)} ·
      ${b.basis==="gross"?t("Before refunds","销售额未扣退款"):t("After refunds","销售额已扣退款")}</p>
    <small>${t("Decision time","决策时点")} ${esc(b.asOf)} · ${t("Expires by (device time)","最迟到期（设备时间）")} ${esc(stamp(expires))}</small>
    <details ${last?"":"open"}><summary>${t("Baseline report","基准周报")}</summary>
      ${project?rollingReport(b):brief(b.items,b.currency)}
      ${project?"":b.findings.map(f=>`<p><strong>${esc(f.product)} · ${f.kind==="risk"?t("Risk","风险"):t("Opportunity","机会")}</strong> ${esc(advice(f))}</p>`).join("")}
    </details>
    ${[...latest.values()].map(e=>history(e,b,true)).join("")}
    ${earlier.length?`<details><summary>${t("Earlier decisions","历史决策")} · ${earlier.length}</summary>
       ${earlier.reverse().map(e=>history(e,b,false)).join("")}</details>`:""}
    ${project?"":decisionForm(b)}
    ${last?`<h3>${t("Latest review","最新复盘")} · ${reports.length}</h3>${show(last,reports.length-1)}`:""}
    ${project?decisionForm(b):""}
    ${last||records.length?`<p>${t("A change alone does not prove the action caused it. Check for promotions, supply changes and other factors.",
      "前后变化不能证明由行动所致，请核对促销、供货等其他影响。")}</p>`:""}
    ${reports.slice(0,-1).map((r,i)=>`<details><summary>${t("Previous review","历史复盘")} · ${i+1}</summary>${show(r,i)}</details>`).join("")}
    <details><summary>${last?t("Check a corrected file","上传订正文件重验"):t("Add week three","接续第三周")} · ${shift(b.end,1)} – ${shift(b.end,7)}</summary>
      ${project?`<p>${t("Use the project file above or upload a new revision there. Check the next seven days with the same currency and sales rules. Corrections keep previous reviews.",
        "请使用上方项目原件或上传新版本。按相同币种和销售口径核对紧接着的 7 天，订正后保留此前复盘。")}</p>
        <button type="button" class="border" id="wjProject">${t("Go to project file","前往项目文件")}</button>`:`
      <form id="wjNext" autocomplete="off">
        ${example?`<button type="button" class="border" id="wjExample">${t("Use synthetic week three","使用第三周合成数据")}</button>`:""}
        <div class="wkFields">
          <label>${t("Week three","第三周")} · CSV / XLSX<input type="file" name="file" accept=".csv,.xlsx" required></label>
          <label>${t("Review time","复盘时点")} · ${esc(b.zone)}
            <input type="datetime-local" name="nextAsOf" min="${shift(b.end,8)}T00:00" required value="${esc(last?.nextAsOf||"")}"></label>
        </div>
        ${consent("confirmed",t("I verified the same products, amounts, refund basis, currency, time zone and rule. Save the weekly summary and gap locations.",
          "我已确认商品、金额、退款口径、币种、时区及规则一致，同意保存周汇总及缺失位置。"))}
        ${submit(t("Save and compare","保存并比较"))}
      </form>`}
    </details>
    <details><summary>${t("Withdraw permission and delete","撤回授权并删除")}</summary>
      ${records.length?eraseForm("wjForget",t("Delete all decisions, actions and their earlier versions only.","仅删除全部决策、执行记录及其历史版本。")):""}
      ${eraseForm("wjErase",t("Delete this baseline, reports and all associated decisions and actions.","删除基准、周报及全部关联决策和行动。"))}
    </details>
  </div>`;
}

const messages={
  full:["This journal is full. Review it before starting a new project.","已达到版本上限，请先查看记录，再用新项目接续。"],
  changed:["This project or baseline changed. Reload saved work before retrying.","项目或基准已变化，请重新载入已保存的记录再试。"],
  expired:["This authorization expired. Check two comparable weeks again.","授权已过期，请重新导入并核实可比的两周。"],
  rule:["The rules differ. Load the saved project and start again with two comparable weeks.","口径已变化。请载入已存记录，重新导入两期可比数据。"],
  early:["The period is still open or the chosen time is in the future. Review after it closes.","评价窗口未结束或所选时点尚未到，请在结束后复盘。"]
};

function bindDecision(form,state){
  const fields=form.elements,base=state.baseline;
  const execution=form.querySelector("#wjExecution"),warning=form.querySelector("#wjDraft");
  const keys=["owner","choice","reason","plan","target","action","date","proof","factors"];
  let product,original;
  const update=()=>{
    const choice=fields.choice.value;
    fields.plan.closest("label").hidden=choice!=="modify";
    fields.plan.required=choice==="modify";
    execution.hidden=!["accept","modify"].includes(choice);
  };
  fields.choice.onchange=update;
  function restore(){
    product=fields.product.value;
    original=state.records.findLast(r=>r.product===product);
    for(const key of keys)fields[key].value=original?.[key]??"";
    form.querySelector("#wjAdvice").textContent=recommendation(base,base.findings.find(f=>f.product===product));
    fields.consent.checked=false;
    warning.textContent="";
    update();
  }
  function guard(){
    if(!keys.some(k=>fields[k].value!==(original?.[k]??"")||fields[k].validity?.badInput))return false;
    fields.product.value=product;
    form.closest("details").open=true;
    warning.textContent=t("Save your decision or discard the edits before continuing.",
      "当前决策或执行记录有未保存的修改。请先保存或明确放弃修改。");
    warning.focus();
    return true;
  }
  fields.product.onchange=()=>{if(!guard())restore();};
  form.querySelector("#wjDiscard").onclick=restore;
  restore();
  return guard;
}

export function mountJournal(root,request,valid,weeklyError,example,onBusy=()=>{}){
  let source,state,pending,timer,guard;
  const get=id=>root.querySelector("#wj"+id);
  function expire(){
    const delay=state.expires*1000-Date.now();
    // The maximum retention exceeds a browser timer's signed 32-bit interval.
    if(delay>0)timer=setTimeout(expire,Math.min(86400000,delay));
    else refresh(null,"",t(...messages.expired));
  }
  function refresh(next,message="",error=""){
    clearTimeout(timer);
    pending?.abort();pending=null;
    state=next;guard=null;onBusy(false);
    const project=root.hasAttribute?.("data-project");
    const action=project&&!state?.baseline&&!source&&!state?.incompatible;
    const feedback='<p id="wjMessage" role="status" tabindex="-1"></p><p id="wjError" role="alert" tabindex="-1"></p>';
    root.innerHTML=`<summary>${glyph("history",17)}${state?.baseline?t("Saved weekly review","已保存的跨周复盘"):source?
      t("Save these two weeks","保存这两周的结果"):t("Saved analyses","已保存的分析")}${action?
        `<small>${t("Review sales or add the next week","查看销售对比或跟进下一周")}</small>`:""}</summary>
      <div class="wjStart">
        ${action?feedback:`<small>${rolling(state?.baseline)||(!source&&!state?.baseline&&document.querySelector?.('meta[name="enterprise-demo"]')?.content==="synthetic")?
          t("One baseline per project · Saved locally for up to 28 days","每项目一份基准 · 本机最多保留 28 天"):
          document.querySelector?.('meta[name="studio-practice"]')?
          t("Synthetic data only · One baseline per project · Saved locally for up to 28 days",
            "仅限合成演练 · 每项目一份基准 · 本机最多保留 28 天"):
          t("Synthetic data only · One baseline per project · 28 days or until this demo stops",
          "仅限合成演练 · 每项目一份基准 · 最多保存 28 天，演练结束即清除")}</small>`}
        <button type="button" class="border" id="wjLoad">${project&&!source?t("Refresh","刷新"):t("Load saved work","载入已存记录")}</button>
      </div>
      <details class="wjPolicy" ${action?"hidden":""}><summary>${t("Storage and access","保存与访问规则")}</summary>
        <p>${t("Load after signing in again. Edits never extend access. Renaming or trashing a project invalidates its journal, even after restore. To replace a baseline, load and delete its saved weeks first.",
          "重新登录后可手动载入，修改不续期。项目重命名或移入回收站后记录失效，恢复项目也无法找回。如需更换基准，请先载入并删除原跨周记录。")}</p>
      </details>
      ${action?"":feedback}
      ${state?.incompatible?eraseForm("wjErase",t("Delete the incompatible baseline and all related records.","删除口径不兼容的基准及全部关联记录。")):
        state?.baseline?journalView(state):source?`<form id="wjSave" autocomplete="off">
          ${consent("consent",t("Save product summaries, findings and duplicate checks. No original rows or temporary notes. Decisions need separate permission.",
            "同意保存商品周汇总、发现和查重标识，不含原行或临时笔记。决策须另行授权。"))}
          ${submit(t("Save baseline","保存基准"))}
        </form>`:""}`;
    get("Message").textContent=message;
    get("Error").textContent=error;
    if(state?.expires)expire();
    get("Load").onclick=()=>run("load",{});
    // Only a deliberate click reads saved work. Programmatic opens, including
    // accepting a new result or restoring a draft, must never trigger a read.
    if(action)root.querySelector("summary").onclick=event=>{
      if(root.open||!valid()||pending)return;
      event.preventDefault();
      root.open=true;
      run("load",{});
    };
    function bind(id,callback){
      const form=get(id);
      if(!form)return;
      form.oninput=e=>{
        for(const box of form.querySelectorAll('input[type="checkbox"]'))if(e.target!==box)box.checked=false;
      };
      form.onsubmit=e=>{
        e.preventDefault();
        if(form.reportValidity())callback(form.elements);
      };
    }
    if(state?.version){
      const {version,baseline:b}=state;
      bind("Erase",f=>run("erase",{version,confirmed:f.confirmed.checked}));
      if(!b)return;
      bind("Forget",f=>run("forget-actions",{version,confirmed:f.confirmed.checked}));
      if(b.findings.length){
        guard=bindDecision(get("Record"),state);
        bind("Record",f=>{
          const record={version,consent:f.consent.checked};
          for(const key of ["product","choice","owner","reason","plan","target","action","date","proof","factors"]){
            record[key]=f[key].closest("[hidden]")?"":f[key].value.trim();
          }
          run("record",record);
        });
      }
      if(rolling(b))get("Project").onclick=()=>{
        if(guard?.())return;
        const check=root.closest("#weekly").querySelector("#wkCheck");
        const target=check.hidden?root.closest("#weekly").querySelector("#wkUpload"):check;
        target.focus();
        target.scrollIntoView({block:"center"});
      };
      if(get("Example"))get("Example").onclick=()=>{
        const f=get("Next").elements,files=new DataTransfer();
        files.items.add(example);
        f.file.files=files.files;
        f.file.setCustomValidity("");
        f.file.form.querySelector(".wkNextMatch")?.remove();
        f.nextAsOf.value=state.reports.at(-1)?.nextAsOf||"2026-03-16T10:00";
        f.confirmed.checked=false;
      };
      bind("Next",f=>run("next",{version,confirmed:f.confirmed.checked,nextAsOf:f.nextAsOf.value,
        rule:b.rule,basis:b.basis,zone:b.zone,currency:b.currency},f.file.files[0]));
    }else if(source){
      bind("Save",f=>{
        if(f.consent.checked)run("save",source.opts,source.file);
      });
    }
  }
  async function run(op,data,file){
    if(!root.open||!valid()||pending)return;
    if(state?.expires&&state.expires*1000<=Date.now())return refresh(null,"",t(...messages.expired));
    if((op==="load"||op==="next")&&guard?.()){
      if(get("Next"))get("Next").elements.confirmed.checked=false;
      return;
    }
    const controller=pending=new AbortController();
    onBusy(true);
    const controls=root.querySelectorAll("input,button,select");
    for(const el of controls)el.disabled=true;
    get("Message").textContent=t("Checking saved work…","正在核对记录…");
    get("Error").textContent="";
    try{
      const result=await journalRequest(request,op,data,controller.signal,file);
      if(!root.open||!valid()||pending!==controller)return;
      const message=result.incompatible?t(...messages.rule):op==="load"?
        (result.baseline?t("Saved work loaded.","已载入记录。"):t("Nothing saved yet. Analyze two weeks of sales and save the results to see them here.","还没有记录。保存两周的销售分析后，可以在这里继续跟进。")):
        op==="erase"||op==="forget-actions"?t("Deleted.","已删除。"):
        op==="next"&&Number.isInteger(result.matchedRevision)&&result.matchedRevision>=1&&result.matchedRevision<result.reports.length?
          t(`This matches earlier revision ${result.matchedRevision}. It was not applied. Revision ${result.reports.length} is still current.`,
            `与历史版本 ${result.matchedRevision} 相同，未应用该版本。当前仍为最新版本 ${result.reports.length}。`):
        result.version===state?.version?t("Already saved. No duplicate added.","已保存过，未重复登记。"):t("Saved.","已保存。");
      refresh(result,message);
      get("Message").focus();
    }catch(e){
      if(!root.open||!valid()||pending!==controller)return;
      const code=e.code?.replace(/^weekly_/,"");
      const text=Object.hasOwn(messages,code)?t(...messages[code]):!e.status&&!code?
        t("Result unknown. Reload saved work to check before retrying.","结果未确认。请重新载入已存记录，核实后再试。"):weeklyError(e,op==="next"?"followup":op);
      if([401,403,404,409,410].includes(e.status)||["expired","changed","rule"].includes(code))refresh(null,"",text);
      else{
        get("Message").textContent="";
        get("Error").textContent=text;
        for(const box of root.querySelectorAll('input[type="checkbox"]'))box.checked=false;
      }
      get("Error").focus();
    }finally{
      if(pending===controller){
        pending=null;onBusy(false);
        for(const el of controls)el.disabled=false;
      }
    }
  }
  function reset(){
    source=null;
    root.open=false;
    refresh(null);
  }
  root.ontoggle=()=>{
    if(root.open)return;
    if(!pending&&valid()&&guard?.()){
      root.open=true;
      get("Draft").focus();
    }else refresh(null);
  };
  return {reset,busy:()=>!!pending,guard:()=>guard?.(),
    accept(result,message){
      if(!valid()||pending||guard?.())return false;
      source=null;
      refresh(result,message);
      root.open=true;
      return true;
    },
    reveal(){
      if(!valid()||pending||guard?.())return;
      // A dialog may have stayed open across a revocation from another
      // session. Never reopen its cached decisions or reports on demand.
      refresh(null);
      root.open=true;
      root.querySelector("summary").focus();
      root.scrollIntoView({block:"start"});
      return run("load",{});
    },
    offer(file,opts){
    source={file,opts};
    refresh(null);
  }};
}
