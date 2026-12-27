import {mountFileCheck} from "./operating-file.js";
import {esc,t} from "./views.js";

const cash=cents=>cents==null?"—":new Intl.NumberFormat("en-AU",{style:"currency",currency:"AUD"}).format(cents/100);
const label=key=>({
  line:t("Line total","整行合计"),unit:t("Per unit","每件成本"),settlement:t("Settlement date","结算日"),order:t("Order date","订单日"),
  approved:t("Active","生效中"),archived:t("Archived","历史版本"),revoked:t("Revoked","已撤销"),
  current:t("Not due","未到期"),late:t("Reorder overdue","到期未复购"),unknown:t("Check source","待核实"),
  stale:t("Aged, no shipments","积压且无出库"),new:t("Below age limit","未达库龄"),empty:t("Empty lot","本批无库存"),
  moving:t("Moving","有出库"),overdue:t("Overdue","逾期"),pending:t("Not due","未到期"),
  dispute:t("Disputed","争议中"),paid:t("Paid","已结清"),loss:t("Bestseller loss","畅销品亏损"),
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
    stale:t("Check stock accuracy and pause new orders for review.","核对实存，复查补货计划。"),
    overdue:t("Reconcile receipts and credits first.","先核销收款和贷项。"),
    late:t("Check the expected interval before outreach. Churn is unconfirmed.","先核实复购周期，尚不能认定流失。")
  };
  return `<article class="labCard"><small>${esc(label(kind))}</small><b>${esc(item)}</b>
    <strong>${kind==="late"?esc(context)+t(" days"," 天"):format(kind==="loss"?-value:value)}</strong>
    <span>${esc(hint[kind])}</span></article>`;
}

function section(name,header,rows){
  return `<details><summary>${esc(label(name))} <small>${rows.length}</small></summary>${table(header,rows)}</details>`;
}

export function resultHTML(report,changes,archived=false,options=null){
  const format=!options?cash:v=>v==null?"—":(v/100).toLocaleString("en-AU",{minimumFractionDigits:2,maximumFractionDigits:2});
  const show=(name,headers,rows)=>{
    if(!options)return section(name,headers,rows);
    if(!options.chosen[name])return "";
    return section(name,[...headers,t("Source rows","原表行号")],
      rows.map((r,i)=>[...r,report[name][i].rows.join(", ")]));
  };
  const f=v=>v==null?t("No entry","无该项"):typeof v==="number"?format(v):label(v);
  const difference=changes.length?table([t("Week or key","周起始日或编号"),t("Measure","指标"),t("Before","原值"),t("After","新值")],
    changes.map(([kind,k,m,a,b])=>[k,options?label(kind)+" · "+label(m):label(m),f(a),f(b)])):"";
  const comparison=!difference?"":options?
    `<details class="opDelta"><summary>${t("See affected results","查看受影响的结果")} · ${changes.length}</summary>
      <p>${t("The rules changed. This does not indicate a change in business performance.","这里的差异由口径调整产生，不能据此判断经营表现发生变化。")}</p>${difference}</details>`:
    `<h3>${archived?t("Changes at publication","发布时相对当时口径的变化"):t("What changes","与当前口径的差异")}</h3>${difference}`;
  return `${comparison}
    ${report.missing.length?`<p role="alert">${t("Evidence needed","待补证据")} · ${esc(report.missing.map(label).join(" / "))}</p>`:""}
    <div class="labCards">${report.findings.map(r=>finding(r,format)).join("")}</div>
    ${report.state==="clear"?`<p>${t("No flags under these rules.","当前口径下无异常。")}</p>`:""}
    <p>${esc(report.total??report.findings.length)} ${t("flags · Showing up to three. Bestseller losses first, then amounts at risk. No fixed costs included.","项提示 · 最多显示三项，优先列出畅销品亏损，再按涉及金额排序。贡献额不含固定成本。")}</p>
    <p>${t("Weekly ranks. A refund-only week can be negative. A missed purchase cycle does not prove churn.","销量按周排名，仅有退款的周也可能为负。到期未复购不代表已经流失。")}</p>
    ${show("products",[t("Week of","周起始日"),t("Product","商品"),t("Units","销量"),options?.basis==="net"?t("Net sales","净销售额"):t("Sales","折后销售"),t("Refunds","退款"),t("Cost","变动成本"),label("contribution")],
      report.products.map(p=>[p.week,p.sku,p.qty,format(p.sales),format(p.refunds),format(p.cost),format(p.contribution)]))}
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

export function mountLab(box,request,available,getCurrent=()=>null){
  if(document.querySelector?.('meta[name="enterprise-demo"]')?.content!=="synthetic")return;
  const launcher=document.createElement("button");
  launcher.type="button";launcher.className="labLaunch";launcher.setAttribute("aria-haspopup","dialog");
  launcher.textContent=t("Business rules","经营诊断与口径");
  box.querySelector("#analysisModes").append(launcher);
  let modal,job,expiry,disposeFile;
  function close(){
    disposeFile?.();disposeFile=null;job?.abort();clearTimeout(expiry);modal?.remove();modal=null;
  }
  launcher.onclick=()=>{
    if(!available()||modal)return;
    const current=getCurrent();
    modal=document.createElement("dialog");modal.className="operatingLab";modal.setAttribute("aria-labelledby","labHeading");
    modal.innerHTML=`<header><div><small>${t("SYNTHETIC WORKSHOP","合成数据演练")} · AUD · UTC</small>
      <h2 id="labHeading">${t("Business rules","经营诊断与口径")}</h2></div>
      <button type="button" aria-label="${t("Close","关闭")}">×</button></header>
      <div class="labBody">
        <div class="opBar">
          <div class="opSwitch">
            <button type="button" class="opCurrent" ${current?"":"disabled"}>${t("Current file","当前文件")}</button>
            <button type="button" class="opSample">${t("Example rules","示例演练")}</button>
          </div>
          <a class="opTrial" href="/studio/operating-trial.xlsx" download>${t("Practice workbook · XLSX","下载演练工作簿 · XLSX")}</a>
        </div>
        ${current?"":`<p class="opHelp">${t("Upload a file in Free analysis to check your own sheets here. In the practice workbook, explore Pricing before refunds. For the weekly check, choose Daily and deduct its settled refunds once.","在自由分析上传工作簿后，可在这里核对当前文件。演练时，自由分析选 Pricing 核对退款前表现。周检选 Daily 和「未扣退款」，系统会扣除一次已结算退款。")}</p>`}
        <div role="status"></div><div class="labData"></div></div>`;
    const dialog=modal;
    document.body.append(dialog);dialog.showModal();
    dialog.onclose=()=>{if(dialog===modal)close();};
    dialog.querySelector("header button").onclick=()=>{close();launcher.focus();};
    const data=dialog.querySelector(".labData"),status=dialog.querySelector('[role="status"]');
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
          ${formHTML(rules)}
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
    const fileBtn=dialog.querySelector(".opCurrent"),exampleBtn=dialog.querySelector(".opSample");
    function switchMode(fileMode){
      job?.abort();clearTimeout(expiry);disposeFile?.();disposeFile=null;
      status.textContent="";data.inert=false;data.replaceChildren();
      fileBtn.setAttribute("aria-pressed",String(fileMode));
      exampleBtn.setAttribute("aria-pressed",String(!fileMode));
      dialog.querySelector("header small").textContent=fileMode?t("CURRENT WORKBOOK · LOCAL","当前工作簿 · 本机核对"):
        t("SYNTHETIC WORKSHOP · AUD · UTC","合成数据演练 · AUD · UTC");
      if(fileMode){
        disposeFile=mountFileCheck(data,current,request,(r,opts,changes)=>resultHTML(r,changes,false,opts),table,close);
      }else run();
    }
    fileBtn.onclick=()=>{if(current)switchMode(true);};
    exampleBtn.onclick=()=>switchMode(false);
    switchMode(!!current);
  };
  return close;
}
