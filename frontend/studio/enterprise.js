import {mountFileCheck,mountSettings} from "./operating-file.js";
import {esc,t} from "./views.js";
import {glyph,planet} from "./orbit.js";

const cash=cents=>cents==null?"—":new Intl.NumberFormat("en-AU",{style:"currency",currency:"AUD"}).format(cents/100);
const label=key=>({
  line:t("Line total","整行合计"),unit:t("Per unit","每件成本"),settlement:t("Settlement date","结算日"),order:t("Order date","订单日"),
  approved:t("Active","生效中"),archived:t("Archived","历史版本"),revoked:t("Revoked","已撤销"),
  current:t("Not due","未到期"),late:t("Reorder overdue","到期未复购"),unknown:t("Check source","待核实"),
  stale:t("Aged, no shipments","积压且无出库"),new:t("Below age limit","未达库龄"),empty:t("Empty lot","本批无库存"),
  moving:t("Moving","有出库"),overdue:t("Overdue","逾期"),pending:t("Not due","未到期"),
  dispute:t("Disputed","争议中"),paid:t("Paid","已结清"),loss:t("Bestseller loss","畅销品亏损"),
  reversal:t("Bestseller reversals","畅销品冲销"),transactions:t("Sales & reversals","销售与冲销"),
  products:t("Product contribution","商品贡献额"),customers:t("Repurchase","客户复购"),stock:t("Inventory","库存"),
  invoices:t("Receivables","应收账款"),state:t("Status","状态"),contribution:t("Contribution","贡献额"),tied:t("Stock value","库存占款"),
  balance:t("Balance","余额"),orders:t("Orders","订单"),refunds:t("Refunds","退款"),lots:t("Lots","库存批次"),
  purchases:t("Purchases","购买记录"),allocations:t("Receipts & credits","收款与贷项")
})[key]??key;

function table(headers,rows){
  return `<div class="labScroll" tabindex="0"><table><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${esc(v??"—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function finding([kind,item,value,context],format=cash){
  const hint={
    loss:context+t(" · Check refunds before restocking."," 当周 · 补货前核实退款和成本。"),
    reversal:context+t(" · Verify reversals for this top seller before restocking."," 当周 · 补货前核对这款销量领先商品的冲销记录。"),
    stale:t("Check stock accuracy and pause new orders for review.","核对实存，复查补货计划。"),
    overdue:t("Reconcile receipts and credits first.","先核销收款和贷项。"),
    late:t("Check the expected interval before outreach. Churn is unconfirmed.","先核实复购周期，尚不能认定流失。")
  };
  return `<article class="labCard"><small>${esc(label(kind))}</small><b>${esc(item)}</b>
    <strong>${kind==="late"?esc(context)+t(" days"," 天"):format(kind==="loss"?-value:value)}</strong>
    <span>${esc(hint[kind])}</span></article>`;
}

function section(name,header,rows,count=""){
  return `<details><summary>${esc(label(name))} <small>${esc(count||rows.length)}</small></summary>${table(header,rows)}</details>`;
}

export function resultHTML(report,changes,archived=false,options=null){
  const format=!options?cash:v=>v==null?"—":(v/100).toLocaleString("en-AU",{minimumFractionDigits:2,maximumFractionDigits:2});
  const show=(name,headers,rows)=>{
    if(!options)return section(name,headers,rows);
    if(!options.chosen[name])return "";
    const stats=report.summary?.[name];
    const sample=rows.some((_,i)=>report[name][i].rowCount>report[name][i].rows.length);
    const sampledCustomers=name==="customers"&&stats?.rows>rows.reduce((n,_,i)=>n+report[name][i].rows.length,0);
    const title=stats?.transactions?"transactions":name;
    const count=stats?.groups>rows.length?` · ${t("Preview","预览")} ${rows.length} / ${stats.groups}`:"";
    return section(title,
      [...headers,sample?t("Source row sample / total rows","原表行号示例 / 总行数"):
        sampledCustomers?t("Source row sample","原表行号示例"):t("Source rows","原表行号")],
      rows.map((r,i)=>{
        const {rows:source,rowCount}=report[name][i];
        return [...r,source.join(", ")+(sample?" / "+(rowCount??source.length):"")];
      }),count);
  };
  const f=v=>v==null?t("No entry","无该项"):typeof v==="number"?format(v):label(v);
  const difference=changes.length?table([t("Week or key","周起始日或编号"),t("Measure","指标"),t("Before","原值"),t("After","新值")],
    changes.map(([kind,k,m,a,b])=>[k,options?label(kind)+" · "+label(m):label(m),f(a),f(b)])):"";
  const comparison=!difference?"":options?
    `<details class="opDelta"><summary>${t("See affected results","查看受影响的结果")} · ${changes.length}</summary>
      <p>${t("The rules changed. This does not indicate a change in business performance.","这里的差异由口径调整产生，不能据此判断经营表现发生变化。")}</p>${difference}</details>`:
    `<h3>${archived?t("Changes at publication","发布时相对当时口径的变化"):t("What changes","与当前口径的差异")}</h3>${difference}`;
  const transactions=!!report.summary?.products?.transactions;
  const missing=report.missing.filter(k=>!(transactions&&k==="products"&&report.summary.products.weeks?.length));
  const sales=!options||options.chosen.products;
  const customers=!options||options.chosen.customers;
  const products=transactions?
    show("products",[t("Week of","周起始日"),t("Product","商品"),t("Positive units","正向件数"),t("Positive sales","正向销售额"),t("Reversals","冲销额"),t("Net amount","净交易额")],
      report.products.map(p=>[p.week,p.sku,p.qty,format(p.sales),format(p.refunds),format(p.net)])):
    show("products",[t("Week of","周起始日"),t("Product","商品"),t("Units","销量"),options?.basis==="net"?t("Net sales","净销售额"):t("Sales","折后销售"),t("Refunds","退款"),t("Cost","变动成本"),label("contribution")],
      report.products.map(p=>[p.week,p.sku,p.qty,format(p.sales),format(p.refunds),format(p.cost),format(p.contribution)]));
  return `${comparison}
    ${missing.length?`<p role="alert">${t("Evidence needed","待补证据")} · ${esc(missing.map(label).join(" / "))}</p>`:""}
    <div class="labCards">${report.findings.map(r=>finding(r,format)).join("")}</div>
    ${report.state==="clear"&&!transactions?`<p>${t("No flags under these rules.","当前口径下无异常。")}</p>`:""}
    <p>${esc(report.total??report.findings.length)} ${transactions?
      t("flags for weekly bestsellers and other selected checks · Up to three shown. Ranks use positive units. Unobserved dates are unknown. Profit cannot be inferred.",
        "项畅销品与其他已选检查提示，最多展示三项。畅销品按周正向件数排名，未记录的日期不按零计。仅凭交易额不能推断成本或利润。"):
      sales?t("flags · Showing up to three. Bestseller losses first, then amounts at risk. No fixed costs included.","项提示 · 最多显示三项，优先列出畅销品亏损，再按涉及金额排序。贡献额不含固定成本。"):
      t("flags · Showing up to three.","项提示 · 最多显示三项。")}</p>
    ${sales&&!transactions||customers?`<p>${sales&&!transactions?t("Weekly ranks. A refund-only week can be negative. ","销量按周排名，仅有退款的周也可能为负。"):""}${customers?t("A missed purchase cycle does not prove churn.","到期未复购不代表已经流失。"):""}</p>`:""}
    ${products}
    ${show("customers",[t("Customer","客户"),t("Last valid order","最后有效购买"),t("Days","天数"),label("state")],report.customers.map(r=>[r.customer,r.last,r.days,label(r.state)]))}
    ${show("stock",[t("Lot","批次"),"SKU",t("Age (days)","库龄（天）"),t("Available","可售"),t("Shipped","出库"),label("state"),label("tied")],report.stock.map(r=>[r.id,r.sku,r.days,r.units,r.shipped,label(r.state),format(r.tied)]))}
    ${show("invoices",[t("Invoice","发票"),t("Days past due","逾期天数"),label("balance"),label("state")],report.invoices.map(r=>[r.id,r.days==null?null:Math.max(0,r.days),format(r.balance),label(r.state)]))}`;
}

function sourceHTML(source){
  return `<details><summary>${t("Source records & calculation","原始记录与计算依据")}</summary>
  <p>${t("Amounts in cents. Contribution = discounted sales − settled refunds − net variable costs. Only valid purchases reset the cycle. Stock requires no shipments over the two weeks. Invoice balance deducts receipts and credits. Disputes are listed separately.",
  "原始金额以分计。贡献额 = 折后销售额 − 已结算退款 − 净变动成本。仅有效购买重置复购周期。积压需两周无出库且达到库龄。发票余额扣除已核销收款和贷项，争议项单列。")}</p>
  ${Object.entries(source).filter(([,rows])=>Array.isArray(rows)&&rows.length).map(([k,rows])=>{
    const keys=Object.keys(rows[0]);
    return `<h4>${esc(label(k))}</h4>${table(keys,rows.map(row=>keys.map(key=>row[key])))}`;
  }).join("")}</details>`;
}

function summary(r){
  return [label(r.refund),label(r.cost),t("Cycle ","复购 ")+r.cycle+t("d"," 天"),t("Stock ","库龄 ")+r.age+t("d"," 天")].join(" · ");
}

function formHTML(r){
  const select=(name,keys)=>`<select name="${name}">${keys.map(k=>`<option value="${k}" ${r[name]===k?"selected":""}>${label(k)}</option>`).join("")}</select>`;
  return `<form class="labForm"><label>${t("Attribute refunds by","退款归属")}${select("refund",["settlement","order"])}</label>
    <label>${t("Cost field","成本字段")}${select("cost",["line","unit"])}</label>
    <label>${t("Reorder cycle · days","复购周期 · 天")}<input name="cycle" type="number" min="7" max="120" required value="${esc(r.cycle)}"></label>
    <label>${t("Stock age · days","积压库龄 · 天")}<input name="age" type="number" min="14" max="180" required value="${esc(r.age)}"></label>
    <button type="submit">${t("Preview impact","预览影响")}</button></form>`;
}

export function mountLab(box,request,available,getCurrent=()=>null,weekly,control){
  if(document.querySelector?.('meta[name="enterprise-demo"]')?.content!=="synthetic")return;
  const get=id=>box.querySelector("#"+id);
  const area=get("weekly"),check=get("wkCheck"),settings=get("wkSettings"),sample=get("wkExample");
  const upload=get("wkUpload"),reuse=get("wkReuse"),error=get("wkFileError");
  const visible=()=>available()&&area.open&&!area.hidden;
  let modal,job,expiry,disposeFile;
  function refresh(){
    if(!visible())return;
    const current=getCurrent();
    get("wkCurrent").textContent=current?current.title:t("What changed this week?","这周有哪些变化？");
    get("wkHint").textContent=current?
      t("Use the current project file. Confirm the dates and fields before running your analysis.",
        "已选用当前项目文件。核对日期和字段后，查看需要跟进的问题。"):
      t("Drop an Excel or CSV file here. Confirm the dates and fields to see what needs attention.",
        "拖入 Excel 或 CSV 文件，确认日期和字段后，查看需要跟进的问题。");
    const mb=Math.floor(control.fileMiB*1024**2/1e6);
    get("wkLimits").textContent=t(
      `Excel (.xlsx) or CSV · About ${mb} MB per file · Up to 8 sheets and 64 columns. Put headers in the first 20 rows.`,
      `Excel（.xlsx）或 CSV，每个文件上限约 ${mb} MB，最多 8 张表、64 列。请将表头放在前 20 行。`);
    check.hidden=!current;
    reuse.hidden=!current?.weekly;
    get("wkImport").querySelector("span").textContent=current?t("Change file","更换文件"):t("Upload a file","上传文件");
    error.textContent="";
  }
  get("modeWeekly").addEventListener("click",refresh);
  reuse.onclick=()=>{if(visible())getCurrent()?.weekly?.();};
  function changeFile(file){
    if(!file||!visible()||modal||!weekly.canUpload())return;
    error.textContent=control.upload(file,true)||"";
  }
  weekly.useProject(changeFile);
  upload.onchange=()=>{
    const file=upload.files[0];upload.value="";
    changeFile(file);
  };
  const drop=box.querySelector(".wkDiagnostics");
  drop.ondragover=e=>{e.preventDefault();e.stopPropagation();drop.classList.add("wkOver");};
  drop.ondragleave=()=>drop.classList.remove("wkOver");
  drop.ondrop=e=>{
    e.preventDefault();e.stopPropagation();drop.classList.remove("wkOver");
    const files=e.dataTransfer.files;
    if(files.length===1)changeFile(files[0]);
    else error.textContent=t("Drop one workbook at a time.","请一次拖入一份工作簿。");
  };
  function close(){
    disposeFile?.();disposeFile=null;job?.abort();clearTimeout(expiry);modal?.remove();modal=null;
  }
  function open(launcher){
    if(!visible()||modal)return;
    const current=getCurrent(),openSettings=launcher===settings,example=launcher===sample;
    if(launcher===check&&!current){refresh();return;}
    if(launcher===check&&weekly.journal?.guard())return;
    const title=openSettings?t("Analysis settings","分析设置"):example?t("Sample weekly report","示例周报"):t("Weekly analysis","每周分析");
    modal=document.createElement("dialog");modal.className="operatingLab "+(openSettings?"opConfig":"opDiagnosis");
    modal.setAttribute("aria-labelledby","labHeading");
    const heading=openSettings?
      `<div><h2 id="labHeading">${title}</h2><p>${t("Only for this project. You can adjust these before each analysis.",
        "仅用于当前项目，分析前还可以调整。")}</p></div><div class="opPlanet">${planet()}</div>`:
      `<div><small>${example?t("SAMPLE DATA · AUD · UTC","示例数据 · 澳元 · UTC"):t("PROJECT · LOCAL","当前项目 · 本机分析")}</small>
      <h2 id="labHeading">${title}</h2></div>`;
    modal.innerHTML=`<header>${heading}
      <button type="button" aria-label="${t("Close","关闭")}">${openSettings?glyph("close",18):"×"}</button></header>
      <div class="labBody">
        ${example?`<p class="opHelp">${t("Explore findings and source rows with built-in data. Changes here only affect this example.",
          "这里用的是内置数据。可以查看风险和原始记录，试改设置不会影响你的文件。")}</p>
          <details class="opPractice"><summary>${t("Try the sample workbook yourself","自己动手试一试")}</summary>
            <p>${t("Use Pricing for free analysis or Daily for weekly analysis. Daily sales are before refunds.",
              "自由分析选 Pricing 表，每周分析选 Daily 表。Daily 表里的销售额未扣退款。")}</p>
            <a class="opTrial" href="/studio/operating-trial.xlsx" download>${t("Download sample Excel file","下载示例 Excel")}</a>
          </details>`:""}
        <div role="status"></div><div class="labData"></div></div>`;
    const dialog=modal;
    document.body.append(dialog);dialog.showModal();
    dialog.onclose=()=>{if(dialog===modal)close();};
    function mayLeave(){
      if(!openSettings)return true;
      if(dialog.querySelector("#opDefaults[data-saving]"))return window.confirm(t(
        "Still saving. Close now and check the result when you reopen settings?",
        "正在保存。现在关闭，稍后重新打开核对结果吗？"));
      return !dialog.querySelector("#opDefaults[data-dirty]")||window.confirm(t("Discard unsaved settings?","放弃还没保存的设置吗？"));
    }
    dialog.oncancel=e=>{if(!mayLeave())e.preventDefault();};
    dialog.querySelector("header button").onclick=()=>{if(mayLeave()){close();launcher.focus();}};
    if(openSettings)dialog.addEventListener("click",event=>{
      const button=event.target.closest("[data-target]");
      if(!button||!visible()||modal!==dialog||!mayLeave())return;
      const target=get(button.dataset.target);
      if(!target)return;
      close();
      if(target.id==="wmMailSettings"){target.click();return;}
      if(target.id==="wkReminder"){
        const toggle=get("wmToggle");
        if(toggle?.getAttribute("aria-expanded")==="true")toggle.click();
        target.open=true;
      }else{
        get("wkReminder").open=false;
        if(target.getAttribute("aria-expanded")!=="true")target.click();
      }
      (target.querySelector("summary")||target).focus();
      target.scrollIntoView({block:"nearest"});
    });
    const data=dialog.querySelector(".labData"),status=dialog.querySelector('[role="status"]');
    if(!example){
      disposeFile=openSettings?mountSettings(data,request,close,{plan:!!get("wmToggle"),mail:!!get("wmMailSettings")}):
        mountFileCheck(data,current,request,(r,opts,changes)=>resultHTML(r,changes,false,opts),table,close,weekly.journal);
      return;
    }
    async function run(op="read",payload={}){
      job?.abort();
      const task=job=new AbortController();
      data.inert=true;
      status.textContent=t("Checking the current project…","正在核对当前项目…");
      try{
        const state=await request("/enterprise/"+op,{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify(payload),signal:task.signal,cache:"no-store",redirect:"error"});
        if(task.signal.aborted||modal!==dialog||!available())return;
        clearTimeout(expiry);
        if(state.expires){
          if(state.expires*1000<=Date.now()){close();return;}
          expiry=setTimeout(close,state.expires*1000-Date.now());
        }
        const {version,rules,history,receipt,active}=state;
        status.textContent=op==="publish"?t("Version saved.","已保存新版本。"):op==="revoke"?t("Revoked. Showing the example.","已撤销，当前显示示例。"):op==="clear"?t("History cleared.","已清除历史。"):"";
        const same=active&&summary(history[active-1].rules)===summary(rules);
        data.innerHTML=`<div class="labLine"><b>${receipt?t("Preview","试算"):active?"V"+active:t("Example rules","示例口径")}</b>
          <span>2026-03-09 – 03-22 · ${t("Built-in example only","仅内置数据")}</span></div>
          <div><details class="sampleRules" ${op==="read"?"":"open"}>
            <summary>${t("Analysis settings · Example rules","分析设置 · 示例口径")}</summary>${formHTML(rules)}
          </details></div>
          <div class="labOutcome">${receipt&&!state.changes.length?`<p>${t("No change to these results.","本次结果无变化。")}</p>`:""}
          ${rules.cost==="unit"?`<p role="alert">${t("Hypothesis only. This source contains line totals. Multiplying them by units again overstates costs. Saving is blocked.","仅供假设试算。此数据的成本已是整行合计，再乘数量会高估成本，已禁止保存。")}</p>`:""}
          ${resultHTML(state.report,state.changes)}${sourceHTML(state.evidence)}
          ${receipt&&!same&&rules.cost==="line"?`<p>${t("Simulate separate analyst, finance and owner approvals. Save only this example in the project for up to one hour. Renaming or trashing ends access.","模拟分析师提交、财务复核、负责人批准。仅保存本项目合成演练，最长一小时，项目改名或移入回收站后失效。")}</p>
            <button class="labSave">${t("Simulate approval & save","模拟审批并保存")}</button>`:""}</div>
          ${history.length?`<h3>${t("Version history","口径历史")} · ${history.length} / 12</h3>
            ${[...history].reverse().map(h=>`<details><summary>V${h.number} · ${label(h.state)} · ${esc(summary(h.rules))}</summary>
              <p>${t("Effective from","生效日期")} ${esc(h.effective)} · ${t("Saved results","已存快照")}</p>${resultHTML(h.report,h.changes,true)}</details>`).join("")}
            <div class="labLine">${active?`<button class="labRevoke">${t("Revoke current version","撤销当前版本")}</button>`:""}
            <button class="labClear">${t("Delete example history","删除演练历史")}</button></div>`:""}`;
        const form=data.querySelector("form");
        form.oninput=()=>{
          data.querySelector(".labOutcome").hidden=true;
          status.textContent=t("Unsaved changes. Preview the new values.","口径已修改，点预览查看新结果。");
        };
        form.onsubmit=e=>{
          e.preventDefault();
          const r=Object.fromEntries(new FormData(form));r.cycle=Number(r.cycle);r.age=Number(r.age);
          run("compare",{version,rules:r});
        };
        const save=data.querySelector(".labSave"),revoke=data.querySelector(".labRevoke"),clear=data.querySelector(".labClear");
        if(save)save.onclick=()=>run("publish",{version,rules,receipt});
        if(revoke)revoke.onclick=()=>{if(confirm(t("Revoke this version and keep the snapshot?","撤销当前版本并保留历史快照？")))run("revoke",{version});};
        if(clear)clear.onclick=()=>{if(confirm(t("Delete all rule versions in this example?","删除此演练的所有口径版本？")))run("clear",{version});};
        dialog.scrollTop=0;
      }catch(e){
        if(task.signal.aborted||modal!==dialog)return;
        data.replaceChildren();
        status.textContent=e?.detail==="enterprise_full"?t("Version limit reached. Reopen to manage history.","已达到版本上限，请重开后管理历史。"):t("Check project access and reopen to load the latest version.","请核实项目权限，重开以读取最新版本。");
      }finally{if(job===task)data.inert=false;}
    }
    run();
  }
  for(const button of [check,settings,sample])button.onclick=()=>open(button);
  return close;
}
