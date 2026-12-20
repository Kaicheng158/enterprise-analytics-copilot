import {recoveryDialog} from "/recovery.js";
import {watchAccess} from "/access-watch.js";
import {uploadFailure} from "/upload-failure.js";
import {pairTitle,pairDialog,pairReport,pairError,heading as sessionHeading} from "./reconciliation.js";
import {sampleCSV} from "./samples.js";
import {saveLocale} from "/i18n.js";
import {sessionLock,sessionWrite} from "/session-write.js";
import {icon,wave,brand} from "./art.js";
import {$,t,esc,button as btn,title,file,scope,describe,board,conversation,report,evidence,norm,money,errorText} from "./views.js";

let auth, sessions;
const durableTables=document.querySelector('meta[name="local-tables"]')?.content==="persistent";
const localTables=!!document.querySelector('meta[name="local-tables"]');
const foundation=!!document.querySelector('meta[name="studio-foundation"]');
const projects="/product-api/v2/projects";
const modal=$("modal"), app=$("app");
const root=()=>projects+"/"+state.pid;
const base=()=>root()+"/studio";
const empty=()=>({projects:[],pid:"",revisions:[],history:[],page:"home",tab:"insights",
  full:false,fold:false,goal:"",draft:"",query:"",filter:"",section:0});
let state=empty(), generation=0, pending=false, choice=null, toast;
const language=()=>document.documentElement.lang;
const fresh=g=>{if(g!==generation) throw new DOMException("Changed","AbortError");};
function clear(keepLink=false) {
  generation++;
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
  modal.innerHTML=`<div class="between"><h2>${esc(name)}</h2>${btn("close",icon("close"),"","",t("Close","关闭"))}</div>${body}`;
  if(!modal.open) modal.showModal();
}
const post=body=>({method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":crypto.randomUUID()},body:JSON.stringify(body)});
async function api(g,path,init,skipDenied=false) {
  fresh(g);
  const res=init?await sessionWrite(auth.session,path,init,()=>g===generation,changed):
    await fetch(path,{cache:"no-store",credentials:"same-origin"});
  const body=await res.json().catch(()=>null);
  fresh(g);
  if(res.status===401) {changed(true);fresh(g);}
  if(skipDenied && [404,409].includes(res.status)) return null;
  if(!res.ok || !body){
    const code=typeof body?.detail==="string"?body.detail:body?.detail?.code;
    throw Object.assign(new Error("Unavailable"),{code,status:res.status});
  }
  return body;
}
async function sameUser(g) {
  const s=await sessionLock(()=>api(g,"/auth-api/session"));
  if(s.session_id!==auth.session?.session_id || s.user?.user_id!==auth.session?.user.user_id) changed();
  fresh(g);
}
async function run(action,interrupt=false) {
  if(pending&&!interrupt) return;
  const g=++generation;
  if(localTables)$("localTables")?.replaceChildren();
  pending=true;
  app.setAttribute("aria-busy","true");
  document.body.classList.add("loading");
  try {
    await action(g);
    fresh(g);
    if(auth.session) await sameUser(g);
    fresh(g);
    render();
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
async function workspace(g,pid,id,tab) {
  const {projects:available}=await api(g,"/product-api/v2/workspace");
  fresh(g);
  state={...empty(),projects:available,pid:available.find(p=>p.project_id===pid)?.project_id||available[0]?.project_id||""};
  if(!state.pid){
    history.replaceState(null,"",location.pathname);
    return;
  }
  await revisions(g);
  if(id && pid===state.pid && /^[a-f0-9-]{36}$/.test(id)){
    const data=await api(g,base()+"/"+id,null,true);
    if(data) return replace(data,["report","work"].includes(tab)?tab:"insights");
    notify(errorText());
  }
  history.replaceState(null,"",localTables?"#"+state.pid:location.pathname);
  await list(g,2);
}
async function chooseRevision(g,id){
  const path=root()+"/datasets/"+id;
  const preview=await api(g,path+"/preview");
  const revision=await api(g,path);
  if(!preview.values_redacted || revision.project_id!==state.pid || revision.dataset_revision_id!==id ||
    revision.state!=="ready" || ["project_id","dataset_revision_id","asset_id","asset_revision_id"].some(k=>preview[k]!==revision[k])) throw Error();
  Object.assign(state,{revision,preview,page:"goal",goal:"",history:[],active:null,last:null,fold:false,full:false});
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
  } else if(state.page==="history"){
    await list(g);
  } else if(state.page==="goal"){
    await api(g,root()+"/datasets/"+state.revision.dataset_revision_id);
  } else if(state.pid){
    await revisions(g);
    await list(g,2);
  }
}
const languageButton=()=>btn("language",t("简体中文","English"),"language");
const goals=()=>[t("Sales trend and unusual months","查看销售趋势和异常月份"),t("Regional contributions to growth","找出各地区对增长的贡献"),
  t("Compare versions","对比两版销售额"),t("Explore sales changes","自主探索值得关注的变化")];
function home(){
  const groups=new Map(state.revisions.map(r=>[r.asset_id,r.dataset_name]));
  return `<div class="hero"><small>ANALYTICS　/　COPILOT</small>
    <h1>${t("From one table to your next step.","从一张表，找到下一步。")}</h1>
    <p>${t("Choose your data and ask a question.<br>Explore trends, outliers and the changes behind them.",
    "选择数据，告诉我你想了解什么。<br>一起探索趋势、异常与背后的变化。")}</p>${wave()}</div>
    <div class="card"><div class="between wrap"><h2>${t("Start an analysis","开始一次分析")}</h2>
    <div class="row wrap">${state.pid?`<select id="project" aria-label="${t("Project","项目")}">${state.projects.map(p=>
      `<option value="${p.project_id}" ${p.project_id===state.pid?"selected":""}>${esc(p.name)}</option>`).join("")}</select>`:""}
    ${foundation&&!localTables&&state.pid?btn("pair",pairTitle(),"border"):""}
    ${btn("create",icon("plus")+t("New project","新建项目"),state.pid?"link":"primary")}</div></div>
    ${state.pid&&localTables?`<section id="localTables"></section>`:state.pid?`<div class="drop">${icon("file",32)}<h3>${t("Drop a synthetic CSV or XLSX here","拖入合成 CSV 或 XLSX")}</h3>
      <small>${foundation?t("Sales by region and month, or orders and settlements by ID. Confirm columns and currency.",
        "支持按月及地区的销售额，或按订单号的应结与实付表。请确认列与币种。"):
        t("One row per region and month, dated YYYY-MM-01","每月每地区一行，日期用 YYYY-MM-01")}</small><br>
      <input id="file" type="file" hidden accept=".csv,.xlsx">${btn("browse",t("Choose a file","选择文件"),"primary")}</div>
      <div class="row wrap">${Array.from(groups,([id,n])=>btn("versions",esc(n)+t(" · Versions ⌄"," · 版本 ⌄"),"link",id)).join("")}</div>
      ${state.revisions.map(r=>btn("revision",esc(label(r))+" ↗","archiveItem",r.dataset_revision_id)).join("")}`:
      `<p>${t("Create a private project to upload your first file.","创建私人项目后上传首份文件。")}</p>`}</div>
    <div class="between"><h2>${t("Recent analyses","最近分析")}</h2>${btn("history",t("All history","全部历史")+" ↗","link")}</div>
    ${state.pid&&!localTables?`<div class="row wrap"><small>${t("Quick start · 24 months of synthetic sales","快速体验 · 24 个月合成销售额")}</small>
    ${btn("sample",t("Original CSV","原版 CSV"),"link",0)}${btn("sample",t("Revised CSV","修订 CSV"),"link",1)}</div>`:""}
    <div class="recent">${state.history.map(data=>btn("resume",`<small>${esc(file(data.sources[0]))}　${data.doc.date.slice(0,10)}</small>
      <h3>${esc(sessionHeading(data.doc))}</h3><small>${data.doc.logs.length} ${t("answers","条回答")} · ${data.doc.pins.length} ${t("pins","项固定")} ↗</small>`,"card",data.doc.id)).join("")}</div>`;
}
function goal(){
  const r=state.revision, table=state.preview.tables[0];
  return `<div class="between"><h1>${t("What would you like to learn?","你想从这份数据中了解什么？")}</h1>${foundation?btn("pair",pairTitle(),"border"):""}${btn("home",t("Back","返回"))}</div>
    <div class="card">${btn("versions",esc(label(r))+" ⌄","link",r.asset_id)}
    <p>${table.total_rows} ${t("rows · Preview masked","行 · 预览已脱敏")}</p>
    <div class="tableWrap"><table><thead><tr>${table.columns.map(c=>`<th>${esc(c.name)} ${esc(c.unit||"")}</th>`).join("")}</tr></thead>
    <tbody>${table.rows.slice(0,3).map(row=>`<tr>${row.map(()=>"<td>•••</td>").join("")}</tr>`).join("")}</tbody></table></div>
    <textarea class="box" id="goal" rows="3" maxlength="400" placeholder="${t("Ask about sales…","写下你的分析目标…")}">${esc(state.goal)}</textarea>
    <div class="chips">${goals().map((q,i)=>btn("goal",q,"",i)).join("")}</div>${btn("begin",t("Start analysis","开始分析")+" →","primary")}</div>`;
}

function chat(){
  const {active:data,full,draft}=state;
  const [s]=data.sources, f=data.doc.focus;
  const prompts=[f.kind==="heat"?t("Regional shares","各地区占比和构成"):t("Heatmap","生成热力图"),
    f.kind==="rank"?t("Compare versions","比较两版"):t("Region ranking","地区排名"),
    f.kind==="trend"?t("Compare versions","比较两版"):t("Sales trend","销售趋势")];
  return `<aside class="talk"><div class="between chatHead"><div class="row">${icon("spark")}<b>Copilot</b><small>${t("Local rules","本地规则")}</small></div>
    <div>${btn("expand",icon("expand",16),"","",full?t("Exit full screen","退出全屏"):t("Full screen","全屏"))}
    ${btn("fold",icon("close",16),"","",t("Collapse","收起"))}</div></div>
    <div class="msgs" id="msgs">${conversation(data)}</div>
    <div class="compose"><small>${esc(scope(s,f))} · V${s.version}</small>
    <div class="chips">${(s.regions.length?prompts:[t("Sales trend","销售趋势"),t("Previous month","上个月呢"),t("Compare versions","比较两版")])
      .map(q=>btn("prompt",q,"",q)).join("")}</div>
    <div class="box row"><textarea rows="2" id="entry" placeholder="${t("Ask about this data…","继续问这份数据…")}" maxlength="400">${esc(draft)}</textarea>
    ${btn("send",icon("up"),"primary","",t("Send","发送"))}</div></div></aside>`;
}
function lab(){
  const {active:data,tab,full,fold}=state, {doc,sources}=data,[s]=sources;
  if(data.reconciliation)return '<div class="sheet">'+pairReport(data)+'</div>';
  const tabs=[["insights",t("Insights","洞察")],["work",t("Explore","探索")],["report",t("Report","报告")+(doc.pins.length?" · "+doc.pins.length:"")]];
  const bar=`<div class="between sub"><div class="row studioNav">${tabs.map(([id,n])=>btn("tab",n,tab===id?"active":"",id)).join("")}</div>
    <div class="row">${btn("versions",esc(file(s))+" ⌄","file",s.asset)}
    ${tab==="work"?btn("rounds",icon("clock"),"","",t("Rounds","探索记录")):btn("copilot",icon("spark")+t("Ask Copilot","问 Copilot"),"primary")}</div></div>`;
  if(tab==="work") return bar+`<div class="desk unified ${full?"expanded":""} ${full||fold?"single":""}">
    ${full?"":board(data,tab)}${fold?btn("copilot",icon("spark")+" Copilot","primary float"):chat()}</div>`;
  if(tab==="report") return bar+`<div class="sheet"><h1>${t("My analysis report","我的分析报告")}</h1>
    <p>${esc(sources.map(file).join(" / "))} · ${t("Pinned results only","只收录主动固定的结果")} ${btn("proof",t("Evidence","数据依据"),"link")}</p>${report(data)}</div>`;
  return bar+`<div class="sheet">${board(data,tab)}<div class="card"><h3>${t("Initial insight","初始洞察")}</h3>
    <p>${esc(describe(sources,doc.logs[0].focus).join(" · "))}</p>
    ${btn("proof",t("View evidence","查看数据依据"),"link")}${btn("copilot",t("Explore","继续探索")+" →","primary")}</div></div>`;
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
  const {doc,sources}=data, sections=[t("Report","报告"),t("Data","数据"),t("Conversation","对话")];
  const f=state.preview||doc.logs[0].focus;
  $("reader").innerHTML=`<section class="card"><div class="between wrap"><h2>${esc(doc.start.question)}</h2>
    ${btn("resume",t("Continue","继续分析")+" ↗","primary",doc.id)}</div><small>${esc(sources.map(file).join(" / "))}</small>
    <div class="segment">${sections.map((s,i)=>btn("section",s,state.section===i?"on":"",i)).join("")}</div>
    ${state.section===1?evidence(data,state.query.trim().split(/\s+/).map(norm)):
      state.section===2?conversation(data,true):board(data,"history",f)+`<p>${esc(describe(sources,f)[1])}</p>`+report(data,true)}</section>`;
  $("reader").querySelector(".match")?.scrollIntoView({block:"nearest"});
}
function archive(){
  if(localTables)return `<h1>${t("Analysis history","分析历史")}</h1><section id="localTables"></section>`;
  const options=new Map(state.history.flatMap(({sources})=>sources.map(s=>[s.asset,s.name])));
  return `<div class="between"><h1>${t("Analysis history","分析历史")} · <span id="count"></span></h1><small>${t("Read only","只读")}</small></div>
    <div class="row filters"><input type="search" id="search" class="box" value="${esc(state.query)}"
      placeholder="${t("Search files, questions or amounts","搜文件、问题或金额")}">
    <select id="filter" aria-label="${t("Dataset","数据集")}"><option value="">${t("All data","全部数据")}</option>
    ${Array.from(options,([key,name])=>`<option value="${key}" ${key===state.filter?"selected":""}>${esc(name)}</option>`).join("")}</select></div>
    <div class="archives"><div id="list"></div><div id="reader"></div></div>`;
}
function render(){
  const {page,pid,active}=state;
  document.body.classList.toggle("lab",page==="lab");
  if(!auth.session)return changed();
  const heading=page==="lab"?"Analysis Studio":page==="history"?t("History","历史"):t("Data Library","资料库");
  app.innerHTML=`<nav>${brand}${btn("home",icon("data",21)+t("Library","资料库"),["home","goal"].includes(page)?"on":"")}
    ${btn("analysis",icon("chart",21)+t("Analysis","分析"),page==="lab"?"on":"")}
    ${btn("history",icon("clock",20)+t("History","历史"),page==="history"?"on":"","","",!pid)}
    ${btn("settings",icon("expand",17)+t("Settings","设置"))}<b>LOCAL</b></nav>
    <header class="between"><div class="row"><strong>${heading}</strong>
    <small>${durableTables?t("Private local workspace","本机私有工作区"):localTables?t("Isolated temporary session","本机隔离临时会话"):t("Local · Synthetic only","本机 · 仅合成数据")}</small></div>
    ${btn("home",icon("plus")+t("New analysis","新建分析"),"primary")}</header>
    <main>${({home,goal,history:archive,lab})[page]()}</main>`;
  if(localTables&&$("localTables")){
    const box=$("localTables"),g=generation,project=root();
    import("./tables.js").then(({bindTables})=>{
      if(g!==generation||!box.isConnected)return;
      bindTables(box,async(path,init)=>{
        const r=await api(g,project+"/tables"+path,init);
        await sameUser(g);
        return r;
      });
    });
  }
  if(page==="history"&&!localTables) results();
  if(page==="lab" && state.tab==="work") window.scrollTo(0,0);
  if($("msgs")){
    const i=active.doc.logs.at(-1).focus?active.doc.cursor:active.doc.logs.length-1;
    const item=$("log"+i).previousElementSibling;
    $("msgs").scrollTop=item.getBoundingClientRect().top-$("msgs").getBoundingClientRect().top-12;
  }
  for(const plot of document.querySelectorAll(".plot")){
    const el=plot.querySelector(".selected")||plot.querySelectorAll("g")[Number(plot.dataset.focus)];
    if(el) plot.scrollLeft=el.getBoundingClientRect().left-plot.getBoundingClientRect().left-plot.clientWidth/2;
  }
}

function fileDialog(file,builtin=false){
  if(!file||pending||state.page!=="home"||!state.pid) return;
  if(foundation)return run(async g=>{
    const {confirmMapping}=await import("./mapping.js");
    const fmt=file.name.split(".").pop();
    if(!["csv","xlsx"].includes(fmt))throw {code:"upload"};
    const {fields}=await api(g,root()+"/studio-inspect/"+fmt,{method:"POST",body:file});
    await sameUser(g);
    confirmMapping(dialog,file,fields,builtin,(name,selected)=>{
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
  if(k==="home" || k==="project"){
    choice=null;
    const next=k==="project"?i:pid, last=k==="home"?data?.doc.id:null;
    app.replaceChildren();
    await workspace(g,next);
    state.last=last;
    return;
  }
  if(k==="analysis"){
    if(localTables)return workspace(g,pid);
    const uid=data?.doc.id||state.last||state.history[0]?.doc.id;
    if(uid) return action(g,"resume",uid);
    return workspace(g,pid);
  }
  if(k==="history"){
    await list(g);
    Object.assign(state,{page:"history",selected:null,preview:null,query:"",filter:"",section:0});
    history.replaceState(null,"",location.pathname);
    return;
  }
  if(k==="resume"){
    const result=await api(g,base()+"/"+i);
    state.full=state.fold=false;
    return replace(result);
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
  if(k==="close"){modal.close();modal.replaceChildren();return;}
  if(k==="reload"){location.reload();return;}
  if(pending&&!["home","logout"].includes(k))return;
  if(modal.open){modal.close();modal.replaceChildren();}
  if(k==="pair"&&foundation){
    return run(async g=>{
      await revisions(g);
      await sameUser(g);
      pairDialog(dialog,state.revisions,selection=>{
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
  if(k==="settings"){
    const g=generation;
    try { await sameUser(g); }
    catch { if(g===generation) changed(); return; }
    if(g!==generation)return;
    dialog(t("Settings","设置"),`<p>${esc(auth.session.user.account)}</p>${languageButton()}
      ${auth.recovery?btn("recovery",t("Recovery code","恢复码")):""}
      <a href="/" class="link">${t("Workspace & retention","工作区与保留区")}</a> ${btn("logout",t("Sign out","退出登录"))}`);
    return;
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
  if(k==="goal"){state.goal=$("goal").value=goals()[Number(i)];$("goal").focus();return;}
  await run(g=>action(g,k,i),true);
  if(["prompt","send","peer"].includes(k)&&!modal.open)$("entry")?.focus({preventScroll:true});
});
document.addEventListener("change",e=>{
  const el=e.target;
  if(el.id==="file")fileDialog(el.files[0]);
  if(el.id==="project")run(g=>action(g,"project",el.value),true);
  if(el.id==="filter"){state.filter=el.value;state.preview=null;results();}
  if(el.id==="month"){
    const f=state.page==="history"?(state.preview||hits().find(d=>d.doc.id===state.selected).doc.logs[0].focus):
      state.tab==="insights"?state.active.doc.logs[0].focus:state.active.doc.focus;
    run(g=>action(g,"cell",el.value+":"+f.r));
  }
});
document.addEventListener("input",e=>{
  if(e.target.id==="entry")state.draft=e.target.value;
  if(e.target.id==="goal")state.goal=e.target.value;
  if(e.target.id==="search"){
    state.query=e.target.value;
    state.preview=null;
    state.section=/\d{2}/.test(state.query)?1:0;
    results();
  }
});
document.addEventListener("keydown",e=>{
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

export function startStudio(client,channel,destination){
  auth=client;
  sessions=channel;
  const uuid="[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}";
  const link=new RegExp("^#("+uuid+")/("+uuid+")/(insights|work|report)$","i").exec(destination);
  const expires=Date.parse(auth.session.expires_at);
  if(!Number.isFinite(expires))throw Error("Missing expiry");
  const timer=setTimeout(()=>changed(true),Math.max(0,expires-Date.now()));
  const projectLink=localTables&&new RegExp("^#"+uuid+"$","i").test(destination)?[destination.slice(1)]:[];
  run(g=>workspace(g,...(link?link.slice(1).map(x=>x.toLowerCase()):projectLink)));
  return watchAccess(auth.session,()=>{
    const {pid,page,revision,history,active}=state;
    const current=page==="lab"?active:null;
    const visible=page==="history"||page==="home"?history:[];
    const sources=current?.doc.refs.map(ref=>ref.id)||[];
    const ids=visible.flatMap(row=>row.doc.refs.map(ref=>ref.id));
    if(page==="goal"&&revision)ids.push(revision.dataset_revision_id);
    if(page==="home")ids.push(...state.revisions.map(r=>r.dataset_revision_id));
    return {project:pid,active:current?.doc.id,sources,
      revisions:[...new Set([...ids,...sources])],sessions:visible.map(row=>row.doc.id)};
  },()=>{clearTimeout(timer);clear(true);});
}
