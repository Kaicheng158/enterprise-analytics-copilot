// The server suggests source positions. A position can have only one business role.
// Keep the original File in this panel and bind every later read to these choices.
import {t,esc} from "./views.js";
import {glyph} from "./orbit.js";

const roles=()=>t(
  ["Record ID","Business date","Product","Units shipped","Sales amount","Settled refunds","Net variable cost","Currency","Restock deadline"],
  ["记录编号","经营日期","商品","发货件数","销售金额","已结算退款","净变动成本","币种","补货截止时间"]);
const defaults=()=>t(
  ["Generate from date and row","","","","","Unknown refunds","Unknown cost","Set one currency","No deadline"],
  ["按日期和原行生成","","","","","退款未知","成本未知","指定统一币种","无截止时间"]);
export const letter=n=>n==null?null:(n>=26?String.fromCharCode(64+Math.floor(n/26)):"")+String.fromCharCode(65+n%26);
export function choiceOf(source){
  const {sheet,header,cols,currency,costMode}=source;
  return {sheet,header,cols,currency,costMode};
}
export function sameChoice(a,b){
  return !a&&!b||!!a&&!!b&&JSON.stringify(choiceOf(a))===JSON.stringify(choiceOf(b));
}
const manual=(s,i)=>s.ambiguous.includes(i)||s.suggested[i]==null&&[1,2,3,4,7].includes(i);
export function automatic(discovery){
  const s=discovery.sheets.find(x=>x.index===discovery.selected);
  if(!s||s.suggested.some((_,i)=>manual(s,i)))return null;
  return {sheet:s.index,header:s.header,cols:s.suggested,currency:null,costMode:"line"};
}

export function provenance(source){
  if(!source)return "";
  return `<details class="wkProvenance"><summary>${t("Field matches","字段匹配")} · ${t("Header row ","表头行 ")}${esc(source.header)}</summary>
    <dl>${source.fields.map(({column,title},i)=>`<div><dt>${roles()[i]}</dt><dd>${esc(column?column+" · "+title:
      i===7?source.currency:defaults()[i])}${i===6&&column?(source.costMode==="unit"?t(" · per unit"," · 按件"):t(" · line total"," · 整行合计")):""}</dd></div>`).join("")}</dl></details>`;
}

// Render only unresolved choices first. All automatic matches remain editable.
export function mapEditor(host,discovery,apply,previous=null,prefix="weeklyMap"){
  const sheets=discovery.sheets;
  const initial=previous?.sheet??discovery.selected;
  const names=roles(),blank=defaults();
  const get=k=>host.querySelector("#"+prefix+k);
  host.innerHTML=`<section class="wkMap" id="${prefix}">
    <div class="between wrap"><h2>${t("Match your data","核对字段匹配")}</h2>
      <label>${t("Sheet","工作表")} <select id="${prefix}Sheet" required>
        <option value="">${t("Choose a sheet","选择明细表")}</option>
        ${sheets.map(s=>`<option value="${s.index}" ${s.index===initial?"selected":""}>${esc(s.name)} · ${t("Row ","第 ")}${s.header}${t(""," 行")}</option>`).join("")}
      </select></label></div>
    <div id="${prefix}Form"></div></section>`;
  const sheet=get("Sheet"),body=get("Form");
  function draw(){
    const s=sheets.find(x=>String(x.index)===sheet.value);
    if(!s){
      body.innerHTML=`<p>${t("Several sheets could match. Choose the product detail sheet to check.","发现多张可能的明细表，请选择本次要检查的工作表。")}</p>`;
      return;
    }
    const old=s.index===previous?.sheet?previous:null;
    const pending=[],matched=[];
    names.forEach((role,i)=>{
      const needs=manual(s,i),value=(old||{}).cols?.[i]??(old?null:s.suggested[i]);
      const placeholder=needs&&!old;
      const options=s.columns.map((name,n)=>({name,n,likely:s.candidates[i].includes(n)}))
        .filter(c=>c.name.trim()).sort((a,b)=>Number(b.likely)-Number(a.likely));
      const clues=s.candidates[i].slice(0,3).map(n=>letter(n)+" · "+s.columns[n]);
      const hint=needs&&clues.length?'<small>'+esc(t("Candidates · ","可能对应 ")+clues.join(" / "))+'</small>':"";
      const element=`<label>${role}${hint}<select id="${prefix}${i}" required>
        <option value="" disabled ${placeholder?"selected":""}>${t("Choose a column","选择对应列")}</option>
        ${options.map(({name,n,likely})=>`<option value="${n}" ${n===value&&!placeholder?"selected":""}>${letter(n)} · ${esc(name)}${likely&&needs?t(" (candidate)","（候选）"):""}</option>`).join("")}
        ${blank[i]?`<option value="none" ${value==null&&(!placeholder||i===7&&s.ambiguous.indexOf(7)<0)?"selected":""}>${blank[i]}</option>`:""}
      </select></label>`;
      (needs?pending:matched).push(element);
    });
    body.innerHTML=`<p>${pending.length?t("Check the highlighted fields. The remaining matches are below.","只需确认下方待核项。其余字段已匹配，可展开修改。"):t("Review the matches before continuing.","请核对下方字段。")}</p>
      ${pending.length?`<div class="wkFields wkResolve">${pending.join("")}</div>`:""}
      ${matched.length?`<details ${old||!pending.length?"open":""}><summary>${t("Other fields","其余字段")} · ${matched.length}</summary>
        <div class="wkFields">${matched.join("")}</div></details>`:""}
      <div class="wkFields wkOverrides">
        <label id="${prefix}Money">${t("Currency for all rows","全表币种")}
          <input id="${prefix}Currency" autocomplete="off" maxlength="3" placeholder="AUD / CNY / USD" value="${esc(old?.currency||"")}"></label>
        <label id="${prefix}Costs">${t("Cost basis","成本口径")}
          <select id="${prefix}Unit"><option value="">${t("Verify the unit","确认计价单位")}</option>
            <option value="line">${t("Line total","整行成本合计")}</option><option value="unit">${t("Cost per unit × quantity","单件净变动成本 × 数量")}</option></select></label>
      </div>
      <p class="wkMapNote" id="${prefix}Note" role="alert"></p>
      <button id="${prefix}Apply" class="primary" type="button">${t("Use these matches","按此匹配继续")}${glyph("right",15)}</button>`;
    const column=i=>get(i).value==="none"?null:Number(get(i).value);
    const unit=get("Unit"),cost=get(6),currency=get("Currency"),note=get("Note");
    function units(){
      get("Costs").hidden=!cost.value||column(6)===null||column(6)===s.suggested[6];
      unit.value=get("Costs").hidden?"line":"";
    }
    function refresh(){
      get("Money").hidden=get(7).value!=="none";
      note.textContent="";
    }
    units();
    if(old)unit.value=old.costMode;
    cost.onchange=units;body.oninput=refresh;refresh();
    get("Apply").onclick=()=>{
      const stop=(el,message)=>{
        note.textContent=message;
        const detail=el.closest(".wkMap details");
        if(detail)detail.open=true;
        el.focus();
      };
      const cols=names.map((_,i)=>column(i));
      for(const [i,c] of cols.entries()){
        if(get(i).value==="")return stop(get(i),t("Choose a match for ","请确认字段 · ")+names[i]);
        if(c!=null&&cols.indexOf(c)!==i)return stop(get(i),t("Use a different column for each field.","同一列不能重复用于两个字段。"));
      }
      const code=cols[7]==null?currency.value.trim().toUpperCase():null;
      if(code!==null&&!/^[A-Z]{3}$/.test(code))return stop(currency,t("Enter a three-letter currency code.","请填写三位字母币种代码。"));
      if(!unit.value)return stop(unit,t("Verify whether the cost is per unit or for the full row.","请先确认是单件成本还是整行成本。"));
      apply({sheet:s.index,header:s.header,cols,currency:code,costMode:unit.value});
    };
  }
  sheet.onchange=draw;draw();
}

// A replacement or a new week can have a different layout from the baseline.
// File identity keeps the choices private to that exact selection.
const resolved=new WeakMap();
export const mappingFor=file=>resolved.get(file);
export function watchNext(area,inspect,explain,offerProject){
  const requests=new Map();
  function cancel(input){
    requests.get(input)?.abort();
    requests.delete(input);
  }
  area.onchange=async e=>{
    const input=e.target;
    if(input.type!=="file"||!["nextForm","wkCorrection","wjNext"].includes(input.form?.id))return;
    cancel(input);
    const file=input.files[0],form=input.form;
    form.querySelector(".wkNextMatch")?.remove();
    const confirm=form.querySelector('input[type="checkbox"]');
    const lock=message=>{input.setCustomValidity(message);confirm.checked=false;};
    lock("");
    if(!file)return;
    resolved.delete(file);
    const host=document.createElement("div");
    host.className="wkNextMatch";host.setAttribute("aria-live","polite");
    input.closest(".wkFields").after(host);
    lock(t("Checking fields…","正在匹配字段…"));
    host.textContent=input.validationMessage;
    const controller=new AbortController();
    requests.set(input,controller);
    const current=()=>host.isConnected&&input.files[0]===file&&!controller.signal.aborted;
    try{
      const {mapping}=await inspect(file,controller.signal);
      if(!current())return;
      if(!mapping){lock("");host.remove();return;}
      const edit=previous=>{
        resolved.delete(file);
        lock(t("Confirm the field matches first.","请先确认字段匹配。"));
        mapEditor(host,mapping,accept,previous,"wkFields"+form.id);
      };
      function accept(choice){
        if(!current())return;
        const sheet=mapping.sheets.find(s=>s.index===choice.sheet);
        resolved.set(file,choice);
        lock("");
        host.innerHTML='<div class="wkMapped">'+provenance({...choice,
          fields:choice.cols.map(c=>({column:letter(c),title:sheet.columns[c]}))})+
          '<button class="link" type="button">'+t("Edit matches","调整匹配")+'</button></div>';
        host.querySelector("button").onclick=()=>edit(choice);
      }
      const choice=automatic(mapping);
      if(choice)accept(choice);else edit(null);
    }catch(error){
      if(current()){
        const message=explain(error,"followup");
        lock(message);host.textContent=message;
        if(error.code==="weekly_limit")offerProject?.(host,file,true);
      }
    }finally{
      if(requests.get(input)===controller)requests.delete(input);
    }
  };
  return ()=>{for(const input of requests.keys())cancel(input);};
}
