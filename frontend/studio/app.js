import {recoveryDialog} from "/recovery.js";
import {watchAccess} from "/access-watch.js";
import {uploadFailure} from "/upload-failure.js";
import {pairTitle,pairDialog,pairReport,pairError,heading as sessionHeading} from "./reconciliation.js";
import {sampleCSV} from "./samples.js";
import {saveLocale} from "/i18n.js";
import {sessionLock,sessionWrite} from "/session-write.js";
import * as ui from "./shell.js";
import {avatarPreference,bindProfile,initial,profileForm} from "./profile-editor.js";
import {bindMailNotifications} from "./weekly-mail.js";
import {bindModelAccess} from "./model-access.js";
import {monthly,goals,lab,previewTable} from "./panels.js";
import {icon} from "./art.js";
import {$,t,esc,button as btn,file,describe,board,conversation,report,evidence,norm,money,errorText} from "./views.js";

import {projectPreferences,bindProjectControls} from "./project-controls.js";
import {cleanedExportType} from "./source-preview.js";
import {projectMemory,workbench} from "./workbench.js";

let auth, sessions, studioUser, avatar, projectPrefs, desk;
const workspaces=new Map();
const profileEditable=!!document.querySelector('meta[name="studio-profile-edit"]');
const durableTables=document.querySelector('meta[name="local-tables"]')?.content==="persistent";
const localTables=!!document.querySelector('meta[name="local-tables"]');
const hybrid=localTables&&!!document.querySelector('meta[name="studio-hybrid"]');
const weeklyMail=localTables&&document.querySelector('meta[name="weekly-mail"]')?.content==="preview";
const syncedProjects=localTables&&!!document.querySelector('meta[name="studio-projects"]');
const catalogPath=syncedProjects?"/product-api/v2/studio/projects":"/product-api/v2/workspace";
const foundation=!!document.querySelector('meta[name="studio-foundation"]');
const projects="/product-api/v2/projects";
const modal=$("modal"), app=$("app");
const root=()=>projects+"/"+state.pid;
const base=()=>root()+"/studio";
const prefs=ui.preferences();
const empty=()=>({projects:[],pid:"",revisions:[],history:[],raw:localTables,page:prefs.start,tab:"insights",
  full:false,fold:false,goal:"",draft:"",query:"",filter:"",section:0});
let state=empty(), generation=0, pending=false, choice=null, toast;
const language=()=>document.documentElement.lang;
const fresh=g=>{if(g!==generation) throw new DOMException("Changed","AbortError");};
function clear(keepLink=false) {
  generation++;
  desk?.dispose();desk=null;
  workspaces.clear();
  document.body.classList.remove("menuOpen");
  state=empty();
  pending=false;
  choice=null;
  modal.close();
  modal.replaceChildren();
  app.replaceChildren();
  $("toast").textContent="";
  if(!keepLink) history.replaceState(null,"",location.pathname);
}
function changed(keepLink=false){
  clear(keepLink);
  location.reload();
}
function notify(message){
  const el=$("toast");
  el.textContent=message;
  el.className="show";
  clearTimeout(toast);
  toast=setTimeout(()=>{el.className="";el.textContent="";},5500);
}
function dialog(name,body) {
  modal.className="";
  modal.innerHTML=`<div class="between"><h2>${esc(name)}</h2>${btn("close",icon("close"),"","",t("Close","关闭"))}</div>${body}`;
  if(!modal.open) modal.showModal();
}
const post=body=>({method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":crypto.randomUUID()},body:JSON.stringify(body)});
async function api(g,path,init,skipDenied=false,media=null) {
  fresh(g);
  const res=init?await sessionWrite(auth.session,path,init,()=>g===generation,changed):
    await fetch(path,{cache:"no-store",credentials:"same-origin",redirect:media?"error":"follow"});
  if(media&&res.ok){
    fresh(g);
    if(res.status!==200||res.redirected||!/^attachment(?:;|$)/i.test(res.headers.get("Content-Disposition")||"")||
       res.headers.get("Content-Type")?.split(";")[0]!==media)
      throw Error("Unexpected export type");
    const file=await res.blob();
    fresh(g);
    if(!file.size)throw Error("Empty export");
    return file;
  }
  const body=await res.json().catch(()=>null);
  fresh(g);
  if(res.status===401) {changed(true);fresh(g);}
  if(skipDenied && [404,409].includes(res.status)) return null;
  if(!res.ok || !body){
    const code=typeof body?.detail==="string"?body.detail:body?.detail?.code;
    const issue=code==="operating_issue"?{cell:body.detail.cell,reason:body.detail.reason}:{};
    throw Object.assign(new Error("Unavailable"),{code,status:res.status},issue);
  }
  return body;
}
async function sameUser(g) {
  const s=await sessionLock(()=>api(g,"/auth-api/session"));
  if(s.session_id!==auth.session?.session_id || s.user?.user_id!==auth.session?.user.user_id) changed();
  fresh(g);
  studioUser=s.user;
}
async function run(action,interrupt=false) {
  if(pending&&!interrupt) return;
  const g=++generation;
  if(localTables){
    desk?.dispose();desk=null;
    $("localTables")?.remove();
  }
  pending=true;
  app.setAttribute("aria-busy","true");
  document.body.classList.add("loading");
  try {
    const afterRender=await action(g);
    fresh(g);
    if(auth.session) await sameUser(g);
    fresh(g);
    render();
    // Keep interactive forms off screen until the last session check has succeeded.
    if(typeof afterRender==="function")afterRender();
  } catch(e) {
    if(g!==generation) return;
    if(e.code==="peer"){
      await choosePeer(g);
      return;
    }
    if(!["scope","time","region","limit","capacity","alignment","coverage","schema","upload"].includes(e.code)){
      clear();
      if(auth.session) app.innerHTML=`<main class="card">${errorText()} ${btn("reload",t("Reload","重新载入"),"primary")}</main>`;
    }
    notify(e.uploadMessage || errorText(e.code));
  } finally {
    if(generation===g||!pending){
      pending=false;
      app.removeAttribute("aria-busy");
      document.body.classList.remove("loading");
    }
  }
}
function replace(data,tab="work"){
  state.active=data;
  state.tab=tab;
  state.page="lab";
  state.history=[];
  state.preview=null;
  state.revision=null;
  state.draft="";
  history.replaceState(null,"",`#${state.pid}/${data.doc.id}/${tab}`);
}
async function revisions(g){
  const result=await api(g,root()+"/datasets");
  if(result.project_id!==state.pid) throw Error();
  state.revisions=result.revisions.filter(r=>r.state==="ready"&&r.project_id===state.pid);
}
async function list(g,limit=Infinity){
  state.history=[];
  const {ids}=await api(g,base());
  for(const id of ids){
    const data=await api(g,base()+"/"+id,null,true);
    fresh(g);
    if(data) state.history.push(data);
    if(state.history.length>=limit) break;
  }
}
function catalog(body){
  if(syncedProjects&&body.user_id!==auth.session?.user.user_id)throw Error("Changed account");
  return body.projects;
}
async function workspace(g,pid,id,tab) {
  const all=catalog(await api(g,catalogPath));
  const {projects:available,hiddenProjects}=await projectPrefs.split(all);
  fresh(g);
  for(const key of workspaces.keys())if(!available.some(p=>p.project_id===key))workspaces.delete(key);
  const hidden=hiddenProjects.some(p=>p.project_id===pid);
  state={...empty(),hiddenProjects,projects:available,pid:available.find(p=>p.project_id===pid)?.project_id||available[0]?.project_id||""};
  if(localTables&&state.page==="home")state.page="studio";
  if(hidden||!state.pid){
    state.page=hidden?"projects":"landing";
    history.replaceState(null,"",location.pathname);
    return;
  }
  await revisions(g);
  if(id && pid===state.pid && /^[a-f0-9-]{36}$/.test(id)){
    const data=await api(g,base()+"/"+id,null,true);
    if(data) return replace(data,["report","work"].includes(tab)?tab:"insights");
    notify(errorText());
  }
  if(pid===state.pid)state.page="studio";
  history.replaceState(null,"",localTables&&pid===state.pid?"#"+state.pid:location.pathname);
  if(!localTables)await list(g,2);
}
async function chooseRevision(g,id){
  const path=root()+"/datasets/"+id;
  const preview=await api(g,path+"/preview");
  const revision=await api(g,path);
  if(!preview.values_redacted || revision.project_id!==state.pid || revision.dataset_revision_id!==id ||
    revision.state!=="ready" || ["project_id","dataset_revision_id","asset_id","asset_revision_id"].some(k=>preview[k]!==revision[k])) throw Error();
  Object.assign(state,{revision,preview,page:"goal",goal:state.goal,history:[],active:null,fold:false,full:false});
  history.replaceState(null,"",location.pathname);
}
async function createProject(g,name){
  const p=await api(g,projects,post({contract_version:"create-private-project-v2",name}));
  await workspace(g,p.project_id);
}
function columns(region,currency) {
  return [...(region?[{name:"region",kind:"text",required:true}]:[]),
    {name:"revenue",kind:"money",unit:currency,required:true},{name:"date",kind:"date",required:true}];
}
async function upload(g,file,name,region,currency){
  if(!file || !/\.(csv|xlsx)$/.test(file.name) || !name.trim()) throw {code:"upload"};
  const metadata={contract_version:"dataset-upload-v1",dataset_name:name.trim(),filename:file.name,columns:Array.isArray(region)?region:columns(region,currency)};
  const header=btoa(Array.from(new TextEncoder().encode(JSON.stringify(metadata)),b=>String.fromCharCode(b)).join(""))
    .replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
  const mime=file.name.endsWith(".csv")?"text/csv":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  let r;
  try {
    r=await api(g,root()+"/datasets",{method:"POST",headers:{"Content-Type":mime,
      "Idempotency-Key":crypto.randomUUID(),"X-Dataset-Metadata":header},body:file});
  } catch(e) {
    if(![401,403,404].includes(e.status)) throw {code:"upload",uploadMessage:uploadFailure(e,true,t)};
    throw e;
  }
  await revisions(g);
  if(Array.isArray(region)&&region.some(c=>c.role==="order_id")){
    await workspace(g,state.pid);
    state.page="home";
    notify(t("Ready for order reconciliation.","已就绪，可核对订单和结算。"));
    return;
  }
  await chooseRevision(g,r.dataset_revision_id);
}
const label=r=>`${r.dataset_name} · ${r.original_filename} · V${r.revision_number}`;
function versions(asset,exclude){
  const rows=state.revisions.filter(r=>r.asset_id===asset && r.dataset_revision_id!==exclude);
  dialog(exclude?t("Compare with…","选择对照版本"):t("Data versions","数据版本"),
    `<p>${exclude?t("Use the same dataset, periods, regions and currency.","同一数据集，月份、地区与币种须对齐。"):
    t("Opening a revision starts a new analysis. Past records are kept.","切换版本会新建分析，保留原记录。")}</p>`+
    (rows.map(r=>btn(exclude?"peer":"revision",esc(label(r)),"archiveItem",r.dataset_revision_id)).join("")||
    t("Upload another revision under the same dataset name.","请在同一数据集名称下上传另一修订。")));
}
async function choosePeer(g){
  try {
    await revisions(g);
    await sameUser(g);
    const source=state.page==="goal"?state.revision:state.active.sources[0];
    versions(source.asset_id||source.asset,source.dataset_revision_id||source.id);
  } catch {if(g===generation)changed();}
}
async function ask(g,q,peer){
  const initial=state.page==="goal";
  const text=q.trim();
  if(!text) throw {code:"scope"};
  choice=text;
  const body=initial?{id:crypto.randomUUID(),revision:state.revision.dataset_revision_id}:
    {action:"ask",version:state.active.doc.version};
  const path=initial?base():base()+"/"+state.active.doc.id;
  const data=await api(g,path,post({...body,question:text,peer}));
  replace(data,initial?"insights":"work");
  choice=null;
}
async function edit(g,action,extra={},tab=state.tab){
  const doc=state.active.doc;
  const data=await api(g,base()+"/"+doc.id,post({action,version:doc.version,...extra}));
  const draft=state.draft;
  replace(data,tab);
  state.draft=draft;
}
async function check(g){
  if(state.page==="lab"){
    const data=await api(g,base()+"/"+state.active.doc.id);
    if(data.doc.version!==state.active.doc.version) throw Error();
    state.active=data;
  } else if(["history","reports"].includes(state.page)&&state.pid&&!localTables){
    await list(g);
  } else if(state.page==="goal"){
    await api(g,root()+"/datasets/"+state.revision.dataset_revision_id);
  } else if(state.pid){
    await revisions(g);
    if(!localTables)await list(g,2);
  }
}
function hits(){
  const words=state.query.trim().split(/\s+/).map(norm);
  return state.history.filter(({doc,sources,reconciliation})=>{
    if(reconciliation){
      if(state.filter&&!sources.some(s=>s.asset===state.filter))return false;
      const index=[doc.date,pairTitle(),...sources.flatMap(s=>[s.name,file(s),s.period]),
        ...reconciliation.rows.flatMap(r=>[r.key,money(r.delta),...([r.due,r.paid].filter(Boolean).map(x=>money(x.cents)))])].map(norm);
      return words.every(w=>index.some(n=>n.includes(w)));
    }
    if(state.filter && state.filter!==sources[0].asset) return false;
    const index=[doc.date,...doc.logs.flatMap(l=>[l.q,...(l.focus?describe(sources,l.focus):[])]),
      ...sources.flatMap(s=>[s.name,file(s),...s.regions,...s.months,...s.totals.map(money),...s.values.flat().map(money)])].map(norm);
    return words.every(w=>index.some(n=>n.includes(w)));
  });
}
function results(){
  const matches=hits(), data=matches.find(d=>d.doc.id===state.selected)||matches[0];
  state.selected=data?.doc.id;
  $("count").textContent=String(matches.length);
  $("list").innerHTML=matches.map(({doc,sources})=>btn("read",
    `<small>${esc(new Date(doc.date).toLocaleString(language()))}</small><strong>${esc(sessionHeading(doc))}</strong>
     <small>${esc(file(sources[0]))} · ${doc.pins.length} ${t("pins","项固定")}</small>`,
    "archiveItem "+(doc.id===state.selected?"active":""),doc.id)).join("");
  if(!data){
    $("reader").innerHTML=`<div class="card"><h2>${t("No matching reports","没有匹配的报告")}</h2>${btn("reset",t("Clear filters","清除筛选"),"link")}</div>`;
    return;
  }
  if(data.reconciliation){
    $("reader").innerHTML=btn("resume",t("Open reconciliation","打开核对报告"),"primary",data.doc.id)+pairReport(data);
    return;
  }
  const {doc,sources}=data, sections=[t("Report","报告"),t("Data","数据"),t("Analysis record","分析记录")];
  const f=state.preview||doc.logs[0].focus;
  $("reader").innerHTML=`<section class="card"><div class="between wrap"><h2>${esc(doc.start.question)}</h2>
    ${btn("resume",t("Continue","继续分析")+" ↗","primary",doc.id)}</div><small>${esc(sources.map(file).join(" / "))}</small>
    <div class="segment">${sections.map((s,i)=>btn("section",s,state.section===i?"on":"",i)).join("")}</div>
    ${state.section===1?evidence(data,state.query.trim().split(/\s+/).map(norm)):
      state.section===2?conversation(data,true):board(data,"history",f)+`<p>${esc(describe(sources,f)[1])}</p>`+report(data,true)}</section>`;
  $("reader").querySelector(".match")?.scrollIntoView({block:"nearest"});
}
function archive(){
  const options=new Map(state.history.flatMap(({sources})=>sources.map(s=>[s.asset,s.name])));
  return `<div class="between"><h1>${ui.names().history} · <span id="count"></span></h1><small>${t("Read only","只读")}</small></div>
    <div class="row filters"><input type="search" id="search" class="box" value="${esc(state.query)}"
      placeholder="${t("Search files, questions or amounts","搜文件、问题或金额")}">
    <select id="filter" aria-label="${t("Dataset","数据集")}"><option value="">${t("All data","全部数据")}</option>
    ${Array.from(options,([key,name])=>`<option value="${key}" ${key===state.filter?"selected":""}>${esc(name)}</option>`).join("")}</select></div>
    <div class="archives"><div id="list"></div><div id="reader"></div></div>`;
}
function render(){
  if(!auth.session)return changed();
  const {page,pid}=state, user=studioUser;
  const note=durableTables?t("Private local workspace","本机私有工作区"):localTables?
    t("Isolated temporary session","本机隔离临时会话"):t("Local · Synthetic only","本机 · 仅合成数据");
  let body;
  if(page==="landing")body=ui.landing(state,user);
  else if(page==="projects")body=ui.projectList(state);
  else if(!pid)body=ui.emptyPage(page);
  else {
    const panel=page==="lab"?lab(state):localTables?'<section id="localTables"></section>':
      page==="history"?archive():page==="reports"?ui.reports(state):monthly(state,foundation);
    const raw=localTables&&page!=="lab";
    body=raw?ui.projectBar(state,"",`<button type="button" class="primary" id="newAnalysis" hidden></button>`)+
      panel+'<section id="projectShelf" hidden></section>':ui.projectBar(state,note)+panel;
  }
  const rail=localTables?{view:["landing","projects"].includes(page)?"":"analyze"}:null;
  app.innerHTML=ui.navigation(page,user,avatar.color,rail)+`<main class="page ${page}">${body}</main>`;
  if(["landing","projects"].includes(page)){
    const g=generation;
    bindProjectControls(app,state,async commit=>{
      const projects=catalog(await api(g,catalogPath));
      await sameUser(g);
      fresh(g);
      const message=await commit(projects,(path,body)=>api(g,path,post(body)));
      fresh(g);
      if(!message)return;
      await run(async n=>{await workspace(n,pid);state.page=page;history.replaceState(null,"",location.pathname);});
      notify(message);
    });
  }
  if(localTables&&$("localTables")){
    const box=$("localTables"),g=generation,project=root();
    if(!workspaces.has(pid))workspaces.set(pid,projectMemory());
    const memory=workspaces.get(pid);
    const revision=memory.revision, input=memory.drafts.get(revision)||"";
    import("./tables.js").then(({bindTables})=>{
      if(g!==generation||!box.isConnected)return;
      const request=async(path,init)=>{
        const media=init?.binary?cleanedExportType(path):null;
        const r=await api(g,project+"/tables"+path,media?undefined:init,false,media);
        await sameUser(g);
        return r;
      };
      desk=workbench(box,request,memory);
      bindTables(box,request,{
        page:"studio",revision,turn:input?memory.parent(revision):memory.turn,input,flow:desk,hybrid,
        onRevision(id){
          if(g!==generation||!box.isConnected)return;
          if(id!==memory.revision)memory.turn="";
          memory.revision=id;
        },
        onTurn(turn){
          if(g===generation&&box.isConnected)memory.turn=turn;
        }
      });
    });
  }
  if(page==="history"&&!localTables&&pid)results();
  if(page==="lab"&&state.tab==="work")window.scrollTo(0,0);
  if($("msgs")){
    const doc=state.active.doc;
    const current=$("log"+(doc.logs.at(-1).focus?doc.cursor:doc.logs.length-1));
    $("msgs").scrollTop=current.previousElementSibling.getBoundingClientRect().top-$("msgs").getBoundingClientRect().top-12;
  }
  for(const plot of document.querySelectorAll(".plot")){
    const el=plot.querySelector(".selected")||plot.querySelectorAll("g")[Number(plot.dataset.focus)];
    if(el) plot.scrollLeft=el.getBoundingClientRect().left-plot.getBoundingClientRect().left-plot.clientWidth/2;
  }
}

function menu(open){
  document.body.classList.toggle("menuOpen",open);
  const control=app.querySelector('.mobileBar [data-action="menu"]');
  control?.setAttribute("aria-expanded",String(open));
  if(open)($("tasks")?.querySelector('.studioParent[aria-expanded="false"]')||$("tasks")?.querySelector('[aria-current="page"]'))?.focus();
  else control?.focus();
}
function reflectProfile(){
  // Do not remount the workspace while a file is loading or a question is being edited.
  const name=studioUser.display_name;
  const label=app.querySelector(".accountSlot b"),badge=app.querySelector(".accountSlot .avatar");
  const greeting=app.querySelector(".welcome h1 em");
  if(label)label.textContent=name;
  if(badge){
    badge.textContent=initial(name);
    badge.dataset.tone=avatar.color;
  }
  if(greeting)greeting.textContent=name+t(".","。");
}

function showProfile(g){
  const user=studioUser;
  reflectProfile();
  const summary=ui.profile(user,avatar.color);
  dialog(t("My profile","个人资料"),summary+(profileEditable?profileForm(user,avatar.color):""));
  if(!profileEditable)return;
  modal.className="profileDialog";
  modal.querySelector("h2").id="profileTitle";
  modal.setAttribute("aria-labelledby","profileTitle");
  bindProfile(modal,user,avatar.color,async (name,tone)=>{
    if(name!==user.display_name){
      const result=await api(g,"/product-api/v2/profile",post({display_name:name,expected_display_name:user.display_name}));
      if(result.display_name!==name)throw Error("Unconfirmed name");
    }
    await sameUser(g);
    fresh(g);
    if(studioUser.display_name!==name)throw Object.assign(Error("Changed"),{status:409});
    const stored=tone===avatar.color||avatar.set(tone);
    reflectProfile();
    modal.close();
    notify(stored?t("Profile saved","个人资料已保存"):
      t("Profile saved. Avatar color is temporary in this browser.","个人资料已保存，浏览器只能临时保留头像颜色。"));
  });
  $("profileName").focus({preventScroll:true});
}
function showPrefs(tab){
  if((tab==="model"&&!hybrid)||(tab==="notifications"&&!weeklyMail))return;
  modal.className=tab?"settingsPage":"accountPop";
  modal.innerHTML=tab?ui.settingsPage(tab,prefs,auth.recovery,localTables,hybrid,localTables,weeklyMail):ui.accountMenu();
  modal.showModal();
  if(tab==="notifications"){
    const g=generation,project=state.projects.find(p=>p.project_id===state.pid);
    const host=$("mailSettings"),path=root()+"/tables/weekly-mail/";
    bindMailNotifications(host,project,async(op,body)=>{
      if(!host.isConnected||!project||state.pid!==project.project_id)throw new DOMException("Changed","AbortError");
      const result=await api(g,path+op,{...post(body),redirect:"error"});
      await sameUser(g);
      return result;
    });
  }
  if(tab==="model"){
    const g=generation,path="/product-api/v2/model-access";
    const request=async init=>{
      const reply=await api(g,path,init);
      await sameUser(g);
      return reply;
    };
    const syncModel=detail=>{
      if(g===generation)$("localTables")?.dispatchEvent(new CustomEvent("studio-model-updated",{detail}));
    };
    bindModelAccess($("modelAccess"),{
      read:()=>request(),
      write:body=>request({...post(body),redirect:"error"}),
      refreshed:syncModel,updated:syncModel
    });
  }
}
modal.addEventListener("close",()=>{
  if(!modal.open&&$("modelKey"))modal.replaceChildren();
});
if(hybrid)document.addEventListener("studio-model-settings",async()=>{
  if(pending||!auth?.session||modal.open)return;
  const g=generation;
  try { await sameUser(g); }
  catch { if(g===generation)changed(); return; }
  if(g===generation&&!modal.open)showPrefs("model");
});
modal.addEventListener("click",e=>{
  if(e.target!==modal||!modal.matches(".accountPop,.settingsPage"))return;
  const b=modal.getBoundingClientRect();
  if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)modal.close();
});
modal.addEventListener("close",()=>{
  if(!modal.open){modal.removeAttribute("aria-labelledby");modal.className="";modal.replaceChildren();}
});


function fileDialog(file,builtin=false){
  if(!file||pending||!["home","studio","goal"].includes(state.page)||!state.pid) return;
  if(foundation)return run(async g=>{
    const {confirmMapping}=await import("./mapping.js");
    const fmt=file.name.split(".").pop();
    if(!["csv","xlsx"].includes(fmt))throw {code:"upload"};
    const {fields}=await api(g,root()+"/studio-inspect/"+fmt,{method:"POST",body:file});
    return ()=>confirmMapping(dialog,file,fields,builtin,(name,selected)=>{
      if(g!==generation||pending)return;
      modal.close();
      modal.replaceChildren();
      run(next=>upload(next,file,name,selected));
    });
  });
  dialog(t("Check your file","确认文件"),`<p>${esc(file.name)}</p><form id="upload">
    <label>${t("Dataset name · reuse to add a revision","数据集名称 · 同名追加修订")}
    <input id="dataset" class="box" value="${esc(file.name.replace(/\.[^.]+$/,""))}" maxlength="120" required></label>
    <div class="row wrap"><select id="fields" aria-label="${t("Columns","列")}"><option>region,revenue,date</option><option>revenue,date</option></select>
    <select id="currency" aria-label="${t("Currency","币种")}"><option>USD</option><option>CNY</option><option>EUR</option></select>
    <button class="primary" id="confirm">${t("Upload","上传")}</button></div></form>`);
  $("upload").onsubmit=e=>{
    e.preventDefault();
    const args=[$("dataset").value,!$("fields").selectedIndex,$("currency").value];
    modal.close();
    modal.replaceChildren();
    run(g=>upload(g,file,...args));
  };
}
async function action(g,k,i) {
  const {active:data,page,pid}=state;
  const index=Number(i);
  if(k==="logout"){
    if(await auth.logout()) sessions?.postMessage("changed");
    return changed();
  }
  if(k==="analysis"&&!localTables&&pid){
    if(page==="goal"||page==="studio")return check(g);
    const uid=data?.doc.id||state.last||state.history[0]?.doc.id;
    if(uid)return action(g,"resume",uid);
  }
  if(["landing","projects","home","project","checks","analysis","studio","reports","history"].includes(k)){
    choice=null;
    const next=k==="project"?i:pid, last=data?.doc.id||state.last;
    app.replaceChildren();
    await workspace(g,next);
    if(state.pid&&pid===state.pid)state.last=last;
    const target=["project","analysis"].includes(k)?"studio":k;
    if(k==="project"&&state.pid!==next){state.page="projects";return;}
    state.page=target;
    if(!localTables&&state.pid&&["reports","history"].includes(target))await list(g);
    if(target!=="studio")history.replaceState(null,"",location.pathname);
    if(!localTables&&k==="studio"&&data&&!data.reconciliation&&pid===state.pid){
      await chooseRevision(g,data.doc.refs[0].id);
    }
    window.scrollTo(0,0);
    return;
  }
  if(k==="resume"||k==="openReport"){
    const result=await api(g,base()+"/"+i);
    state.full=state.fold=false;
    return replace(result,k==="openReport"?"report":"work");
  }
  if(k==="inspect"){
    const r=await api(g,root()+"/datasets/"+i);
    if(r.project_id!==pid||r.dataset_revision_id!==i||r.state!=="ready")throw Error();
    await sameUser(g);
    dialog(ui.names().checks,ui.quality(r));
    return;
  }
  if(k==="preview"){
    await check(g);
    await sameUser(g);
    dialog(label(state.revision),previewTable(state.preview.tables[0]));
    return;
  }
  if(k==="revision") return chooseRevision(g,i);
  if(k==="begin" || k==="prompt" || k==="send" || k==="peer"){
    const q=k==="begin"?state.goal:k==="prompt"?i:k==="peer"?choice:state.draft;
    return ask(g,q,k==="peer"?i:undefined);
  }
  if(k==="jump" || k==="restore"){
    state.full=state.fold=false;
    return edit(g,k,{index},"work");
  }
  if(k==="pin"||k==="remove"){
    if(state.tab==="insights" && k==="pin") return edit(g,"initial");
    return edit(g,k==="pin"?"pin":"unpin",k==="pin"?{}:{index});
  }
  if(k==="cell" && page==="lab"){
    const [m,r]=i.split(":").map(Number);
    return edit(g,state.tab==="insights"?"explore":"select",{m,r},"work");
  }
  await check(g);
  if(k==="tab"||k==="copilot"){
    state.tab=k==="copilot"?"work":i;
    state.full=state.fold=false;
    history.replaceState(null,"",`#${pid}/${state.active.doc.id}/${state.tab}`);
  }
  if(k==="expand")state.full=!state.full;
  if(k==="fold"){state.fold=true;state.full=false;}
  if(k==="language")switchLanguage();
  if(k==="versions") {await revisions(g);versions(i);}
  if(k==="rounds"){
    dialog(t("Exploration history","探索记录"),data.doc.logs.map((l,j)=>l.focus?
      btn("jump",`<strong>${esc(l.q)}</strong><small>${esc(describe(data.sources,l.focus)[0])}</small>`,
      "archiveItem "+(data.doc.cursor===j?"active":""),j):"").join(""));
  }
  if(page==="history"){
    if(k==="read"){state.selected=i;state.preview=null;state.section=0;}
    if(k==="section")state.section=index;
    if(k==="reset"){state.query="";state.filter="";state.section=0;state.preview=null;}
    const selected=hits().find(d=>d.doc.id===state.selected);
    if(!selected && ["proof","cell"].includes(k)) throw Error();
    if(k==="cell"){
      const [m,r]=i.split(":").map(Number);
      state.preview={...selected.doc.logs[0].focus,m,r};
    }
    if(k==="proof")dialog(t("Evidence","数据依据"),evidence(selected));
  } else if(k==="proof") dialog(t("Evidence","数据依据"),evidence(data));
}

function switchLanguage(){
  document.documentElement.lang=t("zh-CN","en");
  try { saveLocale(localStorage,language()); } catch { /* In-memory choice only. */ }
}
document.addEventListener("click",async e=>{
  const b=e.target.closest("[data-action]");
  if(!b || b.disabled)return;
  const {action:k,i}=b.dataset;
  if(k==="menu")return menu(!document.body.classList.contains("menuOpen"));
  if(k==="foldStudio")return desk?.go(k);
  if(desk?.busyNow()&&["landing","projects","project","analysis","analyze","reports","charts","language"].includes(k)){
    notify(t("An analysis is in progress. Wait for its result before switching.","正在分析，请等待本次结果再切换。"));
    return;
  }
  if(document.body.classList.contains("menuOpen"))menu(false);
  if(localTables&&desk&&k==="analysis")return;
  if(localTables&&desk&&["analyze","reports","charts"].includes(k))return desk.go(k);
  if(k==="close"){modal.close();modal.replaceChildren();return;}
  if(k==="reload"){location.reload();return;}
  if(pending&&!["home","logout"].includes(k))return;
  if(modal.open){modal.close();modal.className="";modal.replaceChildren();}
  if(k==="pair"&&foundation){
    return run(async g=>{
      await revisions(g);
      return ()=>pairDialog(dialog,state.revisions,selection=>{
        if(pending||g!==generation)return;
        modal.close();
        modal.replaceChildren();
        run(async next=>{
          try{
            const result=await api(next,root()+"/reconciliation",post({...selection,id:crypto.randomUUID()}));
            replace(result,"report");
          }catch(error){
            if(error.status===422&&pairError(error.code))throw {code:"upload",uploadMessage:pairError(error.code)};
            throw error;
          }
        });
      });
    });
  }
  if(k==="recovery" && auth.recovery){
    recoveryDialog({session:auth.session,changed});
    return;
  }
  if(["profile","prefs","settings","preference"].includes(k)){
    const g=generation;
    try { await sameUser(g); }
    catch { if(g===generation) changed(); return; }
    if(g!==generation)return;
    if(k==="profile")return showProfile(g);
    if(k==="preference"){
      const [key,value]=i.split(":");
      if(!Object.hasOwn(prefs,key))return;
      prefs[key]=value;
      try{ localStorage.setItem("studio.view."+key,value); }catch{/* Session only. */}
      ui.applyPreferences(prefs);
      return showPrefs(key==="palette"?"analysis":"general");
    }
    return showPrefs(k==="prefs"?i:"");
  }
  if(k==="sample"){
    fileDialog(new File([sampleCSV(i==="1")],"studio-example.csv",{type:"text/csv"}),true);
    return;
  }
  if(k==="browse"){$("file").value="";$("file").click();return;}
  if(k==="create"){
    dialog(t("New project","新建项目"),`<form id="new"><label>${t("Project name","项目名称")}
      <input class="box" id="name" required maxlength="120"></label><button id="save" class="primary">${t("Create","创建")}</button></form>`);
    $("new").onsubmit=e=>{e.preventDefault();const name=$("name").value;modal.close();modal.replaceChildren();run(g=>createProject(g,name));};
    return;
  }
  if(k==="goal"){$("goal").value=goals()[Number(i)];$("goal").dispatchEvent(new Event("input",{bubbles:true}));$("goal").focus();return;}
  await run(g=>action(g,k,i),true);
  if(k==="language"&&auth.session&&$("tasks"))showPrefs("general");
  if(["prompt","send","peer","copilot"].includes(k)&&!modal.open){
    $("entry")?.scrollIntoView({block:"center"});
    $("entry")?.focus({preventScroll:true});
  }
});
document.addEventListener("change",e=>{
  const el=e.target;
  if(el.id==="file")fileDialog(el.files[0]);
  if(el.id==="project"){
    if(desk?.busyNow())el.value=state.pid;
    else run(g=>action(g,"project",el.value),true);
  }
  if(el.id==="filter"){state.filter=el.value;state.preview=null;results();}
  if(el.id==="month"){
    const f=state.page==="history"?(state.preview||hits().find(d=>d.doc.id===state.selected).doc.logs[0].focus):
      state.tab==="insights"?state.active.doc.logs[0].focus:state.active.doc.focus;
    run(g=>action(g,"cell",el.value+":"+f.r));
  }
});
document.addEventListener("input",e=>{
  if(e.target.id==="entry")state.draft=e.target.value;
  if(e.target.id==="goal"){
    state.goal=e.target.value;
    $("length").textContent=state.goal.length+" / 400";
    app.querySelector('[data-action="begin"]').disabled=!state.revision||!state.goal.trim();
  }
  if(e.target.id==="search"){
    state.query=e.target.value;
    state.preview=null;
    state.section=/\d{2}/.test(state.query)?1:0;
    results();
  }
});
document.addEventListener("keydown",e=>{
  if(e.key==="Escape"&&document.body.classList.contains("menuOpen"))menu(false);
  if(e.target.matches?.('[data-action="foldStudio"]')&&["ArrowLeft","ArrowRight"].includes(e.key)){
    e.preventDefault();
    if((e.key==="ArrowRight")!==(e.target.getAttribute("aria-expanded")==="true"))desk?.go("foldStudio");
    return;
  }
  if(e.isComposing || e.shiftKey)return;
  if(e.key==="Enter"&&e.target.id==="entry"){e.preventDefault();run(g=>action(g,"send")).then(()=>$("entry")?.focus());}
  if(["Enter"," "].includes(e.key) && e.target.matches("g[data-action]")){
    e.preventDefault();
    e.target.dispatchEvent(new MouseEvent("click",{bubbles:true}));
  }
});
window.addEventListener("dragover",e=>e.preventDefault());
window.addEventListener("drop",e=>{e.preventDefault();if(e.target.closest(".drop"))fileDialog(e.dataTransfer.files[0]);});
document.addEventListener("visibilitychange",()=>{
  if(!document.querySelector('meta[name="access-watch"]') && !document.hidden&&auth.session&&!pending)run(check);
});

// Share the access watch's focus/visibility and six-second checks. A late
// response cannot repopulate the previous user's workspace or overwrite edits.
const projectSync={
  async prepare(body){
    const all=catalog(body);
    const known=new Map([...state.projects,...(state.hiddenProjects||[])].map(p=>[p.project_id,p]));
    if(all.length===known.size&&all.every(p=>known.get(p.project_id)?.project_version===p.project_version))return;
    return projectPrefs.split(all);
  },
  apply(result){
    if(!result)return;
    const {change,archived}=result;
    const listing=["landing","projects"].includes(state.page);
    if(archived&&!listing){
      // Clear a previously visible report or preview synchronously, before
      // the access watch unmasks this tab. Never auto-open another project.
      if(!change)throw Error("Archived project");
      ++generation;
      desk?.dispose();desk=null;
      modal.close();modal.replaceChildren();
      history.replaceState(null,"",location.pathname);
      state={...empty(),page:"projects"};
      notify(t("This project moved to Trash.","该项目已移入回收站。"));
    }else if(!change||pending||document.querySelector(".projectDialog[open],.projectMenu[open],[data-restore]:disabled"))return;
    const {projects,hiddenProjects}=change;
    for(const id of workspaces.keys())if(!projects.some(p=>p.project_id===id))workspaces.delete(id);
    const selected=projects.find(p=>p.project_id===state.pid);
    const pid=selected?.project_id||projects[0]?.project_id||"";
    if($("mailSettings")&&(pid!==state.pid||selected?.project_version!==known.get(state.pid)?.project_version)){
      modal.close();modal.replaceChildren();
    }
    Object.assign(state,{projects,hiddenProjects,pid});
    if(!listing&&!archived&&selected&&$("project")){
      // Rename or add options in place so an unsent question stays intact.
      $("project").replaceChildren(...projects.map(p=>new Option(p.name,p.project_id,false,p.project_id===pid)));
      return;
    }
    const trash=$("projectBin")?.getAttribute("aria-pressed")==="true";
    const query=$("projectSearch")?.value;
    const searching=document.activeElement?.id==="projectSearch";
    const review=app.querySelector(".projectReview")?.open;
    render();
    if(trash)$("projectBin")?.click();
    if(review&&app.querySelector(".projectReview"))app.querySelector(".projectReview").open=true;
    if($("projectSearch")){
      $("projectSearch").value=query||"";
      $("projectSearch").dispatchEvent(new Event("input"));
      if(searching)$("projectSearch").focus({preventScroll:true});
    }
  }
};

export function startStudio(client,channel,destination){
  auth=client;
  ui.applyPreferences(prefs);
  sessions=channel;
  const uuid="[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}";
  const link=new RegExp("^#("+uuid+")/("+uuid+")/(insights|work|report)$","i").exec(destination);
  const expires=Date.parse(auth.session.expires_at);
  if(!Number.isFinite(expires))throw Error("Missing expiry");
  const timer=setTimeout(()=>changed(true),Math.max(0,expires-Date.now()));
  const projectLink=localTables&&new RegExp("^#"+uuid+"$","i").test(destination)?[destination.slice(1)]:[];
  run(async g=>{
    const preference=await avatarPreference(auth.session.user.user_id);
    fresh(g);
    avatar=preference;
    projectPrefs=projectPreferences(auth.session.user.user_id,syncedProjects);
    await workspace(g,...(link?link.slice(1).map(x=>x.toLowerCase()):projectLink));
  });
  return watchAccess(auth.session,()=>{
    const {pid,page,revision,history,active}=state;
    const current=page==="lab"?active:null;
    const visible=["history","reports","home","studio"].includes(page)?history:[];
    const sources=current?.doc.refs.map(ref=>ref.id)||[];
    const ids=visible.flatMap(row=>row.doc.refs.map(ref=>ref.id));
    if(page==="goal"&&revision)ids.push(revision.dataset_revision_id);
    if(["home","checks","studio","goal"].includes(page))ids.push(...state.revisions.map(r=>r.dataset_revision_id));
    const syncProjects=syncedProjects&&!pending&&!!projectPrefs;
    const listing=syncProjects&&["landing","projects"].includes(page);
    const preview=syncProjects&&$("sourcePreview")?.open?$("rawJobs")?.value:"";
    return {project:listing?"":pid,active:current?.doc.id,sources,syncProjects,generation,preview,rawOnly:page==="studio"&&syncedProjects,
      revisions:[...new Set([...ids,...sources])],sessions:visible.map(row=>row.doc.id)};
  },()=>{clearTimeout(timer);clear(true);},syncedProjects?projectSync:undefined);
}
