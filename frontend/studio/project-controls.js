import {esc,t} from "./views.js";
import {glyph as g,folder} from "./orbit.js";

// Only a user-chosen alias and a local visibility flag may be saved. Never
// reconstruct projects from browser storage or use it to authorize access.
const records=new WeakMap();
const clean=text=>typeof text==="string"?text.trim().replace(/\s+/gu," "):"";
const valid=text=>!!text&&Array.from(text).length<=120&&!/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u.test(text);

async function preferenceKey(uid,id){
  try{
    if(!uid||!id)return null;
    const bytes=new TextEncoder().encode(JSON.stringify(["studio.projects",uid,id]));
    const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
    return "studio.project."+Array.from(hash,b=>b.toString(16).padStart(2,"0")).join("");
  }catch{return null;}
}

export function projectPreferences(uid){
  const temporary=new Map();
  return {async split(authorized){
    const projects=[],hiddenProjects=[];
    const keys=await Promise.all(authorized.map(p=>preferenceKey(uid,p.project_id)));
    authorized.forEach((p,i)=>{
      const id=p.project_id,key=keys[i];
      const read=()=>{
        if(temporary.has(id))return temporary.get(id);
        try{return key&&localStorage.getItem(key);}catch{return null;}
      };
      const original=read();
      let alias="",hidden=false;
      try{
        const prefs=JSON.parse(original);
        alias=clean(prefs?.alias);
        if(!valid(alias))alias="";
        hidden=prefs?.hidden===true;
      }catch{/* Invalid local preferences cannot replace server data. */}
      const entry={...p,name:alias||p.name};
      records.set(entry,{id,name:p.name,alias,hidden,save(next){
        if(read()!==original)throw Error("Stale view");
        const value=next.hidden||next.alias?JSON.stringify(next):null;
        try{
          if(!key)throw Error();
          if(value===null)localStorage.removeItem(key);
          else localStorage.setItem(key,value);
          temporary.delete(id);
          return true;
        }catch{
          temporary.set(id,value);
          return false;
        }
      }});
      (hidden?hiddenProjects:projects).push(entry);
    });
    return {projects,hiddenProjects};
  }};
}

export function changePreference(entry,authorized,action,text){
  const record=records.get(entry);
  const fresh=authorized.find(p=>p.project_id===entry.project_id);
  if(!record||record.id!==entry.project_id||!fresh||fresh.name!==record.name||record.hidden!==(action==="restore"))throw Error("Unavailable");
  let alias=record.alias;
  if(action==="rename"){
    const name=clean(text);
    if(!valid(name))throw Error("Invalid name");
    alias=name===fresh.name?"":name;
  }else if(!["trash","restore"].includes(action))throw Error("Unknown action");
  const stored=record.save({alias,hidden:action==="trash"});
  if(!stored)return t("Browser storage unavailable. Changes last until you reload.","浏览器存储不可用，更改仅保留到刷新前。");
  if(action==="trash")return t("Moved to Trash in this browser. Restore from All projects.","已移入本浏览器的回收站，可在「全部项目」中恢复。");
  if(action==="restore")return t("Project restored in this browser.","项目已在本浏览器中恢复。");
  return t("Project name updated in this browser.","项目显示名称已在本浏览器中更新。");
}

const icon=body=>`<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none"
  stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">${body}</svg>`;
const dots=icon('<path d="M12 4v.1m0 7.9v.1m0 7.9v.1" stroke-width="4"/>');
const pencil=icon('<path d="m4 16-1 5 5-1L21 7l-4-4ZM14 6l4 4"/>');
const bin=icon('<path d="M3 6h18M9 6V3h6v3M5 6l1 14q0 1 2 1h8q2 0 2-1l1-14M10 10v7m4-7v7"/>');
const search=icon('<circle cx="10.5" cy="10.5" r="6.8"/><path d="m16 16 5 5"/>');
const trashLabel=()=>t("Trash","回收站");

export function projectTools(count){
  const hint=t("Search projects","搜索项目");
  return `<div class="projectTools between wrap">
    <label>${search}<input type="search" id="projectSearch" aria-label="${hint}" placeholder="${hint}"></label>
    <button type="button" class="link" id="projectBin" aria-pressed="false">
      ${bin}${trashLabel()}${count?" · "+count:""}</button></div>`;
}
export function moreProject(p){
  return `<button type="button" class="projectMore" data-project-menu="${esc(p.project_id)}" aria-haspopup="menu"
    aria-label="${esc(t("Project actions for ","项目操作 · ")+p.name)}" aria-expanded="false">${dots}</button>`;
}

function trashRows(projects){
  return `<div id="projectTrash" hidden>
    <p>${t("These projects are hidden in this browser. Restoring one returns it to your project list.",
      "这些项目仅在本浏览器中隐藏。恢复后可在项目列表中重新打开。")}</p>
    ${projects.map((p,i)=>`<div class="trashItem">
      ${folder(i%3)}<strong>${esc(p.name)}</strong>
      <button type="button" class="link" data-restore="${esc(p.project_id)}"
        aria-label="${esc(t("Restore ","恢复 ")+p.name)}">${g("history",16)}${t("Restore","恢复")}</button></div>`).join("")}
  </div>`;
}

function projectDialog(host,trigger,entry,submit){
  const dialog=document.createElement("dialog");
  host.append(dialog);
  dialog.className="projectMenu";
  dialog.setAttribute("aria-label",trigger.getAttribute("aria-label"));
  const rename=t("Rename project","重命名项目"),trash=t("Move to trash","移入回收站");
  dialog.innerHTML=`<div role="menu" aria-label="${esc(entry.name)}">
    <button type="button" role="menuitem">${pencil}${rename}</button>
    <button type="button" role="menuitem" class="trashAction">${bin}${trash}</button></div>`;
  const items=dialog.querySelectorAll("button");
  const draw=()=>{
    const r=trigger.getBoundingClientRect(),w=dialog.offsetWidth,h=dialog.offsetHeight;
    dialog.style.left=Math.max(6,Math.min(innerWidth-w-6,r.right-w))+"px";
    dialog.style.top=Math.max(6,Math.min(innerHeight-h-6,r.bottom+h+6<innerHeight?r.bottom+4:r.top-h-4))+"px";
  };
  trigger.setAttribute("aria-expanded","true");
  dialog.onclose=()=>{
    trigger.setAttribute("aria-expanded","false");
    dialog.remove();
    if(trigger.isConnected)trigger.focus({preventScroll:true});
  };
  dialog.onclick=e=>{
    if(e.target!==dialog)return;
    const r=dialog.getBoundingClientRect();
    if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();
  };
  dialog.onkeydown=e=>{
    if(e.key==="Tab"){e.preventDefault();dialog.close();return;}
    if(["ArrowDown","ArrowUp","End","Home"].includes(e.key)){
      e.preventDefault();
      const index=e.key==="Home"?0:e.key==="End"?1:Number(e.target===items[0]);
      items[index].focus();
    }
  };
  function edit(action){
    const editing=action==="rename",record=records.get(entry);
    dialog.onkeydown=null;
    dialog.className="projectDialog";
    dialog.style.removeProperty("left");
    dialog.style.removeProperty("top");
    dialog.removeAttribute("aria-label");
    dialog.setAttribute("aria-labelledby","projectDialogTitle");
    dialog.setAttribute("aria-describedby","projectDialogHint");
    dialog.innerHTML=`<form>
      <div class="between"><h2 id="projectDialogTitle">${editing?rename:t("Move project to trash?","移入回收站？")}</h2>
        <button type="button" aria-label="${t("Close","关闭")}">${g("close")}</button></div>
      ${editing?`<label for="projectAlias">${t("Project display name","项目显示名称")}</label>
        <input class="box" id="projectAlias" autocomplete="off" value="${esc(entry.name)}" required>
        ${record?.alias?`<button type="button" class="link" id="resetProjectAlias">${t("Use original name","恢复原名")}</button>`:""}`:
        `<div class="row">${folder()}<strong>${esc(entry.name)}</strong></div>`}
      <p id="projectDialogHint">${editing?t("Only this browser will show the new name. Other devices keep the original.",
        "新名称只保存在本浏览器中，其他设备仍显示原名。"):
        t("This hides the project in this browser. Files and reports stay on the server under the same retention rules. Restore it from All projects → Trash.",
          "此操作只在本浏览器中隐藏项目。文件和报告仍按原期限保留，可在「全部项目」的回收站中恢复项目。")}</p>
      <div role="alert"></div>
      <div class="row"><button type="button">${t("Cancel","取消")}</button>
        <button type="submit" class="primary ${editing?"":"trashAction"}">${editing?t("Save changes","保存修改"):trash}</button></div>
    </form>`;
    const field=dialog.querySelector("input"),error=dialog.querySelector('[role="alert"]');
    const [close,cancel]=dialog.querySelectorAll('button[type="button"]:not(#resetProjectAlias)');
    const save=dialog.querySelector('[type="submit"]');
    close.onclick=cancel.onclick=()=>dialog.close();
    if(editing){
      field.oninput=()=>{
        const name=clean(field.value);
        error.textContent=valid(name)?"":t("Enter a name with 1 to 120 characters.","请输入 1 至 120 个字符的名称。");
        save.disabled=!valid(name)||name===entry.name;
      };
      const reset=dialog.querySelector("#resetProjectAlias");
      if(reset)reset.onclick=()=>{field.value=record.name;field.oninput();field.focus();};
      field.oninput();
      field.focus();field.select();
    }else cancel.focus();
    dialog.querySelector("form").onsubmit=async e=>{
      e.preventDefault();
      if(save.disabled)return;
      save.disabled=true;
      const name=field?.value;
      if(field)field.readOnly=true;
      try{
        await submit(authorized=>dialog.open&&dialog.isConnected&&changePreference(entry,authorized,action,name));
      }catch{
        if(!dialog.isConnected)return;
        error.textContent=t("Couldn’t confirm this change. Reload and try again.","未能确认修改，请刷新后重试。");
        if(field)field.readOnly=false;
        save.disabled=false;
      }
    };
  }
  items[0].onclick=()=>edit("rename");
  items[1].onclick=()=>edit("trash");
  dialog.showModal();draw();
  items[0].focus({preventScroll:true});
}

export function bindProjectControls(app,state,submit){
  const host=app.querySelector("main");
  const visible=state.projects,hidden=state.hiddenProjects||[];
  host.querySelectorAll("[data-project-menu]").forEach(trigger=>{
    const entry=visible.find(p=>p.project_id===trigger.dataset.projectMenu);
    if(entry)trigger.onclick=()=>projectDialog(host,trigger,entry,submit);
  });
  const binButton=host.querySelector("#projectBin");
  if(!binButton)return;
  host.insertAdjacentHTML("beforeend",trashRows(hidden)+'<p id="projectMessage" role="status" hidden></p>');
  const binList=host.querySelector("#projectTrash"),message=host.querySelector("#projectMessage");
  const main=host.querySelector("#projectActive"),field=host.querySelector("#projectSearch");
  let trash=false;
  const filter=()=>{
    const query=field.value.trim().toLowerCase();
    const list=trash?binList:main;
    const rows=list.querySelectorAll(".projectLine,.trashItem");
    let count=0;
    for(const row of rows){
      row.hidden=!row.querySelector("strong").textContent.toLowerCase().includes(query);
      if(!row.hidden)count++;
    }
    main.hidden=trash||!count&&!!rows.length;
    binList.hidden=!trash;
    message.hidden=!!count||!rows.length&&!trash;
    message.textContent=rows.length?t("No matching projects","未找到匹配的项目"):t("Trash is empty","回收站为空");
  };
  field.oninput=filter;
  binButton.onclick=()=>{
    trash=!trash;
    binButton.setAttribute("aria-pressed",String(trash));
    binButton.innerHTML=trash?g("back",16)+t("All projects","全部项目"):bin+trashLabel()+(hidden.length?" · "+hidden.length:"");
    host.querySelector("h1").textContent=trash?trashLabel():t("All projects","全部项目");
    field.value="";filter();
  };
  binList.querySelectorAll("[data-restore]").forEach(button=>{
    const entry=hidden.find(p=>p.project_id===button.dataset.restore);
    if(!entry)return;
    button.onclick=async()=>{
      button.disabled=true;
      try{
        await submit(authorized=>button.isConnected&&changePreference(entry,authorized,"restore"));
      }catch{
        message.hidden=false;
        message.textContent=t("Couldn’t restore this project. Reload and try again.","未能恢复项目，请刷新后重试。");
      }finally{button.disabled=false;}
    };
  });
}
