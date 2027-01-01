// The workbench groups existing, authenticated table revisions. No model calls here.
import {esc,t} from "./views.js";
import {glyph as g} from "./orbit.js";
import {reportMenu,review,hasBrief,briefText} from "./report-reading.js";
import {mountLab} from "./enterprise.js";
import {mountWeekly} from "./weekly.js";
import {label} from "./table-labels.js";
import {openPreview} from "./source-preview.js";
import {studioLinks} from "./shell.js";
import {mountCollection,chartCount,mountVisuals,exportRows} from "./collections.js";

// Never persist filenames, questions or report contents in browser storage.
export function projectMemory(){
  const drafts=new Map(),files=new Map(),parents=new Map();
  return {
    folded:false,revision:"",turn:"",drafts,files,
    parent:id=>parents.get(id)??null,
    save(id,text,parent=null){
      drafts.delete(id);
      parents.delete(id);
      if(text){drafts.set(id,text);parents.set(id,parent);}
    },
    prune(ids){
      for(const key of drafts.keys())if(key&&!ids.includes(key))this.save(key,"");
      for(const key of files.keys())if(!ids.includes(key))files.delete(key);
    }
  };
}
export function csvText(rows,separator=","){
  const cell=value=>{
    let s=String(value??"");
    // Preserve signed numbers. Never evaluate group names or labels as formulas.
    if(!/^-?\d+(?:\.\d+)?$/.test(s)&&/^[\s\u0000-\u001f\ufeff]*[=+\-@＝＋－＠]|^[\t\r\n]/.test(s))s="'"+s;
    return '"'+s.replaceAll('"','""')+'"';
  };
  return "\ufeff"+rows.map(row=>row.map(cell).join(separator)).join("\r\n")+"\r\n";
}
export function resultsFile(rows,fmt){
  if(fmt==="json")return new Blob([JSON.stringify({headers:rows[0],rows:rows.slice(1)})],{type:"application/json"});
  if(!["tsv","csv"].includes(fmt))throw Error("Unsupported format");
  const type=fmt==="tsv"?"text/tab-separated-values":"text/csv";
  return new Blob([csvText(rows,fmt==="tsv"?"\t":",")],{type:type+";charset=utf-8"});
}
function download(blob,fmt){
  const url=URL.createObjectURL(blob);
  const link=document.createElement("a");
  link.href=url;link.download=fmt==="txt"?"Studio-summary.txt":"Studio-results."+fmt;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export function historyEntries(job,history,source){
  const [until,id]=job;
  if(until*1000<=Date.now())return [];
  return history.turns.map(([turn,q],n)=>({id,turn,q,source,until,number:n+1,
    reply:history.reply?.turn===turn&&history.reply.until*1000>Date.now()?history.reply:null})).reverse();
}

const reports=()=>t("Reports","分析报告");
const charts=()=>t("Charts","图表库");
const byId=id=>document.getElementById(id);
const pad=n=>String(n).padStart(2,"0");
const alive=job=>job[0]*1000>Date.now();

export function workbench(box,request,memory){
  const node=sel=>box.querySelector(sel);
  const shelf=byId("projectShelf"),nav=byId("studioNav"),create=byId("newAnalysis");
  const versions=new Map(),answers=new Map(),outdated=new Set();
  let control,current="",view="analyze",from="reports",panel=0,loading=0,reading=0,expiry;
  let answer=null,waiting=false,partial=false;
  const active=()=>box.isConnected&&shelf.isConnected;
  const entries=()=>Array.from(versions.keys()).flatMap(key=>answers.get(key)||[])
    .filter(e=>e.until*1000>Date.now());
  const source=id=>{
    const job=versions.get(id);
    if(!job)return "";
    const title=key=>memory.files.get(key)||versions.get(key)[3].toUpperCase()+" · "+versions.get(key)[2];
    const same=[...versions.keys()].filter(key=>title(key)===title(id));
    return title(id)+(same.length>1?" · "+id.slice(0,8):"");
  };
  const canPreview=!!document.querySelector('meta[name="studio-projects"]');
  let closePreview,weekly,closeLab,latestFile,weeklyUpload;
  const previewButton=()=>`<button id="previewData" type="button" aria-haspopup="dialog" class="border">${g("eye",17)}${t("Preview data","预览数据")}</button>`;
  function preview(id,ready=false,cleaned=false){
    const valid=()=>active()&&!box.hidden&&current===id&&versions.has(id)&&alive(versions.get(id));
    if(!valid())return;
    closePreview?.();
    const picker=node("#sheetPicker");
    const chosen=picker?[...picker.querySelectorAll("input:checked")].map(el=>Number(el.value)):null;
    closePreview=openPreview({id,title:source(id),xlsx:versions.get(id)[3]==="xlsx",request,valid,chosen,ready,cleaned});
  }
  const draftID=()=>memory.drafts.has(current)?current:Array.from(memory.drafts.keys()).at(-1);
  const read=id=>memory.drafts.get(id)||"";
  const select=(id,turn,resume=false)=>{
    if(!active()||waiting||!versions.has(id)||!alive(versions.get(id)))return;
    memory.revision=id;memory.turn=turn;
    leaveShelf();
    control.open(id,turn,resume);
    window.scrollTo(0,0);
  };
  function paint(){
    if(!active())return;
    const list=entries(),known=list.every(e=>e.reply);
    const count=known?list.reduce((n,e)=>n+chartCount(e.reply),0):null;
    const focus=nav.contains(document.activeElement)?document.activeElement.dataset.action:null;
    nav.innerHTML=studioLinks({view:view==="detail"?"reports":view,reports:list.length,
      charts:count,draft:!!memory.drafts.size,folded:memory.folded});
    if(focus)nav.querySelector(`[data-action="${focus}"]`)?.focus({preventScroll:true});
    create.hidden=view==="analyze";
    create.disabled=waiting;
    create.innerHTML=memory.drafts.size?g("edit",16)+t("Resume draft","继续草稿"):g("plus",16)+t("New analysis","新分析");
  }
  function leaveShelf(){
    ++reading;
    shelf.replaceChildren();
    shelf.hidden=true;
    box.hidden=false;
  }
  function clearReportPath(){
    // Keep the original bound slide control alive for the next answer or draft.
    const deck=node("#reportPath #rawDeck");
    if(deck)node(".rawActions")?.append(deck);
    node("#reportPath").replaceChildren();
  }
  function compose(){
    leaveShelf();
    view="analyze";from="reports";panel=0;answer=null;memory.turn=null;
    const text=node("#rawQuestion")?.value;
    if(text)memory.save(current,text,null);
    clearReportPath();
    node("#workbenchHighlights")?.remove();
    node("#sourceEvidence")?.remove();
    node("#rawInfo").textContent="";
    paint();
  }
  function edit(){
    if(waiting)return;
    leaveShelf();
    view="analyze";
    box.classList.add("rawEditing");
    paint();
    node("#rawQuestion")?.focus();
  }
  function analyze(){
    if(!active()||waiting)return;
    const key=draftID()||current;
    if(key&&(key!==current||!node("#rawQuestion")||
       (read(key)&&memory.parent(key)!==(answer?.turn??null))))return select(key,memory.parent(key),true);
    leaveShelf();
    if(answer&&read(current))return edit();
    if(answer){
      // A new analysis must not inherit filters even after the platform limit was reached.
      node("#rawReset").click();
    }else{
      view="analyze";paint();
      node("#rawQuestion")?.focus();
    }
    window.scrollTo(0,0);
  }
  create.onclick=analyze;

  // Read one index per file. Fetch older panels in small batches on demand.
  async function otherFiles(skip){
    const token=++loading;
    partial=false;
    for(const [key,job] of versions){
      if(!active()||token!==loading)break;
      if(key===skip||!alive(job))continue;
      try{
        const s=await request("/"+key);
        if(!active()||token!==loading)break;
        if(s.reason==="basis")outdated.add(key);
        if(s.stage!=="ready")continue;
        const history=await request("/"+key+"/history");
        if(!active()||token!==loading)break;
        answers.set(key,historyEntries(job,history,source(key)));
        paint();
      }catch(err){
        if(!active()||token!==loading)break;
        if(err.status!==404)partial=true;
      }
    }
  }
  let indexing=Promise.resolve();
  function armExpiry(){
    clearTimeout(expiry);
    const deadlines=[...versions.values()].filter(alive).map(job=>job[0]*1000);
    if(!deadlines.length)return;
    expiry=setTimeout(()=>{
      if(!active())return;
      for(const [key,job] of versions)if(!alive(job)){
        if(current===key){latestFile=null;closeLab?.();}
        answers.delete(key);versions.delete(key);outdated.delete(key);
      }
      memory.prune([...versions.keys()]);
      if(!shelf.hidden){
        if(entries().length)browse(view);
        else{leaveShelf(); view="analyze";}
      }
      paint();armExpiry();
    },Math.max(0,Math.min(...deadlines)-Date.now()));
  }

  async function browse(target){
    if(!active()||waiting)return;
    const token=++reading;
    const valid=()=>active()&&token===reading;
    view=target;memory.folded=false;
    box.hidden=true;shelf.hidden=false;
    shelf.innerHTML=`<p role="status">${t("Reading saved results…","正在读取已保存的结果…")}</p>`;
    paint();
    window.scrollTo(0,0);
    await indexing;
    if(!valid())return;
    // Re-check visibility before showing any questions from another revision.
    let jobs;
    try{({jobs}=await request(""));}
    catch{
      if(valid())shelf.textContent=t("Unable to verify access. Reopen the project.","无法确认访问权限，请重新打开项目。");
      return;
    }
    if(!valid())return;
    const allowed=jobs.filter(alive).map(job=>job[1]);
    if([...versions.keys()].some(k=>!allowed.includes(k))||allowed.some(k=>!versions.has(k))){
      // A different tab changed the file set. Discard the entire previous scope.
      location.reload();return;
    }
    const list=entries();
    let end=0;
    async function previews(batch){
      for(const e of batch){
        if(!valid())return;
        if(e.reply)continue;
        try{
          const {reply}=await request("/"+e.id+"/history?turn="+encodeURIComponent(e.turn));
          if(!valid())return;
          if(reply?.turn===e.turn&&reply.until*1000>Date.now())e.reply=reply;
          else partial=true;
        }catch(err){
          if(!valid())return;
          if([403,404,409].includes(err.status)){location.reload();return;}
          partial=true;
        }
      }
    }
    async function more(){
      if(!valid())return;
      const batch=list.slice(end,end+12);
      const footer=shelf.querySelector(".shelfMore");
      if(footer)footer.disabled=true;
      await previews(batch);
      end+=batch.length;
      draw(list.slice(0,end));
    }
    function draw(items){
      if(!valid())return;
      paint();
      shelf.innerHTML=`<div class="shelfBody"></div>`;
      const host=shelf.firstElementChild;
      mountCollection(host,target,items.filter(e=>e.until*1000>Date.now()),(entry,index=0)=>{
        from=target;panel=index;select(entry.id,entry.turn);
      });
      if(outdated.size)shelf.insertAdjacentHTML("beforeend",`<p role="status">${esc(label("basis"))}</p>`);
      if(partial)shelf.insertAdjacentHTML("beforeend",`<p role="status">${t("Some saved results could not be loaded. Reopen the project to refresh.","部分结果未能读取，请重新打开项目刷新。")}</p>`);
      if(target==="charts"&&end<list.length){
        shelf.insertAdjacentHTML("beforeend",`<button class="shelfMore border">${t("Load more reports","加载更多报告")} · ${end} / ${list.length}</button>`);
        shelf.lastElementChild.onclick=more;
      }
    }
    // Fetch a bounded number of previews while keeping the full list searchable.
    if(target==="charts")await more();
    else {await previews(list.slice(0,6));draw(list);}
  }

  function showAnswer(id,q,r){
    if(!active()||id!==current||!versions.has(id)||!alive(versions.get(id)))return;
    const items=answers.get(id)||[];
    let item=items.find(e=>e.turn===r.turn);
    if(!item){
      item={id,q,turn:r.turn,source:source(id),until:r.until,number:items.length+1};
      items.unshift(item);answers.set(id,items);
      from="reports";panel=0;
    }
    item.reply=r;answer=item;
    if(entries().length===1)memory.folded=false;
    memory.turn=r.turn;
    view="detail";
    const path=node("#reportPath"),deck=node("#rawDeck");
    path.innerHTML=`<div class="row"><button class="link" data-action="${from}">${g("left",15)}${from==="charts"?charts():reports()}</button>
      <span>/</span><small>${t("Report","报告")} ${pad(item.number)}</small></div>
      ${reportMenu(exportRows(r).length>0,hasBrief(r),r)}`;
    const menu=node("#reportDownloads"),trigger=menu.querySelector("summary");
    deck.textContent=t("PowerPoint · PPTX","演示文稿 · PPTX");
    menu.querySelector("[data-slides]").append(deck);
    const dismiss=()=>{menu.open=false;trigger.focus({preventScroll:true});};
    menu.onkeydown=e=>{
      if(e.key==="Escape"&&menu.open){e.preventDefault();dismiss();}
    };
    // Keep focus inside the disclosure on browsers where a mouse click
    // doesn't focus a button until after the summary loses focus.
    menu.onmousedown=e=>{if(e.target.closest(".reportChoices"))e.preventDefault();};
    menu.onfocusout=e=>{
      if(!menu.contains(e.relatedTarget))menu.open=false;
    };
    menu.onclick=async e=>{
      const button=e.target.closest("button");
      if(!button||!active()||!menu.open)return;
      dismiss();
      const fmt=button.dataset.format;
      if(!fmt||button.disabled)return;
      button.disabled=true;
      try{
        // Reauthorize this exact signed answer, including after navigation.
        const snapshot=await request("/"+id+"/history?turn="+encodeURIComponent(r.turn));
        const {reply}=snapshot;
        if(!active()||answer!==item||!button.isConnected||box.hidden)return;
        if(reply?.turn!==r.turn||Date.now()>=reply.until*1000)throw Error("Expired");
        const file=fmt==="txt"?new Blob([briefText(snapshot,r.turn)],{type:"text/plain;charset=utf-8"}):
          resultsFile(exportRows(reply),fmt);
        download(file,fmt);
      }catch{
        if(active()&&answer===item&&button.isConnected)location.reload();
      }finally{button.disabled=false;}
    };
    const host=node("#workbenchHighlights");
    mountVisuals(host,r,panel,q);
    panel=0;
    const basis=esc(r.rows==null?node("#rawReady").textContent:r.rows+t(" rows"," 行"));
    const evidence=node("#sourceEvidence"),notes=evidence.querySelector(".reportNotes");
    const warning=review(r);
    const checkLink=notes&&warning?`<button type="button" class="link reviewJump" aria-controls="sourceEvidence">
      ${warning}${g("right",14)}</button>`:warning;
    host.insertAdjacentHTML("beforeend",`<div class="workTools">
      <button class="link" type="button" id="showSource" aria-controls="sourceEvidence" aria-expanded="false">
        ${g("layers",15)}${t("View evidence","查看依据")} · ${basis}${g("down",14)}</button>
      ${checkLink}</div>`);
    const button=host.querySelector("#showSource"),jump=host.querySelector(".reviewJump");
    if(jump)jump.onclick=()=>{
      evidence.hidden=false;
      button.setAttribute("aria-expanded","true");
      notes.open=true;
      notes.querySelector("summary").focus({preventScroll:true});
      notes.scrollIntoView({block:"nearest"});
    };
    button.onclick=()=>{
      evidence.hidden=!evidence.hidden;
      button.setAttribute("aria-expanded",String(!evidence.hidden));
      if(!evidence.hidden&&button.getBoundingClientRect().bottom>window.innerHeight-180){
        button.scrollIntoView({block:"start"});
      }
    };
    // Put follow-up controls after the result in keyboard reading order too.
    node("#rawReport").after(node(".rawActions"),node("#rawForm"));
    node("#reuseQuestion")?.remove();
    node("#rawFollow").insertAdjacentHTML("beforebegin",`<button type="button" class="link" id="reuseQuestion">${g("edit",16)}${t("Edit this question","编辑此问题")}</button>`);
    node("#reuseQuestion").onclick=()=>{
      if(waiting)return;
      const field=node("#rawQuestion");
      if(read(id).trim()&&read(id)!==q&&!confirm(t("Replace your current draft with this question?","用这个问题替换已有草稿？")))return;
      // Local questions can include a cell value. Never preload those in paid mode.
      const mode=node("#rawMode");
      if(mode&&r.planning?.provider!=="deepseek"){mode.value="local";mode.onchange();}
      node("#rawReset").click();
      field.value=q;field.oninput();field.focus();
    };
    paint();
  }
  function sourceBar(id,s){
    const strip=node("#sourceStrip"),n=s.selected?.length;
    const info=[n?t(n+(n===1?" sheet":" sheets"),n+" 张工作表"):"",s.rows+t(" rows"," 行")].filter(Boolean);
    const excluded=(s.excluded||[]).reduce((n,k)=>n+(s.quality?.[k]||0),0);
    if(excluded)info.push(esc(t(`${excluded} excluded · rankings cover retained rows only`,`已排除 ${excluded} 行 · 排名仅基于保留行`)));
    const issues=s.quality?.missingRows||s.quality?.duplicates||Object.values(s.issues||{}).some(Number);
    strip.innerHTML=`<button id="fileSwitch" aria-controls="dataPanel" aria-expanded="false">
      <span class="fileTile">${g("table",21)}</span><span><b>${esc(source(id))}</b><small>${info.join(" · ")}</small></span>${g("down",15)}</button>
      <div class="row wrap">${s.quality?`<button id="checkSource" class="${issues?"review":"pass"}">
      ${g(issues?"checks":"check",17)}${issues?t("Review checks","查看检查"):t("Checks passed","检查通过")}${g("right",15)}</button>`:""}
      ${canPreview?previewButton():`<button id="showFileSource" class="border">${g("eye",17)}${t("View source","查看来源")}</button>`}</div>`;
    const area=node(".rawSource");
    area.id="dataPanel";
    node("#fileSwitch").onclick=()=>toggleSource("files");
    if(node("#checkSource"))node("#checkSource").onclick=()=>toggleSource("checks");
    if(canPreview){
      const ready=s.stage==="ready"&&!!s.quality;
      node("#previewData").onclick=()=>preview(id,ready);
      const rows=node(".qualitySummary .usedRows");
      if(ready&&rows){
        rows.insertAdjacentHTML("beforeend",`<button id="viewCleaned" type="button" class="link" aria-haspopup="dialog">
          ${g("table",15)}${t("View cleaned data","查看清洗后数据")}</button>`);
        node("#viewCleaned").onclick=()=>preview(id,true,true);
      }
    }else node("#showFileSource").onclick=()=>toggleSource("source");
  }
  function toggleSource(k){
    const open=box.dataset.source!==k;
    box.dataset.source=open?k:"";
    node("#fileSwitch").setAttribute("aria-expanded",String(open));
    node("#showFileSource")?.setAttribute("aria-expanded",String(open&&k==="source"));
    const checks=node(".qualitySummary");
    if(checks)checks.open=open&&k!=="files";
  }

  return {
    bind(c){
      control=c;box.classList.add("workbench");
      if(canPreview){
        const available=()=>active()&&!box.hidden&&view==="analyze"&&!waiting;
        weekly=mountWeekly(box,request,available);
        closeLab=mountLab(box,request,available,()=>{
          const id=current;
          if(!id||!versions.has(id)||!alive(versions.get(id)))return null;
          const weeklyFile=latestFile?.id===id?latestFile.file:null;
          return {id,title:source(id),weekly:weeklyFile?()=>{
            if(available()&&id===current&&versions.has(id)&&alive(versions.get(id)))weekly.openFile(weeklyFile);
          }:null};
        },weekly,control);
      }
    },
    go(key){
      if(key!=="foldStudio"){closeLab?.();weekly?.reset();}
      if(key==="foldStudio"){
        const parent=nav.querySelector(".studioParent");
        if(parent){
          memory.folded=!memory.folded;
          parent.setAttribute("aria-expanded",String(!memory.folded));
          byId("studioViews").hidden=memory.folded;
        }
      }else if(key==="analyze")analyze();
      else browse(key);
    },
    read,source,edit,compose,answer:showAnswer,parent:memory.parent,
    save(id,draft,parent){
      if(!active())return;
      memory.save(id,draft,parent);
      const mark=nav.querySelector(".draftDot");
      if(mark)mark.hidden=!memory.drafts.size;
      if(!create.hidden)create.innerHTML=memory.drafts.size?g("edit",16)+t("Resume draft","继续草稿"):g("plus",16)+t("New analysis","新分析");
    },
    busyNow:()=>waiting,
    busy(flag){
      if(flag){closeLab?.();weekly?.reset();}
      weekly?.busy(flag);
      waiting=flag;create.disabled=flag;
      byId("project").disabled=flag;
      if(node("#rawQuestion"))node("#rawQuestion").readOnly=flag;
      for(const e of box.querySelectorAll("#rawJobs,#rawFile,#rawDelete,#rawReset,#reuseQuestion"))e.disabled=flag;
    },
    upload(id,name,file,fromWeekly){
      weeklyUpload=fromWeekly?id:null;
      latestFile=file&&file.size<=2*1024**2?{id,file}:null;
      memory.files.set(id,name);
      if(!current)memory.save("","");
      current=id;
    },
    list({jobs,ids},id){
      if(latestFile&&!ids.includes(latestFile.id))latestFile=null;
      memory.prune(ids);
      versions.clear();answers.clear();outdated.clear();
      for(const job of jobs)if(alive(job))versions.set(job[1],job);
      current=id;
      indexing=otherFiles(id);
      armExpiry();paint();
    },
    reset(){
      closeLab?.();weekly?.reset();
      closePreview?.();closePreview=null;
      node("#previewData")?.remove();
      if(waiting)this.busy(false);
      node("#sourceStrip").replaceChildren();
      node("#reportPath").replaceChildren();
      node("#sourceEvidence")?.remove();
      box.dataset.source="";box.classList.remove("imported");
      view="analyze";answer=null;
      paint();
    },
    status(id,s){
      current=id;
      // A stock ledger may fail the free-analysis schema and still be a
      // valid raw revision. Weekly analysis checks it independently.
      if(weeklyUpload){
        if(id!==weeklyUpload)weeklyUpload=null;
        else if(s.stage==="uploading")weekly?.importProgress(true);
        else if(["choose","review","ready","failed"].includes(s.stage)){
          weeklyUpload=null;
          weekly?.importProgress(false);
          node("#modeWeekly")?.click();
          node("#wkCheck")?.focus();
        }
      }
      if(s.reason==="basis")outdated.add(id);
      if(s.stage==="failed"){
        node(".rawTitle h1").textContent=t("Import incomplete","导入未完成");
        node(".rawTitle p").textContent=t("Check the import details below. You can still edit your question.","请查看下方导入提示。你仍可以编辑分析问题。");
      }else if(s.stage==="choose"||s.stage==="review"){
        if(canPreview){
          node("#rawJobs").insertAdjacentHTML("afterend",previewButton());
          node("#previewData").onclick=()=>preview(id);
        }
        node(".rawTitle h1").textContent=s.stage==="choose"?t("Choose sheets to import","确认导入工作表"):t("Review your data","核对数据");
        node(".rawTitle p").textContent=t("You can draft a question while preparing your data.","准备数据时，也可以先写下问题。");
      }else if(s.stage!=="ready"){
        node(".rawTitle h1").textContent=t("Preparing your data","正在准备数据");
        node(".rawTitle p").textContent=t("You can draft a question while the file is processed.","处理文件时，可以先写下分析问题。");
      }
    },
    ready(id,s,h){
      current=id;memory.revision=id;
      const job=versions.get(id);
      if(job)answers.set(id,historyEntries(job,h,source(id)));
      box.classList.add("imported");
      sourceBar(id,s);
      node(".rawTitle h1").textContent=t("What would you like to learn?","你想了解什么？");
      node(".rawTitle p").textContent=t("Write your question and choose how to run the analysis.","输入问题并选择分析方式。");
      paint();
    },
    blank(empty){
      current="";memory.revision="";memory.turn="";
      node(".rawTitle h1").textContent=empty?t("Add your data","添加数据"):t("Choose a file","选择文件");
      node(".rawTitle p").textContent=t("Review data checks and ask your first question here after import.","导入后可在这里查看自动检查结果并提出第一个问题。");
      paint();
    },
    recovery(){
      if(weeklyUpload){weeklyUpload=null;weekly?.reset();}
    },
    failed(error){
      weeklyUpload=null;
      memory.turn="";
      if([403,404,409].includes(error.status)){
        answers.delete(current);memory.save(current,"");paint();
      }
    },
    expired(){weeklyUpload=null;latestFile=null;closeLab?.();answers.delete(current);memory.save(current,"");memory.files.delete(current);memory.turn="";memory.revision="";paint();},
    dispose(){latestFile=null;closeLab?.();control?.dispose?.();weekly?.dispose();closePreview?.();closePreview=null;++loading;++reading;clearTimeout(expiry);}
  };
}
