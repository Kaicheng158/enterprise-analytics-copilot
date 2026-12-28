// Read the upload itself. Never reuse report rows or persist preview data.
import {t} from "./views.js";
import {label,xlsxRows} from "./table-labels.js";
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

export function previewPath(id,{sheet,offset=0,column=0,limit=pageSize,cleaned=false}){
  const params=new URLSearchParams({offset,column,limit});
  if(sheet!=null)params.set("sheet",sheet);
  if(cleaned)params.set("view","cleaned");
  return "/"+encodeURIComponent(id)+"/preview?"+params;
}

// Exact attachment paths only. A sheet index always addresses the original
// workbook, even when the import contains a non-contiguous subset.
const mime={
  xlsx:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  csv:"text/csv",tsv:"text/tab-separated-values",json:"application/json",
  "csv.zip":"application/zip","tsv.zip":"application/zip"
};
export function cleanedExportType(path){
  if(typeof path!=="string")throw Error("Invalid export path");
  const match=/^\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\/cleaned\.(xlsx|json|csv|tsv|csv\.zip|tsv\.zip)(?:\?sheet=([0-9]|[1-5][0-9]|6[0-3]))?$/.exec(path);
  if(!match||(!match[2]&&["csv","tsv"].includes(match[1]))||
     (match[2]&&match[1].endsWith(".zip")))throw Error("Invalid export path");
  return mime[match[1]];
}

export function cleanedDownload(id,format,scope,sheet){
  if(!["sheet","all"].includes(scope)||!["xlsx","json","csv","tsv"].includes(format))
    throw Error("Invalid download");
  const single=scope==="sheet";
  if(single&&!Number.isInteger(sheet))throw Error("Invalid sheet");
  const extension=!single&&["csv","tsv"].includes(format)?format+".zip":format;
  const path="/"+encodeURIComponent(id)+"/cleaned."+extension+(single?"?sheet="+sheet:"");
  cleanedExportType(path);
  return {path,filename:"Studio-cleaned"+(single?"-sheet-"+(sheet+1):"")+"."+extension};
}

// One header is repeated per Excel output sheet. The row count is the
// authorized cleaned count, not an estimate from the visible preview.
export function exportHint(format,scope,sheets,rows){
  const type=format.toUpperCase();
  if(scope==="sheet"){
    if(type==="XLSX"&&rows>=xlsxRows){
      const parts=Math.ceil(rows/(xlsxRows-1));
      return t(`All rows in order across ${parts} sheets, each with a header.`,
        `按原顺序导出全部记录，分为 ${parts} 张工作表，每张均含表头。`);
    }
    return t("Includes every row on this sheet.","包含当前工作表的全部记录。");
  }
  return ["CSV","TSV"].includes(type)?
    t(`A ZIP with one ${type} per sheet.`,`每张表单独保存为 ${type}，打包为 ZIP。`):
    t(`All ${count(sheets)} sheets in a single file.`,`将 ${count(sheets)} 张表保存在同一个文件中。`);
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
  for(let c=0;c<data.rows[0].length;c++){
    const name=data.headers?.[c];
    heading(head,"col",name||columnName(data.column+c));
  }
  const cached=new Set(data.formulas.map(pair=>pair.join(",")));
  for(const [i,values] of data.rows.entries()){
    const row=body.insertRow(),r=data.offset+i;
    heading(row,"row",String(data.source_rows?.[i]??r+1));
    for(const [j,value] of values.entries()){
      const cell=row.insertCell(),text=document.createElement("span");
      if(cached.has(r+","+(data.column+j))){
        const symbol=document.createElement("i");
        symbol.textContent="ƒx";
        symbol.title=value==null||value===""?t("No saved result","无已保存的结果"):t("Saved formula result","已保存的公式结果");
        cell.append(symbol);
      }
      text.textContent=value??"";
      if(/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?$/.test(value))cell.className="numeric";
      cell.append(text);
    }
  }
  return table;
}

export function openPreview({id,title,xlsx,request,valid,chosen,ready=false,cleaned=false}){
  const dialog=document.createElement("dialog");
  dialog.id="sourcePreview";
  dialog.setAttribute("aria-labelledby","previewTitle");
  const arrow=(id,icon,label)=>`<button type="button" class="border" id="${id}" aria-label="${label}" title="${label}">${g(icon,17)}</button>`;
  dialog.innerHTML=`<div class="previewHeader">
      <span class="previewIcon">${g("table",23)}</span>
      <div><h2 id="previewTitle">${ready?t("Data preview","数据预览"):t("Original data","原始数据")}</h2><small id="previewFile"></small></div>
      <button type="button" id="previewClose" autofocus aria-label="${t("Close preview","关闭预览")}">${g("close",19)}</button>
    </div>
    <div class="previewToolbar">
      <div id="previewModes" role="group" aria-label="${t("Data version","数据版本")}" ${ready?"":"hidden"}>
        <button type="button" id="previewOriginal" aria-controls="previewGrid">${t("Original data","原始数据")}</button>
        <button type="button" id="previewCleaned" aria-controls="previewGrid">${t("Cleaned data","清洗后")}</button>
      </div>
      <select id="previewSheet" aria-label="${t("Worksheet","工作表")}" hidden></select>
      <small id="previewSize"></small>
      <small id="previewBefore">${t("Read only · Before cleaning","只读 · 清洗前")}</small>
      <div id="previewExports" hidden>
        <button type="button" class="primary" id="previewExport" aria-haspopup="dialog"
          aria-expanded="false" aria-controls="previewExportPanel">
          ${g("download",16)}${t("Export","导出")}${g("down",14)}
        </button>
        <dialog id="previewExportPanel" aria-labelledby="previewExportTitle">
          <h3 id="previewExportTitle">${t("Export cleaned data","导出清洗后数据")}</h3>
          <label for="previewFormat">${t("File format","文件格式")}
            <select id="previewFormat">
              <option value="xlsx">Excel (.xlsx)</option>
              <option value="csv">CSV (.csv)</option>
              <option value="tsv">TSV (.tsv)</option>
              <option value="json">JSON (.json)</option>
            </select>
          </label>
          <label for="previewScope">${t("Worksheets","导出范围")}
            <select id="previewScope">
              <option value="sheet">${t("Current sheet","当前工作表")}</option>
              <option value="all">${t("All imported sheets","全部已导入工作表")}</option>
            </select>
          </label>
          <small id="previewExportHint" aria-live="polite"></small>
          <div class="previewExportActions">
            <button type="button" id="previewExportCancel">${t("Cancel","取消")}</button>
            <button type="button" id="previewDownload" class="primary" aria-describedby="previewExportHint">
              ${g("download",15)}${t("Download","下载")}
            </button>
          </div>
        </dialog>
      </div>
    </div>
    <small id="previewStatus" role="status"></small>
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
  const original=find("Original"),after=find("Cleaned"),exports=find("Exports");
  const trigger=find("Export"),picker=find("ExportPanel"),notice=find("Status");
  const format=find("Format"),scope=find("Scope"),hint=find("ExportHint");
  let serial=0,currentSheet,currentRows,returnSheet,selected=[],exporting=false,scopeInitialized=false;
  function switchMode(next){
    if(!ready||next===cleaned||exporting)return;
    cleaned=next;
    // An unimported sheet has no cleaned view. Preserve it for the return trip.
    if(next)returnSheet=selected.includes(currentSheet)?undefined:currentSheet;
    const sheet=next?(returnSheet==null?currentSheet:selected[0]):returnSheet??currentSheet;
    select.replaceChildren();select.hidden=true;
    load({sheet});
  }
  original.onclick=()=>switchMode(false);
  after.onclick=()=>switchMode(true);
  function close(){
    ++serial;
    window.removeEventListener("resize",placePicker);
    picker.close();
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
  select.onchange=()=>{
    returnSheet=undefined;
    load({sheet:Number(select.value)});
  };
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
    jump.setAttribute("aria-label",cleaned?t("Go to cleaned record","跳到清洗后的第几条记录"):t("Go to row","跳到指定行"));
    jump.title=cleaned?t("Enter the cleaned record number and press Enter","输入清洗后的记录序号，按回车跳转"):t("Enter a row number and press Enter","输入起始行号，按回车跳转");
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
  function accessEnded(error){
    ++serial;
    select.replaceChildren();select.hidden=true;
    find("Modes").hidden=exports.hidden=find("Rows").hidden=true;
    notice.textContent=find("Note").textContent=find("Size").textContent="";
    status(error?.code==="changed"?label("changed"):t("Access ended. Reopen the project to check this file.","无法再访问此文件，请重新打开项目查看。"));
  }
  const denied=error=>[401,403,404].includes(error.status)||error.code==="changed";

  // A second dialog keeps Tab and Escape local to the picker. Position it in
  // the viewport so the preview never clips the menu on a short worksheet.
  function placePicker(){
    if(!picker.open)return;
    const bounds=trigger.getBoundingClientRect();
    const left=Math.min(innerWidth-picker.offsetWidth-10,bounds.right-picker.offsetWidth);
    const top=Math.min(innerHeight-picker.offsetHeight-10,bounds.bottom+7);
    picker.style.left=Math.max(10,left)+"px";
    picker.style.top=Math.max(10,top)+"px";
  }
  function updateHint(){
    hint.textContent=exportHint(format.value,scope.value,selected.length,currentRows);
    placePicker();
  }
  trigger.onclick=()=>{
    if(!valid())return close();
    if(!cleaned||exporting||picker.open)return;
    if(!scopeInitialized){
      scope.value=selected.length>1?"all":"sheet";
      scope.disabled=selected.length===1;
      scopeInitialized=true;
    }
    notice.textContent="";
    trigger.setAttribute("aria-expanded","true");
    picker.showModal();
    updateHint();
    format.focus({preventScroll:true});
    window.addEventListener("resize",placePicker);
  };
  format.onchange=scope.onchange=updateHint;
  find("ExportCancel").onclick=()=>picker.close();
  picker.onclose=()=>{
    if(picker.open)return;
    window.removeEventListener("resize",placePicker);
    trigger.setAttribute("aria-expanded","false");
  };
  picker.onclick=e=>{
    if(e.target!==picker)return;
    const b=picker.getBoundingClientRect();
    if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)picker.close();
  };
  find("Download").onclick=async()=>{
    if(!valid())return close();
    if(exporting||!cleaned||exports.hidden||!dialog.open||!picker.open)return;
    const token=serial;
    const {path,filename}=cleanedDownload(id,format.value,scope.value,currentSheet);
    picker.close();
    exporting=true;
    trigger.disabled=original.disabled=after.disabled=true;
    select.disabled=true;
    const pager=find("Rows");
    pager.inert=true;
    notice.textContent=t("Preparing the complete download…","正在生成完整文件…");
    try{
      const file=await request(path,{binary:true});
      if(token!==serial||!dialog.open)return;
      if(!valid())return close();
      const a=document.createElement("a");
      a.download=filename;
      a.href=URL.createObjectURL(file);
      try{a.click();}
      finally{setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
      notice.textContent=t("Download started. This copy stays on your device.","已开始下载。下载的文件将保留在本机。");
    }catch(error){
      if(token!==serial||!dialog.open)return;
      if(!valid())return close();
      if(denied(error))return accessEnded(error);
      notice.textContent=error.status===413?t("This export is too large. Try a different format.","导出文件过大，请尝试另一种格式。"):
        error.code==="preview_busy"?t("Another file is being read. Try again shortly.","正在读取其他文件，请稍后重试。"):
        t("Couldn’t export the data. Please try again.","暂时无法导出，请重试。");
    }finally{
      if(token===serial&&dialog.open){
        exporting=false;
        trigger.disabled=original.disabled=after.disabled=false;
        select.disabled=select.options.length<2;
        pager.inert=false;
        if(document.activeElement===document.body)trigger.focus({preventScroll:true});
      }
    }
  };

  async function load(page){
    if(!valid()||!dialog.open)return close();
    const token=++serial;
    const focused=document.activeElement?.id;
    find("Size").textContent=find("Note").textContent="";
    find("Rows").hidden=exports.hidden=true;
    find("Before").hidden=cleaned||ready;
    notice.textContent="";
    select.disabled=original.disabled=after.disabled=true;
    original.setAttribute("aria-pressed",String(!cleaned));
    after.setAttribute("aria-pressed",String(cleaned));
    status(cleaned?t("Reading cleaned data…","正在读取清洗后数据…"):t("Reading the original file…","正在读取原始文件…"));
    try{
      const data=await request(previewPath(id,{...page,cleaned}));
      if(token!==serial||!dialog.open)return;
      if(!valid()||!(data.until*1000>Date.now()))return close();
      const {sheet,sheets,total_rows:r,total_columns:c}=data;
      currentSheet=sheet;
      currentRows=r;
      selected=chosen??data.selected;
      if(cleaned&&(!selected.includes(sheet)||data.headers?.length!==c||data.source_rows?.length!==data.rows.length))
        return accessEnded();
      select.replaceChildren(...sheets.map(s=>new Option(
        s.name+(!cleaned&&selected.includes(s.index)?t(" · Selected"," · 已选"):""),s.index,false,s.index===sheet)));
      select.hidden=!xlsx;
      select.disabled=sheets.length===1;
      const name=sheets.find(s=>s.index===sheet).name;
      find("Size").textContent=t(`${count(r)} ${r===1?"row":"rows"} · ${count(c)} ${c===1?"column":"columns"}`,`${count(r)} 行 · ${count(c)} 列`);
      if(!r||!c)return status(t("This worksheet is empty.","此工作表为空。"));
      if(cleaned){
        exports.hidden=false;
        find("Note").textContent=t("Row numbers refer to the original file. The count excludes the header.","行号对应原表，记录数不含表头。");
      }else find("Note").textContent=xlsx?t("Excel dates may appear as numbers. ƒx shows saved results only.","Excel 日期可能显示为数字。ƒx 仅显示已保存的公式结果。"):
        t("All records are shown, including headers and empty lines.","记录包含表头和空行。");
      grid.replaceChildren(sourceGrid(data,name));
      grid.scrollTo(0,0);
      pager(data);
    }catch(error){
      if(token!==serial||!dialog.open)return;
      if(!valid())return close();
      select.disabled=select.options.length<2;
      if(error.status===413&&error.code==="preview_size"&&page.limit!==1)return load({...page,limit:1});
      if(denied(error))return accessEnded(error);
      if([413,422].includes(error.status))return status(t("This page could not be read. Try a smaller file.","无法读取此页，请尝试较小的文件。"));
      status(error.code==="preview_busy"?t("Another file is being read. Try again shortly.","正在读取其他文件，请稍后重试。"):
        t("Preview is temporarily unavailable.","暂时无法预览。"));
      const retry=document.createElement("button");
      retry.type="button";retry.className="border";
      retry.textContent=t("Try again","重试");retry.onclick=()=>load(page);
      grid.append(retry);
    }finally{
      if(token===serial&&dialog.open){
        original.disabled=after.disabled=false;
        if(focused?.startsWith("preview")&&document.activeElement===document.body){
          const control=dialog.querySelector("#"+focused);
          (control&&!control.disabled&&control.offsetWidth?control:grid).focus({preventScroll:true});
        }
      }
    }
  }
  load({sheet:chosen?.[0]});
  return close;
}
