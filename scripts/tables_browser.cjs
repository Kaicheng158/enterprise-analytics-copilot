// Exercise the disposable Studio using the visible upload and question controls only.
module.exports=async ({send,dom,delay,origin,studio,pwd,folder,listen})=>{
  let external=false,error=false, stage="browser";
  let asks=0, verified=false, journeyPath="", removed=false;
  const accessReads=new Set();
  const boundary={};
  function evidence(){
    return studio.boundaryProbe?{boundary:{...boundary,asks,verified}}:{};
  }
  listen(({method,params})=>{
    if(studio.journey && method==="Network.requestWillBeSent"){
      const u=new URL(params.request.url);
      if(u.origin===origin && u.pathname.endsWith("/ask") && params.request.method==="POST"){
        journeyPath=u.pathname.slice(0,-4);
        asks++;
      }
    }
    if(studio.journey && method==="Page.javascriptDialogOpening" && params.type==="confirm"){
      send("Page.handleJavaScriptDialog",{accept:stage==="delete revision"}).catch(()=>{error=true;});
    }
    if(studio.boundaryProbe && method==="Network.requestWillBeSent"){
      const path=new URL(params.request.url).pathname;
      if(path.endsWith("/ask")&&params.request.method==="POST")asks++;
      if(boundary.covered && path==="/auth-api/my-workspace")accessReads.add(params.requestId);
    }
    if(method==="Network.responseReceived" && accessReads.has(params.requestId)
       && params.response.status===200)verified=true;
    if(method==="Runtime.exceptionThrown"){
      error=true;
      const d=params.exceptionDetails;
      const frames=d.stackTrace?.callFrames||[];
      if(studio.reopen)console.log(JSON.stringify({stage:"js",location:frames.slice(0,3).map(f=>[["app.js","tables.js","views.js"].find(k=>f.url.endsWith("/"+k))||"other",f.lineNumber+1])}));
    }
    if(method==="Network.requestWillBeSent"&&/^https?:/.test(params.request.url)
      && new URL(params.request.url).origin!==origin)external=true;
  });
  for(const key of ["Runtime","Page","Network","DOM"])await send(key+".enable");
  await send("Emulation.setDeviceMetricsOverride",{width:studio.narrow?390:1320,height:870,
    mobile:!!studio.narrow,deviceScaleFactor:1});
  if(studio.narrow)await send("Page.addScriptToEvaluateOnNewDocument",{
    source:`if(location.origin===${JSON.stringify(origin)})localStorage.setItem("analytics-ui-locale-v41","zh-CN")`});
  const el=s=>"document.querySelector("+JSON.stringify(s)+")";
  const visible=s=>el(s)+"?.getBoundingClientRect().width>0";
  const rendered = new Set();
  async function wait(expr,where,seconds=35,read="true",onReady=null){
    stage=where;
    for(let i=0;i<seconds*5;i++){
      if(error||external)throw Error("unsafe");
      // One browser task checks the access barrier and takes the snapshot.
      // Never retry a measured failure or read the report while it is covered.
      const state=await dom(`(()=>{
        if(document.getElementById("access-stopped"))return {denied:true};
        const root=document.documentElement;
        if(root.inert||root.style.visibility==="hidden"||root.style.opacity==="0")
          return {covered:true};
        if(!(${expr}))return null;
        return {value:${onReady?"true":read}};
      })()`);
      if(state?.denied)throw Error("access");
      if(state?.covered){await delay(200);continue;}
      if(state){
        if(!onReady)return state.value;
        await onReady();
        onReady=null;
        continue;
      }
      if(await dom('!!document.querySelector("#rawInfo")&&/未发布|超限|不正确|中断|不允许|不支持|不可用|阻止|缺少|不符|无法|冲突|[Bb]locked|[Ll]imit|[Ff]ailed|[Uu]navailable|not found|[Ii]nvalid|[Cc]onflicting/.test(document.querySelector("#rawInfo").innerText)')){
        // The status area also echoes a successful question. Never treat
        // an error-like word in that exact, verified echo as a server error.
        const echo=await dom('document.querySelector("#rawReport [data-point]")&&document.querySelector("#rawInfo")?.textContent');
        if(!rendered.has(echo))throw Error("guard");
      }
      await delay(200);
    }
    throw Error("timeout");
  }
  async function click(s){
    await wait(visible(s)+"&&!document.body.classList.contains('loading')","button:"+s,35,el(s)+".click()");
  }
  async function enter(s,v){
    await dom(`(()=>{const b=${el(s)};b.value=${JSON.stringify(v)};b.dispatchEvent(new Event("input",{bubbles:true}))})()`);
  }
  try{
    await send("Page.navigate",{url:origin+"/studio/"});
    await wait(visible("#demo-email"),"login");
    await enter("#demo-email","owner@example.com");
    await enter("#demo-password",pwd);
    await click(".auth-pane>.wide");
    await click('[data-action="create"]');
    await enter("#name","Local analysis");
    await click("#save");
    await wait(visible("#rawFile")+"&&!document.body.classList.contains('loading')&&document.querySelector('#project')?.selectedOptions[0]?.textContent==='Local analysis'","picker");
    const tree=await send("DOM.getDocument");
    const {nodeId}=await send("DOM.querySelector",{nodeId:tree.root.nodeId,selector:"#rawFile"});
    await send("DOM.setFileInputFiles",{nodeId,files:[studio.file]});
    const review=visible("#applyCleaning"), imported=visible("#rawAsk");
    if(studio.indexes.length){
      await wait(visible("#readTables")+"||"+review+"||"+imported,"catalog",260);
      if(await dom(visible("#readTables"))){
        if(!await dom(el("#sheetPicker")+".open"))await click("#sheetPicker summary");
        const boxes='#sheetPicker input[type="checkbox"]';
        const count=await dom(`document.querySelectorAll('${boxes}').length`);
        for(let i=0;i<count;i++){
          const selector=boxes+'[value="'+i+'"]';
          if(await dom(el(selector)+".checked")!==studio.indexes.includes(i))await click(selector);
        }
        const picked=await dom(`[...document.querySelectorAll('${boxes}:checked')].map(b=>Number(b.value))`);
        if(JSON.stringify(picked)!==JSON.stringify(studio.indexes))throw Error("wrong sheets");
        await click("#readTables");
      }else if(JSON.stringify(studio.indexes)!=="[0]")throw Error("unexpected automatic selection");
    }
    await wait(imported+"||"+review,"preparation",260);
    if(await dom(review)){
      // Regression fixtures always keep every original record, including repeated rows.
      if(await dom('!!document.querySelector("#excludeIncomplete,#removeCopies:checked")'))throw Error("unexpected exclusion");
      await click("#applyCleaning");
    }
    await wait(imported,"import",260);
    for(const [i,q] of studio.questions.entries()){
      if((studio.selection||studio.scopeChoice)&&i===1){
        const chosen=await dom(`(()=>{
          const s=document.querySelector("[data-resolve]");
          if(!s||s.options.length<2)return false;
          s.selectedIndex=1;
          s.dispatchEvent(new Event("change",{bubbles:true}));
          return document.querySelector("#rawQuestion").value===${JSON.stringify(studio.scopeChoice?"#1 ":"#2 ")}+s.options[1].textContent;
        })()`);
        if(!chosen)throw Error("selection");
      }
      if(studio.scopeChoice&&i===1){
        if(await dom('document.querySelector("#rawQuestion").value')!==q)throw Error("wrong scope");
      }else await enter("#rawQuestion",q);
      await click("#rawAsk");
      if(await dom(visible("#scopeContinue")))await click("#scopeContinue");
      if(studio.refusals?.includes(i)){
        await wait('!document.querySelector("#rawAsk")?.disabled&&!document.querySelector("#rawReport").children.length&&/当前字段|different field/.test(document.querySelector("#rawInfo").textContent)',"refusal");
        console.log(JSON.stringify({question:i,refused:true}));
        continue;
      }
      const answerReady='!document.querySelector("#rawAsk")?.disabled&&document.querySelector("#rawInfo")?.textContent==='+JSON.stringify(q);
      const inject=studio.boundaryProbe && i===0 ? async()=>{
        if(studio.boundaryProbe==="defect"){
          await dom('document.querySelector("#rawReport [data-point] .scale i").style.height="0px"');
        }else{
          // The real access guard covers synchronously, then the browser
          // resumes or goes offline. No credentials or responses are stubbed.
          boundary.covered=await dom(`(()=>{
            document.dispatchEvent(new Event("freeze"));
            const html=document.documentElement;
            if(!html.inert||html.style.visibility!=="hidden"||html.style.opacity!=="0")return -1;
            const count=[...document.querySelectorAll("#rawReport [data-metric]")].filter(p=>
              getComputedStyle(p.querySelector("[data-point]")).visibility==="hidden").length;
            setTimeout(()=>${studio.boundaryProbe==="resume"?'document.dispatchEvent(new Event("resume"))':'window.dispatchEvent(new Event("offline"))'},500);
            return count;
          })()`);
        }
      }:null;
      const result=await wait(answerReady,"answer",35,`(()=>{
        const el=document.querySelector("#rawReport");
        const faults=[];
        const panels=[...el.querySelectorAll("[data-metric]")].map((p,index)=>{
          const invalid=!p.querySelector("h3")?.textContent||!p.querySelector("p")?.textContent;
          const rows=[...p.querySelectorAll("[data-point]")];
          const number=r=>r.children[2].textContent;
          const max=Math.max(.01,...rows.map(r=>Math.abs(Number(number(r)))||0));
          let sample=null;
          const plotted=rows.every(row=>{
            const bar=row.querySelector(".scale"),mark=bar.querySelector("i");
            const a=bar.getBoundingClientRect(),b=mark.getBoundingClientRect(),y=Number(number(row))||0;
            const correct=(number(row)==="—"||Number.isFinite(Number(number(row))))&&
              getComputedStyle(row).visibility==="visible"&&row.getBoundingClientRect().height>0&&
              a.width>0&&b.height>0&&Math.abs(b.width-a.width*Math.abs(y)/max/2)<1&&
              Math.abs((y<0?b.right:b.left)-a.left-a.width/2)<1&&!!row.children[0].textContent;
            if(!correct)sample={visibility:getComputedStyle(row).visibility,rowHeight:row.getBoundingClientRect().height,
              track:a.width,height:b.height,offset:Math.abs((y<0?b.right:b.left)-a.left-a.width/2),
              widthError:Math.abs(b.width-a.width*Math.abs(y)/max/2),number:number(row)==="—"||Number.isFinite(Number(number(row))),
              label:!!row.children[0].textContent,css:getComputedStyle(mark).position};
            return correct;
          });
          const period=["year","quarter","month","future"].includes(p.dataset.by);
          const labels=period?rows.map(r=>r.children[0].textContent):[];
          if(invalid||!plotted||!rows.length||labels.some((x,j)=>j&&labels[j-1]>=x)||!p.querySelector("p:last-of-type")?.textContent){
            faults.push({index,sample,invalid,plotted,rows:rows.length,unit:!!p.querySelector("p:last-of-type")?.textContent});
          }
          return {key:p.dataset.metric+"."+p.dataset.by,marks:rows.length,
            ok:plotted&&rows.length>0&&labels.every((x,j)=>!j||labels[j-1]<x)&&
              !!p.querySelector("h3").textContent&&!!p.querySelector("p").textContent,
            labels:rows.map(r=>r.children[0].textContent),counts:rows.map(r=>Number(r.children[3].textContent)),unit:p.querySelector("p:last-of-type").textContent,heading:p.querySelector("h3").textContent,detail:p.querySelector("strong").textContent,values:rows.map(number)};
        });
        const objectives=[...el.querySelectorAll("article[data-objective]")].map(a=>{
          const subset=s=>[...s.querySelectorAll("[data-metric]")].map(p=>[...el.querySelectorAll("[data-metric]")].indexOf(p));
          const extra=a.querySelector("[data-investigation]");
          return {title:a.querySelector("h2").textContent,indices:subset(a),checks:extra?subset(extra):[],
            gaps:[...a.querySelectorAll("[data-gap]")].map(e=>e.dataset.gap)};
        });
        const sources=[...el.querySelectorAll("details p")].map(p=>({
          index:Number(p.textContent.match(/^#([0-9]+)/)?.[1]),
          fields:Object.fromEntries([...(p.querySelector("br")?.nextSibling?.textContent??"").matchAll(/([a-z_0-9]+) \\[([0-9]+)\\]/g)].map(m=>[m[1],Number(m[2])]))
        }));
        const filters=[...el.querySelectorAll("[data-scope]")].map(e=>e.textContent);
        const widthIssue=document.documentElement.scrollWidth>innerWidth+1;
        const geometry=(widthIssue||faults.length)?{
          faults,viewport:innerWidth,scroll:document.documentElement.scrollWidth,client:document.documentElement.clientWidth,
          reportWidth:el.getBoundingClientRect().width,
          outside:[...document.querySelectorAll("body *")].filter(n=>n.getBoundingClientRect().right>innerWidth+1)
            .slice(0,10).map(n=>[n.tagName,Math.round(n.getBoundingClientRect().right),el.contains(n)])
        }:null;
        return {geometry,filters,sources,objectives,panels,narrative:el.querySelector("p").textContent,rows:parseInt(el.querySelector("small").textContent),width:document.documentElement.scrollWidth<=innerWidth+1};
      })()`,inject);
      if(!result.panels.length||error||external)throw Error("render");
      rendered.add(q);
      console.log(JSON.stringify({question:i,...result,...evidence()}));
    }
    if(studio.slides){
      stage="presentation";
      await send("Browser.setDownloadBehavior",{behavior:"allow",downloadPath:folder});
      await click("#rawDeck");
      const dest=require("node:path").join(folder,"Studio-evidence.pptx");
      for(let i=0;i<100&&!require("node:fs").existsSync(dest);i++)await delay(150);
      if(!require("node:fs").existsSync(dest))throw Error("no export");
    }
    await send("Page.reload",{ignoreCache:true});
    await delay(750);
    await wait(visible("#rawAsk"),"reload");
    if(studio.audit)await wait(visible("#rawReport [data-point]")+"&&"+el("#rawTurns")+".options.length==="+studio.questions.length,"restore");
    if(studio.reopen){
      await wait(visible("#rawReport [data-point]")+"&&"+el("#rawTurns")+".options.length==="+studio.questions.length,"saved");
      await dom('(()=>{const s=document.querySelector("#rawTurns"); s.selectedIndex=0;s.dispatchEvent(new Event("change",{bubbles:true}))})()');
      await wait(visible("#rawReport [data-point]")+"&&"+el("#rawInfo")+".textContent==="+JSON.stringify(studio.questions[0]),"reopen");
    }
    if(studio.journey){
      if(asks!==studio.questions.length||!journeyPath)throw Error("unexpected execution");
      stage="delete revision";
      await dom('document.querySelector("#rawDelete").click()');
      await wait('!document.querySelector("#rawReport")&&document.querySelector("#rawJobs").options.length===0&&/Deleted|已删除/.test(document.querySelector("#rawInfo").textContent)',"cleared");
      removed=true;
    }
    await click('[data-action="settings"]');
    await click('[data-action="logout"]');
    await wait(visible("#demo-email"),"logout");
    if(external||error||await dom('!!document.querySelector("#rawReport")'))throw Error("boundary");
    console.log(JSON.stringify({stage:"done",...(studio.journey?{journeyPath,removed,asks}:{})}));
  }catch(e){
    const closed=await dom('document.querySelector("#rawInfo")?.textContent||""').catch(()=>"");
    const category=["blocked","required","missing","limit","duplicate","invalid","not found","conflict","not recognized","unavailable","interrupted","缺少","超限","不可用","冲突","无法识别","不正确","暂时","阻止"].find(s=>closed.toLowerCase().includes(s));
    if(studio.boundaryProbe)boundary.cleared=await dom('!!document.querySelector("#access-stopped")&&!document.querySelector("#rawReport")').catch(()=>false);
    const reason=["access","guard","timeout","unsafe","selection","wrong scope"].includes(e.message)?e.message:"other";
    console.log(JSON.stringify({stage,reason,...evidence(),echo:studio.questions.includes(closed),category:category||"other",external,error}));
    throw Error("gate");
  }
};
