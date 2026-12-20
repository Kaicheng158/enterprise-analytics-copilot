// Offline synthetic monthly brief gate. Only the spawned headless test browser is controlled.
const {spawn}=require('node:child_process'),path=require('node:path');
const input=require("node:readline").createInterface({input:process.stdin})[Symbol.asyncIterator]();
const scenario=process.argv[3];
const folder=process.argv[2], origin=scenario==="local-persistent"?"http://127.0.0.1:8846":["persistent","reliability","studio-f1","local-tables","auth-line"].includes(scenario)?"http://127.0.0.1:8836":["studio","studio-auth"].includes(scenario)?"http://127.0.0.1:8816":["regions","workspace","navigation","history","views","retention","recheck"].includes(scenario)
  ? "http://127.0.0.1:8796" : scenario==="isolated" ? "http://127.0.0.1:8797" : "http://127.0.0.1:8775";
const chrome=spawn(process.env.EAC_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
 '--headless=new','--disable-background-networking','--disable-component-update','--disable-default-apps','--disable-sync','--no-first-run','--no-default-browser-check','--disable-extensions','--no-proxy-server',
 '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--user-data-dir='+path.join(folder,'fresh'), '--remote-debugging-pipe','about:blank'
],{stdio:['ignore','ignore','ignore','pipe','pipe']});
let listener=()=>{};
let id=0,stash='',pending=new Map(),sid;
chrome.stdio[4].setEncoding('utf8');
chrome.stdio[4].on('data',buf=>{stash+=buf;
 while(stash.includes('\0')){
 const n=stash.indexOf('\0'),msg=JSON.parse(stash.slice(0,n));stash=stash.slice(n+1);
 if(msg.method)listener(msg);
 if(pending.has(msg.id)){pending.get(msg.id)(msg);pending.delete(msg.id);}
 }});
function send(method,params={},sessionId=sid){
 const i=++id;const p=new Promise(r=>pending.set(i,r));
 chrome.stdio[3].write(JSON.stringify({id:i,method,params,sessionId})+'\0');
 return p.then(m=>{if(m.error)throw Error(method+' '+m.error.code);return m.result})
}
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function dom(expression){
 const m=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
 if(m.exceptionDetails)throw Error("test DOM");
 return m.result.value
}
async function wait(test,label){
 for(let i=0;i<560;i++){if(await dom(test).catch(()=>false))return;await delay(100)}
 throw Error("timeout "+label)
}
let stage='driver';
async function run(){
 const {pwd,question,file,missing,narrow,locale,history,views,retention,studio}=JSON.parse((await input.next()).value);
 const {targetId}=await send('Target.createTarget',{url:'about:blank'});
 sid=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId;
 if(["local-tables","local-persistent"].includes(scenario)){
   stage="local_tables";
   return require("./tables_browser.cjs")({send,dom,delay,origin,studio,pwd,folder,listen:fn=>{listener=fn}});
 }
 if(scenario==="reliability"){
   return require("./reliability_browser.cjs")({send,dom,delay,origin,studio,pwd,input,listen:fn=>{listener=fn}});
 }
 if(scenario==="persistent"){
   stage="persistent";
   return require("./studio_restart_browser.cjs")({send,dom,wait,origin,pwd,studio,listen:fn=>{listener=fn}});
 }
 if(["studio-auth","auth-line"].includes(scenario)){
   stage="studio_auth";
   if(scenario==="auth-line"&&studio.recovery){
     return require("./recovery_browser.cjs")({send,dom,wait,delay,origin,pwd,studio,listen:fn=>{listener=fn}});
   }
   return require("./studio_auth_browser.cjs")({send,dom,wait,delay,origin,pwd,studio,input,listen:fn=>{listener=fn}});
 }
 if(["studio","studio-f1"].includes(scenario)){
   stage="studio";
   return require("./studio_browser.cjs")({send,dom,wait,delay,origin,pwd,studio,listen:fn=>{listener=fn}});
 }
 if(scenario==="recheck"){
   stage="recheck";
   return require("./retention_recheck_browser.cjs")({
     send,delay,input,origin,pwd,caseData:retention,listen:fn=>{listener=fn},first:sid
   });
 }
 if(scenario==="retention"){
   stage="retention";
   return require("./retention_browser.cjs")({send,dom,wait,delay,origin,pwd,retention,listen:fn=>{listener=fn}});
 }
 if(scenario==="views"){
   stage="views";
   return require("./views_browser.cjs")({send,dom,wait,delay,input,origin,pwd,views,listen:fn=>{listener=fn}});
 }
 if(scenario==="history"){
   stage="history";
   return require("./history_browser.cjs")({send,dom,wait,delay,input,origin,pwd,history,listen:fn=>{listener=fn}});
 }
 if(scenario==="navigation"){
   stage="navigation";
   return require("./navigation_browser.cjs")({send,dom,wait,delay,folder,origin,pwd,file,narrow,locale,listen:fn=>{listener=fn}});
 }
 if(scenario==="regions"){
   stage="regions";
   return require("./regions_browser.cjs")({send,dom,wait,delay,folder,origin,pwd,file,question,missing,listen:fn=>{listener=fn}});
 }
 if(scenario==="workspace"){
   stage="workspace";
   return require("./workspace_browser.cjs")({send,dom,wait,delay,input,folder,origin,pwd,file,listen:fn=>{listener=fn}});
 }
 stage="login";
 await send("Page.navigate",{url:origin+"/#login"});
 await wait('document.querySelector("#demo-password")?.autocomplete==="current-password"',"local-login")
 await delay(300)
 await dom('document.querySelector("#demo-email").value="owner@example.com";document.querySelector("#demo-password").value='+JSON.stringify(pwd)+';document.querySelector(".auth-pane .wide").click()')
 await wait('location.hash==="#overview"',"login");
 stage="project";
 await send("Page.navigate",{url:origin+"/dataset-upload/"})
 await wait('document.querySelector("#create-project") && performance.getEntriesByType("resource").some(e=>e.name.endsWith("/product-api/config"))',"harness")
 await wait('document.querySelector("#create-project")?.disabled===false',"projects ready")
 await dom('document.querySelector("#create-project").click()')
 await wait('document.querySelector("#project-result").textContent.includes("project_id")',"project")
 stage='upload';
 const {root}=await send('DOM.getDocument');
 const {nodeId}=await send('DOM.querySelector',{nodeId:root.nodeId,selector:'#dataset-file'});
 await send('DOM.setFileInputFiles',{files:[path.join(folder,file)],nodeId})
 await dom('document.querySelector("#upload-dataset").click()')
 await wait('document.querySelector("#upload-result").textContent.length>0',"upload")
 const revision=await dom('JSON.parse(document.querySelector("#upload-result").textContent)')
 const ready=revision.state==="ready" && await dom('!!document.querySelector("#ask").offsetWidth')
 if(!ready){stage=revision.state==="ready"?"form_hidden":"not_ready";throw Error(stage)}
 stage="answer";
 await dom('document.querySelector("#question").value='+JSON.stringify(question)+';document.querySelector("#submit-brief").click()')
 const done='["completed","unsupported","confirm","error","failed","needs_reconciliation"].includes(document.querySelector("#brief-status")?.dataset.state)'
 const status=()=>dom('document.querySelector("#brief-status").dataset.state')
 await wait(done,"answer")
 let limited=false,confirmations=0
 if(await status()==="confirm"){
   stage="confirm";
   limited=await dom('document.querySelector("#brief-status").innerText.includes("全期未覆盖") && !!document.querySelector("#choice").offsetWidth')
   console.log(JSON.stringify({check:true}))
   if((await input.next()).value!=="continue")throw Error("observer")
   if(scenario==="cancel"){
     await dom('document.querySelector("#cancel").click()')
   } else {
     confirmations++
     await dom('document.querySelector("#accept").click()')
     await wait(done,"confirm")
   }
 }
 async function read(){
   return dom(`(()=>{
     const el=id=>document.getElementById(id), text=id=>el(id).innerText, report=el("report");
     if(!report.offsetWidth)return {visible:[]};
     const rows=[...el("amounts").rows],cell=(i,j)=>rows[i].cells[j].innerText,
       field=name=>report.querySelector('[data-field="'+name+'"]').innerText;
     return {visible:[cell(0,0),cell(1,0),cell(0,1),cell(1,1),field("delta"),field("direction"),field("rate"),text("currency")],
       task:report.dataset.task, scope:text("coverage").includes("全期未覆盖"),
       source:text("source"),proof:el("proof").textContent,
       rows:[cell(0,2),cell(1,2)]};
   })()`)
 }
 const counts=()=>dom(`(()=>{
    const a=performance.getEntriesByType('resource').map(e=>new URL(e.name).pathname);
    return {posts:a.filter(p=>p.endsWith('/briefs')).length,
      polls:a.filter(p=>/briefs\\/[0-9a-f-]+$/.test(p)).length,
      resumes:a.filter(p=>p.endsWith('/resume')).length};
 })()`)
 const observation=await read(), calls=await counts()
 const result={...observation,...calls,ready,limited,confirmations,status:await status(),
   submitted:calls.posts-confirmations, reason:await dom('document.querySelector("#brief-status").dataset.reason'),
   revision:revision.dataset_revision_id, message:await dom('document.querySelector("#brief-status").innerText.length>0')}
 if(result.status==="completed"){
   result.version=observation.source.includes(revision.original_filename+" · 修订 "+revision.revision_number)
      && observation.proof.includes(revision.dataset_revision_id) && observation.proof.includes(revision.normalized_sha256)
   stage="reopen";
   const previous=await dom("performance.timeOrigin")
   await send('Page.reload',{ignoreCache:true})
   await wait("performance.timeOrigin!=="+previous+" && "+done,"reopen")
   result.reopened=JSON.stringify(observation)===JSON.stringify(await read())
   const again=await counts()
   result.reloadPolls=again.polls
   result.resumes+=again.resumes
 }
 console.log(JSON.stringify(result))
}
let watchdog=setTimeout(()=>{
  console.log(JSON.stringify({failure:"watchdog"}));
  // Preserve the failure while allowing the disposable Chrome profile to close.
  chrome.once("close",()=>process.exit(1));
  if (!chrome.kill()) process.exit(1);
  setTimeout(()=>process.exit(1),3000).unref();
},["local-tables","local-persistent"].includes(scenario)?480000:scenario==="reliability"?235000:["studio-auth","auth-line"].includes(scenario)?289000:["studio","studio-f1"].includes(scenario)?340000:scenario==="recheck"?270000:["history","views","retention"].includes(scenario)?239000:scenario==="navigation"?179000:119000);
run().catch(error=>{
 if(["reliability","workspace","regions","navigation","views","retention","recheck"].includes(scenario) && /^(timeout )?[a-z_]{2,32}$/.test(error.message))console.error(error.message);
 console.log(JSON.stringify({failure:stage}));process.exitCode=1})
 .finally(()=>{clearTimeout(watchdog);chrome.kill();process.stdin.destroy()})
