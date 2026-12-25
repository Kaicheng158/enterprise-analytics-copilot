// Read the upload itself. Never reuse report rows or persist preview data.
import {t} from "./views.js";
import {glyph as g} from "./orbit.js";

export function columnName(index){
  let result="";
  for(let n=index+1;n>0;n=Math.floor((n-1)/26)){
    result=String.fromCharCode(65+(n-1)%26)+result;
  }
  return result;
}

const pageSize=50;
const count=n=>n.toLocaleString(document.documentElement.lang);

export function previewPath(id,{sheet,offset=0,column=0,limit=pageSize}){
  const params=new URLSearchParams({offset,column,limit});
  if(sheet!=null)params.set("sheet",sheet);
  return "/"+encodeURIComponent(id)+"/preview?"+params;
}

// Preserve all source rows, including blank lines, duplicates and potential headers.
// Use text nodes for all untrusted data, even when the value looks like markup.
export function sourceGrid(data,name){
  const table=document.createElement("table");
  table.setAttribute("aria-label",name);
  const head=table.createTHead().insertRow(),body=table.createTBody();
  const heading=(row,scope,text)=>{
    const th=document.createElement("th");
    th.scope=scope;th.textContent=text;row.append(th);
  };
  heading(head,"col","#");
  for(let c=0;c<data.rows[0].length;c++)heading(head,"col",columnName(data.column+c));
  const cached=new Set(data.formulas.map(pair=>pair.join(",")));
  for(const [i,values] of data.rows.entries()){
    const row=body.insertRow(),r=data.offset+i;
    heading(row,"row",String(r+1));
    for(const [j,value] of values.entries()){
      const cell=row.insertCell(),text=document.createElement("span");
      if(cached.has(r+","+(data.column+j))){
        const symbol=document.createElement("i");
        symbol.textContent="ƒx";
        symbol.title=value==null||value===""?t("No saved result","无已保存的结果"):t("Saved formula result","已保存的公式结果");
        cell.append(symbol);
      }
      text.textContent=value??"";
      if(/^-?\d+(\.\d+)?$/.test(value))cell.className="numeric";
      cell.append(text);
    }
  }
  return table;
}

export function openPreview({id,title,xlsx,request,valid,chosen}){
  const dialog=document.createElement("dialog");
  dialog.id="sourcePreview";
  dialog.setAttribute("aria-labelledby","previewTitle");
  const arrow=(id,icon,label)=>`<button type="button" class="border" id="${id}" aria-label="${label}" title="${label}">${g(icon,17)}</button>`;
  dialog.innerHTML=`<div class="previewHeader">
      <span class="previewIcon">${g("table",23)}</span>
      <div><h2 id="previewTitle">${t("Original data","原始数据")}</h2><small id="previewFile"></small></div>
      <button type="button" id="previewClose" autofocus aria-label="${t("Close preview","关闭预览")}">${g("close",19)}</button>
    </div>
    <div class="previewToolbar">
      <select id="previewSheet" aria-label="${t("Worksheet","工作表")}" hidden></select>
      <small id="previewSize"></small>
      <small>${t("Read only · Before cleaning","只读 · 清洗前")}</small>
    </div>
    <div id="previewGrid" role="region" aria-labelledby="previewTitle" tabindex="0"></div>
    <div class="previewFooter">
      <small id="previewNote"></small>
      <div id="previewRows" hidden>
        ${arrow("previewPrevious","left",t("Previous rows","上一页"))}
        <input id="previewJump" type="number" min="1" step="1" inputmode="numeric"
          aria-label="${t("Go to row","跳到指定行")}" title="${t("Enter a row number and press Enter","输入起始行号，按回车跳转")}">
        <span id="previewRange" role="status"></span>
        ${arrow("previewNext","right",t("Next rows","下一页"))}
      </div>
    </div>`;
  const find=key=>dialog.querySelector("#preview"+key);
  const grid=find("Grid"),select=find("Sheet");
  find("File").textContent=title;
  let serial=0;
  function close(){
    ++serial;
    dialog.onclose=null;
    if(dialog.open)dialog.close();
    grid.replaceChildren();select.replaceChildren();
    dialog.replaceChildren();dialog.remove();
    window.removeEventListener("pagehide",close);
  }
  dialog.onclose=close;
  dialog.oncancel=e=>{e.preventDefault();close();};
  find("Close").onclick=close;
  dialog.onclick=e=>{
    if(e.target!==dialog)return;
    const b=dialog.getBoundingClientRect();
    if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)close();
  };
  window.addEventListener("pagehide",close);
  select.onchange=()=>load({sheet:Number(select.value)});
  document.body.append(dialog);
  dialog.showModal();

  // Event handlers retain coordinates only. Drop the previous page before fetching.
  function pager({sheet,offset,total_rows,limit,rows}){
    const end=offset+rows.length;
    const bind=(key,disabled,next)=>{
      const button=find(key);
      button.disabled=disabled;
      button.onclick=()=>load({sheet,limit,offset:next});
    };
    bind("Previous",!offset,Math.max(0,offset-limit));
    bind("Next",end>=total_rows,end);
    find("Rows").hidden=total_rows<=limit;
    const jump=find("Jump");
    jump.value=offset+1;
    jump.max=total_rows;
    jump.onkeydown=e=>{
      if(e.key!=="Enter"||!jump.reportValidity()||!jump.value)return;
      const next=jump.valueAsNumber-1;
      if(next!==offset)load({sheet,offset:next,limit});
    };
    jump.onblur=()=>{jump.value=offset+1;};
    find("Range").textContent="– "+count(end)+" / "+count(total_rows);
  }
  function status(message){
    const line=document.createElement("p");
    line.role="status";
    line.textContent=message;
    grid.replaceChildren(line);
  }
  async function load(page){
    if(!valid()||!dialog.open)return close();
    const token=++serial;
    const focused=document.activeElement?.id;
    find("Size").textContent=find("Note").textContent="";
    find("Rows").hidden=true;
    select.disabled=true;
    status(t("Reading the original file…","正在读取原始文件…"));
    try{
      const data=await request(previewPath(id,page));
      if(token!==serial||!dialog.open)return;
      if(!valid()||!(data.until*1000>Date.now()))return close();
      const {sheet,sheets,total_rows:r,total_columns:c}=data;
      const selected=chosen??data.selected;
      select.replaceChildren(...sheets.map(s=>new Option(
        s.name+(selected.includes(s.index)?t(" · Selected"," · 已选"):""),s.index,false,s.index===sheet)));
      select.hidden=!xlsx;
      select.disabled=sheets.length===1;
      const name=sheets.find(s=>s.index===sheet).name;
      find("Size").textContent=t(`${count(r)} ${r===1?"row":"rows"} · ${count(c)} ${c===1?"column":"columns"}`,`${count(r)} 行 · ${count(c)} 列`);
      if(!r||!c)return status(t("This worksheet is empty.","此工作表为空。"));
      find("Note").textContent=xlsx?t("Excel dates may appear as numbers. ƒx shows saved results only.","Excel 日期可能显示为数字。ƒx 仅显示已保存的公式结果。"):
        t("All records are shown, including headers and empty lines.","记录包含表头和空行。");
      grid.replaceChildren(sourceGrid(data,name));
      grid.scrollTo(0,0);
      pager(data);
      if(focused?.startsWith("preview")&&document.activeElement===document.body){
        const control=dialog.querySelector("#"+focused);
        (control&&!control.disabled&&control.offsetWidth?control:grid).focus({preventScroll:true});
      }
    }catch(error){
      if(token!==serial||!dialog.open)return;
      if(!valid())return close();
      select.disabled=select.options.length<2;
      if(error.status===413&&error.code==="preview_size"&&page.limit!==1)return load({...page,limit:1});
      if([401,403,404].includes(error.status)){
        select.replaceChildren();select.hidden=true;
        return status(t("Access ended. Reopen the project to check this file.","无法再访问此文件，请重新打开项目查看。"));
      }
      if([413,422].includes(error.status))return status(t("This page could not be read. Try a smaller file.","无法读取此页，请尝试较小的文件。"));
      status(t("Preview is temporarily unavailable.","暂时无法预览。"));
      const retry=document.createElement("button");
      retry.type="button";retry.className="border";
      retry.textContent=t("Try again","重试");retry.onclick=()=>load(page);
      grid.append(retry);
    }
  }
  load({sheet:chosen?.[0]});
  return close;
}
