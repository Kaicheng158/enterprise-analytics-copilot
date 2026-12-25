import {esc,t} from "./views.js";
import {glyph as g,folder} from "./orbit.js";

// A versioned workspace is authoritative. The old account-specific keys are
// read only for explicit migration or for the legacy, browser-only workspace.
const records=new WeakMap();
const stale=()=>Object.assign(Error("Project changed"),{status:409});
const clean=text=>typeof text==="string"?text.trim().replace(/\s+/gu," "):"";
const valid=text=>!!text&&Array.from(text).length<=120&&!/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(text);

async function preferenceKey(uid,id){
  try{
    if(!uid||!id)return null;
    const bytes=new TextEncoder().encode(JSON.stringify(["studio.projects",uid,id]));
    const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
    return "studio.project."+Array.from(hash,b=>b.toString(16).padStart(2,"0")).join("");
  }catch{return null;}
}

export function projectPreferences(uid,requireSync=false){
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
      const synced=typeof p.trashed==="boolean";
      if((requireSync||p.trashed!==undefined||p.project_version!==undefined)&&
         (!synced||!Number.isSafeInteger(p.project_version)||p.project_version<=0))throw Error("Invalid project version");
      const entry=synced?{...p}:{...p,name:alias||p.name};
      records.set(entry,{id,name:p.name,alias,hidden,synced,version:p.project_version,trashed:p.trashed,save(next){
        if(read()!==original)throw stale();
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
      const trashed=synced?p.trashed:hidden;
      (trashed?hiddenProjects:projects).push(entry);
    });
    return {projects,hiddenProjects};
  }};
}

async function changeAccountProject(record,action,name,send){
  const {id,version}=record;
  const payload={expected_version:version};
  if(action==="rename")payload.name=name;
  const result=await send("/product-api/v2/projects/"+encodeURIComponent(id)+"/"+action,payload);
  if(result?.project_id!==id||result.trashed!==(action==="trash")||
    result.name!==(action==="rename"?name:record.name)||
    !Number.isSafeInteger(result.project_version)||result.project_version<=version)throw stale();
  // Only discard a resolved local preference, never a concurrent edit in another tab.
  if(record.alias||record.hidden){
    try{record.save({alias:action==="rename"?"":record.alias,hidden:action==="rename"&&record.hidden});}
    catch{/* The account change is confirmed even if local preferences changed. */}
  }
  if(action==="trash")return t("Moved to Trash. Restore from All projects.","已移入回收站，可在「全部项目」中恢复。");
  if(action==="restore")return t("Project restored.","项目已恢复。");
  return t("Project renamed.","项目名称已更新。");
}

export function changePreference(entry,authorized,action,text,send){
  const record=records.get(entry);
  const fresh=authorized.find(p=>p.project_id===entry.project_id);
  if(!record||record.id!==entry.project_id||!fresh||fresh.name!==record.name||
    fresh.project_version!==record.version||fresh.trashed!==record.trashed||
    (record.synced?record.trashed:record.hidden)!==(action==="restore"))throw stale();
  let name=clean(text);
  if(action==="rename"){
    if(record.synced)name=clean(name.normalize("NFKC"));
    if(!valid(name))throw Error("Invalid name");
  }else if(!["trash","restore"].includes(action))throw Error("Unknown action");
  if(record.synced)return changeAccountProject(record,action,name,send);
  const alias=action==="rename"?(name===fresh.name?"":name):record.alias;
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
    ${projects.length?`<p>${records.get(projects[0])?.synced?
      t("Restore a project to reopen it on any device. Expired files and reports cannot be recovered.",
        "恢复后可在任意设备上重新打开项目。过期的文件和报告无法恢复。"):
      t("These projects are hidden in this browser. Restoring one returns it to your project list.",
        "这些项目仅在本浏览器中隐藏。恢复后可在项目列表中重新打开。")}</p>`:""}
    ${projects.map((p,i)=>`<div class="trashItem">
      ${folder(i%3)}<strong>${esc(p.name)}</strong>
      <button type="button" class="link" data-restore="${esc(p.project_id)}"
        aria-label="${esc(t("Restore ","恢复 ")+p.name)}">${g("history",16)}${t("Restore","恢复")}</button></div>`).join("")}
  </div>`;
}

function changeHint(editing,synced){
  if(synced)return editing?
    t("The new name will appear wherever you sign in.","登录此账号的所有设备都会显示新名称。"):
    t("This moves the project to Trash across your account. Restore it from All projects. Files and reports still expire on schedule.",
      "此项目将从所有设备同步移入回收站，可在「全部项目」中恢复。文件和报告仍按原期限过期。");
  return editing?t("Only this browser will show the new name. Other devices keep the original.",
    "新名称只保存在本浏览器中，其他设备仍显示原名。"):
    t("This hides the project in this browser. Files and reports stay on the server under the same retention rules. Restore it from All projects → Trash.",
      "此操作只在本浏览器中隐藏项目。文件和报告仍按原期限保留，可在「全部项目」的回收站中恢复项目。");
}

function changeError(element,error){
  const conflict=error?.status===409;
  element.hidden=false;
  element.textContent=conflict?t("This project changed elsewhere. Refresh to review the latest version.","项目已在其他地方更改，请刷新后查看最新版本。"):
    t("Couldn’t confirm the change. Check your projects before trying again.","未能确认修改，请先查看最新项目列表再重试。");
  element.insertAdjacentHTML("beforeend",`<button type="button" class="link" data-action="projects">${t("Refresh projects","刷新项目列表")}</button>`);
}

function projectDialog(host,trigger,entry,submit,review){
  const dialog=document.createElement("dialog");
  host.append(dialog);
  dialog.className="projectMenu";
  dialog.setAttribute("aria-label",trigger.getAttribute("aria-label")||entry.name);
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
      ${review&&editing?`<p>${t("Current name","当前名称")} · ${esc(entry.name)}</p>`:""}
      ${editing?`<label for="projectAlias">${record.synced?t("Project name","项目名称"):t("Project display name","项目显示名称")}</label>
        <input class="box" id="projectAlias" autocomplete="off" value="${esc(review?record.alias:entry.name)}" required>
        ${!record.synced&&record.alias?`<button type="button" class="link" id="resetProjectAlias">${t("Use original name","恢复原名")}</button>`:""}`:
        `<div class="row">${folder()}<strong>${esc(entry.name)}</strong></div>`}
      <p id="projectDialogHint">${changeHint(editing,record.synced)}</p>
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
        const name=clean(record.synced?field.value.normalize("NFKC"):field.value);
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
      if(save.disabled||!dialog.open||!dialog.isConnected)return;
      save.disabled=cancel.disabled=true;
      save.textContent=t("Saving…","正在保存…");
      const reset=dialog.querySelector("#resetProjectAlias");
      if(reset)reset.disabled=true;
      const name=field?.value;
      if(field)field.readOnly=true;
      try{
        await submit((authorized,send)=>dialog.open&&dialog.isConnected&&changePreference(entry,authorized,action,name,send));
      }catch(reason){
        if(!dialog.isConnected)return;
        changeError(error,reason);
        save.hidden=true;
        cancel.disabled=false;
        error.querySelector("button").focus();
      }
    };
  }
  items[0].onclick=()=>edit("rename");
  items[1].onclick=()=>edit("trash");
  dialog.showModal();
  if(review)return edit(review);
  draw();
  items[0].focus({preventScroll:true});
}

// An older browser can suggest its own name or Trash choice. Do not import it on
// sign-in, and never use an out-of-date preference to undo a restore elsewhere.
function reviewPreferences(host,entries,submit){
  const pending=entries.filter(entry=>{
    const record=records.get(entry);
    return record?.synced&&((record.alias&&record.alias!==entry.name)||record.hidden);
  });
  if(!pending.length)return;
  const panel=document.createElement("details");
  panel.className="projectReview";
  panel.innerHTML=`<summary>${t("Review earlier changes in this browser","查看此浏览器中的旧设置")}</summary>
    <p>${t("Your account settings are in use. Choose which earlier changes to apply across devices.",
      "当前显示账号中的项目。你可以选择将此浏览器中的旧设置同步到其他设备。")}</p>`;
  for(const entry of pending){
    const record=records.get(entry);
    const row=document.createElement("div");
    const alias=record.alias&&record.alias!==entry.name;
    row.innerHTML=`<strong>${esc(entry.name)}</strong>
      ${alias?`<span>${t("Previous name","旧名称")} · ${esc(record.alias)}</span>`:""}
      ${record.hidden?`<span>${t("Previously in Trash","曾移入回收站")}</span>`:""}
      <div class="row wrap">
        ${alias?`<button type="button" class="link" data-review="rename">${t("Review name","查看名称")}</button>`:""}
        ${record.hidden?`<button type="button" class="link" data-review="trash">${t("Move to trash","移入回收站")}</button>`:""}
        <button type="button" class="link" data-dismiss>${t("Forget old settings","清除此项目的旧设置")}</button>
      </div>`;
    for(const trigger of row.querySelectorAll("[data-review]")){
      trigger.onclick=()=>projectDialog(host,trigger,entry,submit,trigger.dataset.review);
    }
    row.querySelector("[data-dismiss]").onclick=()=>{
      try{
        if(!record.save({}))throw Error();
        row.remove();
        if(!panel.querySelector("[data-dismiss]"))panel.remove();
        (panel.isConnected?panel.querySelector("summary"):host.querySelector("#projectSearch")).focus();
      }catch{
        row.querySelector(".row").textContent=t("Couldn’t clear these settings. Reload to check.","未能清除旧设置，请刷新后查看。");
      }
    };
    panel.append(row);
  }
  host.querySelector("#projectActive").prepend(panel);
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
  reviewPreferences(host,visible,submit);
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
  const restores=binList.querySelectorAll("[data-restore]");
  restores.forEach(button=>{
    const entry=hidden.find(p=>p.project_id===button.dataset.restore);
    if(!entry)return;
    button.onclick=async()=>{
      for(const item of restores)item.disabled=true;
      try{
        await submit((authorized,send)=>button.isConnected&&changePreference(entry,authorized,"restore",undefined,send));
      }catch(reason){
        if(!button.isConnected)return;
        changeError(message,reason);
        if(trash)message.querySelector("button").focus();
      }finally{
        for(const item of restores)item.disabled=false;
      }
    };
  });
}
