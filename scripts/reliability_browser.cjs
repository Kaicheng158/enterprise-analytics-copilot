// EN-02 runs on the fresh test profile only. Never send business writes.
module.exports=async ({send,dom,delay,origin,studio,pwd,listen,input})=>{
  const {page,pid,revision,parent,child,uid,hashes,baseline}=studio;
  const d=page==="studio", q=JSON.stringify;
  let writes=0, unsafe=false, paused, reads=0;
  listen(({method,params})=>{
    if(method==="Runtime.exceptionThrown")unsafe=true;
    if(method==="Fetch.requestPaused")paused=params.requestId;
    if(method!=="Network.requestWillBeSent" || !/^https?:/.test(params.request.url))return;
    const url=new URL(params.request.url);
    if(url.origin!==origin)unsafe=true;
    if(url.pathname.startsWith("/product-api/")){
      if(params.request.method!=="GET")writes++;
      else reads++;
    }
  });
  const check=(ok,label)=>{if(!ok)throw Error(label);};
  const until=async(test,label,max=20000)=>{
    const start=performance.now();
    while(performance.now()-start<max){
      if(await test())return;
      await delay(55);
    }
    throw Error(label);
  };
  const wait=(s,k,max)=>until(()=>dom(s).catch(()=>false),k,max);
  const el=s=>"document.querySelector("+q(s)+")";
  const click=async s=>{
    await wait('!document.body.classList.contains("loading") && '+el(s)+"?.offsetWidth && !"+el(s)+".disabled","button");
    await dom(el(s)+".click()");
  };
  const pick=async(s,v)=>{
    const field=el(s);
    await wait(field+"?.querySelector("+q('option[value="'+v+'"]')+") && !"+field+".disabled","option");
    await dom(field+".value="+q(v)+";"+field+".dispatchEvent(new Event('change'))");
  };
  const inputLine=async expected=>check((await input.next()).value===expected,"signal");
  const frame=async(step,more={})=>{
    check(!unsafe && writes===0,"unsafe");
    console.log(q({step,...more}));
    await inputLine("next");
  };
  const report=d?"article":"#region-answer";
  const visible=el(report)+"?.checkVisibility({visibilityProperty:true,opacityProperty:true})";
  const clean='!document.querySelector("article:not(#report),#report:not([hidden]),#report[data-task],#amounts tr,#proof:not(:empty),#finding:not(:empty),#source:not(:empty),#preview-result table,#region-answer[data-task],dialog[open] code") && !'+
    q([...hashes,"岭南","西北"]) + '.some(x=>document.body.textContent.includes(x))';
  const blocked=el("#access-stopped")+" && "+clean;
  const ready=async()=>{
    if(d){
      await wait(visible+' && document.querySelector("article").innerText.includes("715.00")',"report");
    }else{
      await wait(el("#region-answer")+"?.dataset.task==="+q(child),"child");
      check(await dom(el("#report")+".dataset.task==="+q(parent)+" && "+
        el("#preview-result table")+".dataset.revision==="+q(revision)),"version");
      const text=await dom(el("#region-proof")+".textContent");
      check([revision,parent,child,...hashes].every(v=>text.includes(v)),"evidence");
    }
  };
  for(const name of ["Network","Page","Runtime"])await send(name+".enable");
  await send("Page.navigate",{url:origin+(d?"/studio/#"+pid+"/"+uid+"/report":"/#login")});
  await wait(el("#demo-email")+"?.offsetWidth","login");
  await dom(el("#demo-email")+'.value="owner@example.com";'+el("#demo-password")+".value="+q(pwd));
  await click(".auth-pane>.wide");
  if(!d){
    await click("#open-datasets");
    await pick("#project-picker",pid);
    await pick("#revision-picker",revision);
    await click("#analyze-version");
  }
  await ready();
  if(d){
    await click('[data-action="tab"][data-i="work"]');
    await wait(el("#entry")+"?.offsetWidth","entry");
    await click('[data-action="proof"]');
    await wait(el("dialog code")+"?.textContent","proof");
    const text=await dom(el("dialog code")+".textContent");
    check([revision,...hashes].every(v=>text.includes(v)),"evidence");
    await click('[data-action="close"]');
    await click('[data-action="tab"][data-i="report"]');
    await ready();
  }
  await frame(1);
  if(!baseline){
    await send("Fetch.enable",{patterns:[{urlPattern:origin+"/auth-api/my-workspace",requestStage:"Response"}]});
    const wake=performance.now();
    const elapsed=()=>Math.ceil(performance.now()-wake);
    const diagnostics={};
    let stage="dispatch";
    try{
      await dom('document.dispatchEvent(new Event("resume"))');
      stage="intercept";
      await until(()=>paused,"no_probe",2500);
      diagnostics.paused_ms=elapsed();
      stage="mask";
      check(await dom("!"+visible+" && document.documentElement.inert"),"visible");
      if(studio.control){
        stage="deadline";
        await wait(blocked,"clear",7000);
        diagnostics.clear_ms=elapsed();
        check(diagnostics.clear_ms>=4000 && diagnostics.clear_ms<=5000,"deadline");
        // Disabling interception releases a pending response unless the page already aborted it.
        await send("Fetch.disable");
        await delay(350);
        check(await dom(blocked),"late");
        return await frame(2,{diagnostics,writes});
      }
      stage="release";
      await send("Fetch.continueRequest",{requestId:paused});
      await send("Fetch.disable");
      diagnostics.released_ms=elapsed();
      stage="wake";
      await wait(visible+" && !document.documentElement.inert","wake",7000);
      await frame(2,{wake_ms:elapsed(),diagnostics});
    }catch(error){
      diagnostics.failed_ms=elapsed();
      diagnostics.stage=stage;
      diagnostics.unsafe=unsafe;
      diagnostics.view=await dom("("+blocked+")?'stopped':document.documentElement.inert?'masked':("+visible+")?'visible':'missing'").catch(()=>"unknown");
      console.log(q({step:0,diagnostics}));
      throw error;
    }
    const network=offline=>send("Network.emulateNetworkConditions",{offline,latency:0,
      downloadThroughput:-1,uploadThroughput:-1});
    const start=performance.now();
    await network(true);
    await wait(blocked,"offline",1000);
    const offline_ms=Math.ceil(performance.now()-start);
    await network(false);
    await delay(200);
    check(await dom(blocked),"unsafe_restore");
    const mark=reads, retry=performance.now();
    await click("#access-retry");
    await ready();
    check(reads>mark,"cached");
    await frame(3,{offline_ms,reopen_ms:Math.ceil(performance.now()-retry)});
  }
  console.log(q({step:4}));
  await inputLine("measure");
  try{await wait(clean,"idle",11600);}catch{ /* Sample content independently below. */ }
  const cleared=!!await dom(clean), stillVisible=!!await dom(visible);
  console.log(q({cleared,stillVisible}));
  await inputLine("next");
  if(baseline)return;
  const stamp=await dom("performance.timeOrigin");
  await send("Page.reload",{ignoreCache:true});
  await wait("performance.timeOrigin!=="+stamp+" && "+el(d?"#file":"#project-picker")+" && !"+
             el(d?"#file":"#project-picker")+".disabled","reload");
  await delay(750);
  check(await dom(clean),"stale");
  await frame(5);
  await frame(6,{writes,reads});
};
