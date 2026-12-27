import {moreProject,projectTools} from "./project-controls.js";
// Task navigation and presentation only. All data comes from the current authenticated session.
import {t,esc,button as btn,file} from "./views.js";
import {initial} from "./profile-editor.js";
import {heading} from "./reconciliation.js";
import {mark,planet,folder,glyph as g} from "./orbit.js";

export const names=()=>({
  landing:t("Home","首页"), projects:t("All projects","全部项目"), home:t("Data files","数据文件"),
  checks:t("Data checks","数据检查"), analysis:t("Analysis studio","分析工作台"),
  reports:t("Reports","分析报告"), history:t("Analysis history","分析记录")
});
const symbols={landing:"home",home:"library",analysis:"studio"};
const create=()=>btn("create",g("plus",16)+t("Create project","创建项目"),"primary create");
const accountName=user=>user.display_name?.trim()||t("My account","我的账户");
const textAvatar=(user,tone)=>`<span class="avatar" data-tone="${esc(tone)}" aria-hidden="true">${esc(initial(accountName(user)))}</span>`;
export function studioLinks({view,folded,reports,charts,draft}){
  const label=names().analysis;
  if(!reports)return `<button data-action="analysis" ${view?'aria-current="page"':""}>${g("studio")}<span>${label}</span></button>`;
  const item=(key,icon,text,after)=>`<button data-action="${key}" ${view===key?'aria-current="page"':""}>
    ${g(icon,16)}${text}${after}</button>`;
  const count=n=>n==null?"":`<span class="subcount">${Number(n)}</span>`;
  return `<button type="button" data-action="foldStudio" aria-controls="studioViews" aria-expanded="${!folded}" class="studioParent">
    ${g("studio")}<span>${label}</span>${g("down",15)}</button>
    <div id="studioViews" role="group" aria-label="${t("Project views","项目视图")}" ${folded?"hidden":""}>
      ${item("analyze","analyze",t("Analyze","提问分析"),`<span class="draftDot" ${draft?"":"hidden"} title="${t("Draft in this tab","本页有草稿")}"></span>`)}
      ${item("reports","reports",names().reports,count(reports))}
      ${item("charts","grid",t("Charts","图表库"),count(charts))}
    </div>`;
}

export function navigation(page,user,tone="peach",workbench=null) {
  const current=["lab","studio","goal"].includes(page)?"analysis":page;
  const labels=names();
  const tasks=keys=>keys.map(k=>`<button type="button" data-action="${k}" ${current===k?'aria-current="page"':""}>
    ${g(symbols[k]||k)}<span>${labels[k]}</span></button>`).join("");
  return `<div class="mobileBar"><button data-action="menu" aria-label="${t("Navigation","导航")}" aria-expanded="false" aria-controls="tasks">${g("menu",21)}</button>
    ${mark} Analytics Copilot</div><div class="shade" data-action="menu"></div>
    <nav id="tasks" aria-label="${t("Task navigation","任务导航")}">
    <button data-action="landing" class="wordmark">${mark} Analytics Copilot</button>
    <div class="navGroup" role="group" aria-labelledby="workspaceNav">
      <small id="workspaceNav">${t("Workspace","工作区")}</small>${tasks(["landing","projects"])}
      ${workbench?`<div id="studioNav">${studioLinks(workbench)}</div>`:""}
    </div>
    ${workbench?"":`<div class="navGroup" role="group" aria-labelledby="projectNav">
      <small id="projectNav">${t("Current project","当前项目")}</small>${tasks(["home","checks","analysis","reports","history"])}
    </div>`}
    <div class="accountSlot"><button data-action="settings" aria-haspopup="dialog" aria-label="${t("Account menu","账户菜单")}">
    ${textAvatar(user,tone)}<span><b>${esc(accountName(user))}</b><small>${t("My account","我的账户")}</small></span>${g("switch",15)}</button></div>
    </nav>`;
}

function projectSelect(state) {
  return `<select id="project" aria-label="${t("Switch project","切换项目")}">${state.projects.map(p=>
    `<option value="${esc(p.project_id)}" ${p.project_id===state.pid?"selected":""}>${esc(p.name)}</option>`).join("")}</select>`;
}
const capacity=p=>Number(p.used_bytes)===0?t("No stored data","暂无已存数据"):
  (p.used_bytes<1024?String(p.used_bytes)+" B":p.used_bytes<1048576?(p.used_bytes/1024).toFixed(1)+" KB":(p.used_bytes/1048576).toFixed(1)+" MB");
function rows(state,all){
  const items=state.projects.slice().reverse();
  const selected=items.findIndex(p=>p.project_id===state.pid);
  if(selected>0)items.unshift(...items.splice(selected,1));
  return `<div class="projectRows">
    <div class="projectHead" aria-hidden="true">
      <span>${t("Project","项目")}</span><span>${t("Status","状态")}</span><span>${state.raw?t("Next step","下一步"):t("Storage","存储")}</span>
    </div>
    ${items.slice(0,all?items.length:4).map((p,i)=>{
      const active=p.project_id===state.pid;
      return `<div class="projectLine">
        ${btn("project",folder(i%3)+`<strong title="${esc(p.name)}">${esc(p.name)}</strong>
          <span class="projectState ${active?"selected":""}">${active?t("Current project","当前项目"):t("Private project","私人项目")}</span>
          <span class="projectNext">${state.raw?t("Open studio","打开工作台"):capacity(p)}</span>`,"projectRow",p.project_id)}
        ${moreProject(p)}
      </div>`;
    }).join("")}</div>`;
}
export function landing(state,user){
  const hour=new Date().getHours(), empty=!state.pid&&!state.hiddenProjects?.length;
  const hello=hour<5?t("Welcome,","欢迎，"):hour<12?t("Good morning,","早上好，"):hour<18?t("Good afternoon,","下午好，"):t("Good evening,","晚上好，");
  return `<section class="hero ${empty?"empty":""}"><div class="heroInner"><div class="welcome">
    <h1>${hello}<em>${esc(accountName(user))}${t(".","。")}</em></h1>
    <p>${empty?t("Create a project to explore a CSV or Excel file.","创建项目，开始分析 CSV 或 Excel 文件。"):
      t("Continue a project or start with new data.","继续已有项目，或添加新数据开始分析。")}</p>
    ${create()}</div><div class="planet">${planet()}</div></div></section>
    ${empty?"":`<section class="homeList"><div class="between wrap"><h2>${t("Your projects","我的项目")}</h2>
      <div class="row wrap">${state.pid?projectSelect(state):""}${btn("projects",names().projects+g("right",16),"link")}</div></div>
      ${state.pid?rows(state,false):`<p>${t("Restore a project from All projects → Trash.","可以在「全部项目」的回收站中恢复项目。")}</p>`}</section>`}`;
}
export function projectList(state) {
  return `<div class="between wrap"><h1>${names().projects}</h1>${create()}</div>
    ${projectTools(state.hiddenProjects?.length||0)}
    <div id="projectActive">${state.pid?rows(state,true):emptyPage("projects",false)}</div>`;
}
export function emptyPage(page,action=true){
  const task=page==="studio"?"analysis":page;
  const descriptions={
    home:t("Create a project to upload and manage its data files.","先创建项目，即可上传和管理数据文件。"),
    checks:t("Create a project and import a file to check for missing values and duplicate rows.","创建项目并导入数据后，在这里检查缺失值和重复行。"),
    analysis:t("Create a project to choose your data and ask your first question.","创建项目后，在工作台选择数据并提出第一个问题。"),
    reports:t("Create a project and run an analysis to see its findings and charts here.","创建项目并完成分析后，在这里查看结论和图表。"),
    history:t("Create a project to keep its questions and revisit past results here.","创建项目后，在这里回顾提过的问题和分析结果。")
  };
  const art=action&&descriptions[task]?`<span class="taskIcon">${g(symbols[task]||task,31)}</span>`:folder(0);
  return `<section class="first">${art}<h1>${action?names()[task]||names().analysis:t("No projects yet","还没有项目")}</h1>
    <p>${descriptions[task]||t("Create a private project to get started.","创建一个私人项目，开始工作。")}</p>${action?create():""}</section>`;
}
export function projectBar(state,note,tools=""){
  return `<div class="projectBar between wrap"><div class="row">${folder(0)}${projectSelect(state)}</div>
    <div class="row wrap"><small>${note}</small>${tools}</div></div>`;
}
export function revisionRows(state,checks=false) {
  return state.revisions.map(r=>btn(checks?"inspect":"revision",`${g("file",19)}<span><strong>${esc(r.dataset_name)}</strong>
    <small>${esc(r.original_filename)} · V${r.revision_number}</small></span>
    <span>${esc(r.source_format.toUpperCase())} · ${capacity({used_bytes:r.source_bytes})}</span>
    <span>${checks?t("Review checks","查看检查"):t("Open","打开")} ${g("right",15)}</span>`,"archiveItem sourceRow",r.dataset_revision_id)).join("");
}
export function quality(r) {
  const sections=[["blocking_errors",t("Blocking errors","阻断错误")],["confirmations",t("Needs confirmation","需要确认")],["warnings",t("Warnings","警告")]];
  return `<p>${esc(r.original_filename)} · V${r.revision_number}</p>${sections.map(([key,name])=>{
    const issues=r.quality[key];
    return `<section class="checkRow"><strong>${name} · ${issues.length}</strong>${issues.map(issue=>
      `<p>${esc(issue.code)} · ${esc(issue.location?.column??"")} ${esc(issue.location?.row??"")}</p>`).join("")}</section>`;
  }).join("")}<small>${t("Only checks returned by the import service are shown.","仅展示导入服务返回的检查结果。")}</small>`;
}
export function reports(state){
  const entries=state.history.filter(d=>d.reconciliation||d.doc.pins.length);
  return `<h1>${names().reports}</h1><p>${t("Pinned results and saved reconciliations in this project.","当前项目内固定的分析结果与已保存的核对报告。")}</p>
    <div class="reportList">${entries.map(({doc,sources,reconciliation})=>btn("openReport",
      `${g("reports",21)}<span><strong>${esc(heading(doc))}</strong><small>${esc(sources.map(file).join(" / "))}</small></span>
      <span>${reconciliation?t("Reconciliation","核对"):doc.pins.length+t(" pinned"," 项固定")}</span>${g("arrow",18)}`,
      "sourceRow archiveItem",doc.id)).join("")||`<div class="first">${g("reports",30)}
      <p>${t("Pin a result in Analysis studio to include it here.","在分析工作台将结果固定到报告后，即可在这里查看。")}</p>
      ${btn("analysis",t("Open studio","打开工作台"),"primary")}</div>`}</div>`;
}

export function accountMenu(){
  return btn("profile",g("account")+t("My profile","个人资料"))+
    btn("prefs",g("settings")+t("Settings","设置"),"","general")+
    btn("logout",g("signout")+t("Sign out","退出登录"),"signOut");
}
export function profile(user,tone="peach"){
  return `<div class="profileSummary">${textAvatar(user,tone)}
    <div><strong>${esc(accountName(user))}</strong><small>${esc(user.account)}</small></div>
    <div class="profileOrbit">${planet()}</div>
  </div>`;
}
const defaults={motion:"on",palette:"echo",start:"landing"};
export function preferences(){
  const p={...defaults};
  try{
    for(const [key,alt] of Object.entries({motion:"off",palette:"contrast",start:"home"})){
      if(localStorage.getItem("studio.view."+key)===alt)p[key]=alt;
    }
  }catch{/* Optional device preferences only. */}
  return p;
}
export function applyPreferences(p){
  document.body.classList.toggle("noMotion",p.motion==="off");
  document.body.classList.toggle("contrast",p.palette==="contrast");
}
export function settingsPage(tab,p,recovery,raw,hybrid=false,workbench=false,mail=false){
  const items=[["general","sliders",t("General","通用")],
    ["analysis","chart",t("Analysis & export","分析与导出")],["privacy","shield",t("Data & privacy","数据与隐私")]];
  if(hybrid)items.splice(2,0,["model","layers",t("Model & API","模型与 API")]);
  if(mail)items.splice(1,0,["notifications","mail",t("Notifications","通知")]);
  const option=(key,value,caption,other)=>btn(key==="language"?"language":"preference",caption,other?"":"on",key+":"+value,"",!other);
  const pref=(title,note,body)=>`<div class="prefRow"><div><strong>${title}</strong><small>${note}</small></div><div class="row wrap">${body}</div></div>`;
  const zh=document.documentElement.lang==="zh-CN";
  const title=items.find(([id])=>id===tab)?.[2];
  const body={
    general:pref(t("Language","界面语言"),t("Applies across the workspace.","应用于整个工作区。"),option("language","en","English",zh)+option("language","zh-CN","简体中文",!zh))+
      pref(t("Start page","起始页面"),t("When you open Studio without a deep link.","直接打开工作台时使用，已有链接仍然有效。"),option("start","landing",names().landing,p.start!=="landing")+option("start","home",workbench?names().analysis:names().home,p.start!=="home"))+
      pref(t("Reduce motion","减少动态效果"),t("Pause orbit and import animations.","暂停星轨和导入动效。"),option("motion","off",t("On","开"),p.motion!=="off")+option("motion","on",t("Off","关"),p.motion!=="on")),
    analysis:pref(t("Chart colors","图表配色"),t("Adjust the contrast of chart marks.","调整图形标记的对比度。"),option("palette","echo",t("Default","默认"),p.palette!=="echo")+option("palette","contrast",t("High contrast","高对比度"),p.palette!=="contrast"))+
      pref(t("Reports","报告"),raw?t("Use a saved revision to export its questions and evidence.","在已保存的修订中导出问题及证据。"):t("Pinned results are stored with the analysis.","固定结果保存在对应分析中。"),raw?(workbench?"CSV · PPTX":"PPTX"):t("In Studio","工作台内")),
    model:hybrid?`<section id="modelAccess"><p role="status">${t("Loading model access…","正在读取模型设置…")}</p></section>`:"",
    notifications:mail?`<section id="mailSettings"><p role="status">${t("Loading notifications…","正在读取通知设置…")}</p></section>`:"",
    privacy:(recovery?pref(t("Account recovery","账户恢复"),t("Manage a one-time recovery code.","管理一次性恢复码。"),
      btn("recovery",t("Recovery code","恢复码"),"border")):"")+
      pref(t("Storage & access","存储与访问"),t("Review the workspace and data retention controls.","查看工作区与数据保留设置。"),`<a href="/">${t("Workspace & retention","工作区与保留区")} ↗</a>`)+
      pref(t("Local processing","本机处理"),raw?t("Uploaded tables are readable for one hour.","上传的原表可读取一小时。"):t("This workspace is for synthetic data only.","当前环境仅使用合成数据。"),g("shield",21))+
      (hybrid?pref("DeepSeek",t("Only the question you submit and available analysis options go to DeepSeek. Keep sensitive details out of questions. Choose Local tools for offline analysis.",
        "仅向 DeepSeek 发送本次提交的问题和可用分析选项。请勿在问题里填写敏感信息。需要离线分析时可选择「本地工具」。"),btn("prefs",t("Model & API","模型与 API"),"border","model")):"")
  }[tab];
  return `<div class="between"><h1>${t("Settings","设置")}</h1>${btn("close",g("close",20),"dismiss","",t("Close settings","关闭设置"))}</div>
    <div class="sheetTabs">${items.map(([id,ic,n])=>btn("prefs",g(ic,16)+n,id===tab?"active":"",id)).join("")}</div>
    <div class="prefTitle"><h2>${title}</h2><div>${planet()}</div></div>${body}`;
}
