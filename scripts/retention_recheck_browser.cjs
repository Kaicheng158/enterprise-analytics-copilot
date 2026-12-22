// L2 uses a second real target in the same fresh browser context.
module.exports = async function review({send,delay,input,origin,pwd,caseData,listen,first}) {
  const {pid,revision,second,parent,child,hashes,fmt}=caseData;
  const q=JSON.stringify;
  const check=(ok,msg)=>{ if(!ok) throw Error(msg); };
  const path=origin+"/product-api/v2/projects/"+pid+"/datasets/";
  const brief=path+revision+"/briefs";
  const regional=brief+"/"+parent+"/regions";
  let unsafe=false, writes=0;
  const reads=[];
  listen(({sessionId,method,params})=>{
    if(method==="Runtime.exceptionThrown") unsafe=true;
    if(method!=="Network.requestWillBeSent") return;
    const url=new URL(params.request.url);
    if(url.origin!==origin) unsafe=true;
    if(!url.pathname.startsWith("/product-api/")) return;
    if(params.request.method==="GET") reads.push({sessionId,path:url.pathname});
    else if(params.request.method==="POST" && url.pathname.endsWith("/retention/"+revision)) writes++;
    else unsafe=true;
  });
  async function tab(id) {
    const call=(method,params={})=>send(method,params,id);
    await call("Network.enable");
    await call("Runtime.enable");
    const dom=async expression=>{
      const result=await call("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true});
      check(!result.exceptionDetails,expression.includes("fetch(")?"script_fetch":
        expression.includes("timeOrigin")?"script_reload":
        expression.includes("dataset.task")?"script_task":"script");
      return result.result.value;
    };
    const wait=async (expression,label)=>{
      for(let n=0;n<240;n++){
        if(await dom(expression).catch(()=>false)) return;
        await delay(100);
      }
      throw Error("timeout_"+label);
    };
    const node=key=>'document.querySelector('+q(key)+')';
    async function click(selector) {
      await wait(node(selector)+'?.offsetWidth && !'+node(selector)+'.disabled',"control");
      await dom(node(selector)+'.click()');
    }
    async function choose(selector,value) {
      const field=node(selector);
      await wait(field+'?.querySelector('+q('option[value="'+value+'"]')+') && !'+field+'.disabled',"choice");
      await dom(field+'.value='+q(value)+';'+field+'.dispatchEvent(new Event("change"))');
    }
    async function page(name) {
      await dom("location.hash="+q(name));
      await wait(node("#"+name+"-page")+"?.offsetWidth","route");
    }
    async function open() {
      await page("library");
      await choose("#project-picker",pid);
      await choose("#revision-picker",revision);
      await click("#analyze-version");
      await wait(node("#region-answer")+'?.dataset.task==='+q(child),"child");
      check(await dom(node("#report")+'.dataset.task')===parent,"wrong_parent");
      const proof=await dom(node("#region-proof")+'.textContent');
      check([revision,parent,child,...hashes].every(v=>proof.includes(v)),"wrong_proof");
    }
    const marker=(state,rev)=>node('#retention [data-state="'+state+'"][data-revision="'+rev+'"]');
    const state=(value,rev=revision)=>wait('!!'+marker(value,rev),"state_"+value);
    async function reload(value,rev=revision) {
      const start=await dom("performance.timeOrigin");
      await call("Page.reload",{ignoreCache:true});
      await wait("performance.timeOrigin!=="+start,"reload");
      await wait(node("#create-project")+"?.disabled===false","projects");
      if(await dom(node("#project-picker")+".value")!==pid) await choose("#project-picker",pid);
      await state(value,rev);
      await wait('!'+node("#revision-picker")+'.disabled || !!'+marker("expired",second),"loaded");
      check(await dom('!'+node("#revision-picker")+'.querySelector('+q('option[value="'+rev+'"]')+') && !'+
        node("#report")+'.dataset.task && !'+node("#region-answer")+' && !'+node("#preview-result")+
        '.textContent && !JSON.stringify(sessionStorage).includes('+q(rev)+')'),"restored");
    }
    return {id,call,dom,wait,click,choose,page,open,state,reload};
  }
  const a=await tab(first);
  await a.call("Page.navigate",{url:origin+"/#login"});
  await a.wait('document.getElementById("demo-password")?.offsetWidth',"login");
  await a.dom('document.getElementById("demo-email").value="owner@example.com";'+
    'document.getElementById("demo-password").value='+q(pwd)+';document.querySelector(".auth-pane .wide").click()');
  await a.wait('document.getElementById("open-datasets")?.offsetWidth',"session");
  await a.open();
  const {targetId}=await send("Target.createTarget",{url:"about:blank"});
  const b=await tab((await send("Target.attachToTarget",{targetId,flatten:true})).sessionId);
  check(a.id!==b.id,"same_target");
  await b.call("Page.navigate",{url:origin+"/#overview"});
  await b.wait('document.getElementById("open-datasets")?.offsetWidth',"shared_login");
  await b.open();
  async function frame(step, extra={}) {
    check(!unsafe,"unsafe");
    console.log(q({step,...extra}));
    check((await input.next()).value==="next","sync");
  }
  async function deny() {
    const urls=[path+revision,path+revision+"/preview",brief+"/"+parent,brief+"/history",
      regional+"/"+child,regional+"/history"];
    const result=await b.dom('Promise.all('+q(urls)+'.map(async u=>{const r=await fetch(u,{cache:"no-store"});'+
      'const t=await r.text();return r.status===404 && !'+q([revision,parent,child,...hashes,"岭南","西北","report","items"])+
      '.some(v=>t.includes(v));}))');
    check(result.length===6 && result.every(Boolean),"new_read");
  }
  const auto=start=>reads.slice(start).filter(x=>x.sessionId===b.id).length;
  await frame(1);
  await a.page("library");
  const start=reads.length;
  await a.click('[data-action="expire"]');
  await a.click("#retention-confirm");
  await a.state("expired");
  await delay(2000);
  // The revocation handler can unmount the entire report before the
  // observation. A removed report has no visible task. Retain all six
  // independent HTTP denials and the strict post-reload state checks.
  const idle=await b.dom('(()=>{const r=document.getElementById("report");return !!r?.dataset.task && r.checkVisibility()})()');
  const autoReads=auto(start);
  await deny();
  await b.page("library");
  await b.reload("expired");
  await frame(2,{idle,autoReads});
  await a.click('[data-action="delete"]');
  await a.click("#retention-confirm");
  await a.state("deleting");
  await b.reload("deleting");
  await deny();
  await frame(3);
  await b.choose("#revision-picker",second);
  const preview='document.querySelector("#preview-result table")?.dataset.revision==='+q(second);
  await b.wait(preview,"sibling");
  check(await b.dom('document.querySelector("#preview-result caption").textContent.includes("sales.'+fmt+'")'),'filename');
  await a.click('[data-action="retry"]');
  await a.state("deleted");
  await b.state("deleted");
  check(await b.dom(preview) && writes===3,"sibling_lost");
  await deny();
  await b.wait('!document.getElementById("revision-picker").disabled && document.getElementById("revision-picker").value==='+q(second),"selection");
  await delay(500);
  const deadlineStart=reads.length;
  await frame(4);
  const idlePreview=await b.dom(preview);
  const autoDeadline=auto(deadlineStart);
  await frame(5,{idlePreview,autoDeadline});
  await b.click("#load-preview");
  await b.wait('document.getElementById("project-picker").disabled && !document.querySelector("#preview-result table")',"stale");
  await b.reload("expired",second);
  check(writes===3,"extra_write");
  await frame(6);
};
