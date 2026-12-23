// Only a fresh profile controlled through the existing offline Chrome pipe.
const {createHash}=require("node:crypto");
const fs=require("node:fs"),path=require("node:path");
module.exports=async ({send,dom,wait,delay,origin,pwd,studio,input,listen})=>{
  const {lang,narrow,baseline,pid,uid,shots}=studio;
  let fault="", products=0, stage="init";
  let probe;
  listen(({method,params})=>{
    if(method==="Runtime.exceptionThrown")fault="script";
    if(method==="Network.requestWillBeSent"){
      probe?.request(params.request);
      const url=params.request.url;
      if(/^https?:/.test(url)&&new URL(url).origin!==origin)fault="external";
      if(url.startsWith(origin+"/product-api/"))products++;
    }
  });
  for(const kind of ["Runtime","Page","Network"])await send(kind+".enable");
  await send("Emulation.setDeviceMetricsOverride",{width:narrow?390:1410,height:narrow?844:910,mobile:narrow,deviceScaleFactor:1});
  if(lang==="zh-CN")await send("Page.addScriptToEvaluateOnNewDocument",{
    source:`if(location.origin===${JSON.stringify(origin)} && !localStorage.getItem("analytics-ui-locale-v41"))
        localStorage.setItem("analytics-ui-locale-v41","zh-CN")`});
  const q=s=>"document.querySelector("+JSON.stringify(s)+")";
  const go=async route=>{
    await send("Page.navigate",{url:"about:blank"});
    await wait('location.href==="about:blank"',"blank");
    const before=await dom("performance.timeOrigin");
    await send("Page.navigate",{url:origin+route});
    await wait("performance.timeOrigin!=="+before+" && document.readyState==='complete'","navigation");
  };
  const ready=async s=>wait(q(s)+" && !document.body.classList.contains('loading')","ready");
  const click=async s=>{await ready(s);await dom(q(s)+".click()");};
  const check=async expr=>{if(!await dom(expr))throw Error("check");};
  if(studio.d23){
    probe=require("./auth_line_browser.cjs")({send,dom,wait,delay,lang,narrow,click,check,ready,pwd});
    await probe.media("reduce");
  }else if(!baseline){
    // Freeze only the motion for same-frame A1 comparisons.
    await send("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:"reduce"}]});
  }
  const mark=async step=>{
    if(fault)throw Error(fault);
    await check("document.documentElement.scrollWidth<=innerWidth+1");
    console.log(JSON.stringify({step}));
    stage=step;
  };
  const capture=async (name,entry)=>{
    await ready(name==="login"?".forgot":"#demo-confirm");
    await dom("document.fonts.ready.then(()=>window.scrollTo(0,0))");
    await delay(350);
    await check('document.documentElement.lang==='+JSON.stringify(lang)+' && document.documentElement.scrollWidth<=innerWidth+1');
    const domSignature=await dom('document.querySelector(".auth-main").outerHTML');
    const metrics=await send("Page.getLayoutMetrics");
    const {width,height}=metrics.cssContentSize;
    const png=Buffer.from((await send("Page.captureScreenshot",{captureBeyondViewport:true,
      clip:{x:0,y:0,width,height,scale:1}})).data,"base64");
    if(shots)fs.writeFileSync(path.join(shots,[entry,name,narrow,lang].join("-")+".png"),png);
    const digest=createHash("sha256").update(png).digest("hex");
    console.log(JSON.stringify({page:entry+"-"+name,digest}));
    return digest+domSignature;
  };
  const credentials=async (account,register=false)=>{
    await ready(register?"#demo-confirm":"#demo-email");
    await dom('document.querySelector("#demo-email").value='+JSON.stringify(account)+';void 0');
    await dom('document.querySelector("#demo-password").value='+JSON.stringify(pwd)+';void 0');
    if(register){
      await dom('document.querySelector("#demo-name").value="Test Analyst"');
      await dom('document.querySelector("#demo-confirm").value='+JSON.stringify(pwd)+';void 0');
    }
  };
  const enter=async account=>{
    await credentials(account);
    await dom('document.querySelector("#demo-password").focus()');
    for(const type of ["keyDown","keyUp"])
      await send("Input.dispatchKeyEvent",{type,key:"Enter",code:"Enter",windowsVirtualKeyCode:13});
  };
  const library='[data-action="create"]';
  const logout=async()=>{
    await click('[data-action="settings"]');
    await click('[data-action="logout"]');
    await ready(".auth-pane");
    await check('!document.querySelector(".hero,.surface,.talk,nav,dialog[open]") && !document.body.innerText.includes("A1-private")');
  };
  const owner="owner@example.com", second="second@example.com";
  const clock=async enabled=>{console.log(JSON.stringify({clock:enabled}));await input.next();};
  try{
    await go("/#login");
    const login=await capture("login","old");
    await click(".auth-foot button");
    const register=await capture("register","old");
    await go("/studio/");
    if(baseline){
      await ready("#account,.auth-pane");
      console.log(JSON.stringify({different:await dom('!!document.querySelector(".signin .hero")')}));
      return;
    }
    if(await capture("login","new")!==login||products)throw Error("login");
    await mark("login");
    if(probe){await probe.layout(false);await probe.motion();}
    await click(".forgot");
    if(await dom('!!document.querySelector("#code-dialog")')){
      await check('/No email will be sent|不会发送邮件/.test(document.querySelector("#code-dialog").innerText)');
      await click("#code-close");
    }else{
      await ready("#notice button");
      if(probe)await check('/No email was sent|没有发送邮件/.test(document.querySelector("#notice").innerText)');
      await click("#notice button");
    }
    if(probe)await dom('document.querySelector("#demo-password").value="temporary";void 0');
    await click(".password-toggle");
    await check('document.querySelector("#demo-password").type==="text"');
    await click(".auth-foot button");
    if(await capture("register","new")!==register||products)throw Error("register");
    await mark("register");
    if(probe){await probe.layout(true);await probe.privacy();}
    await credentials(second,true);
    await dom('document.querySelector("#demo-confirm").value=""');
    await click(".auth-pane>.wide");
    await ready("#notice button");
    await check('document.querySelector("#demo-confirm").type==="password"');
    await mark("controls");
    if(probe)await probe.invalid();
    await credentials(second,true);
    await click(".auth-pane>.wide");
    await ready(library);
    await check('location.pathname==="/studio/" && !document.querySelector("#project")');
    if(probe)await probe.created();
    await click('[data-action="settings"]');
    await ready("#modal.accountPop[open]");
    await check(`Array.from(document.querySelectorAll("#modal button"),b=>b.dataset.action).join(",")==="profile,prefs,logout"`);
    await click('#modal [data-action="profile"]');
    await ready("#modal .profileSummary");
    await check(`document.querySelector("#modal").innerText.includes(${JSON.stringify(second)}) && !document.querySelector("#modal .sheetTabs")`);
    for(const type of ["keyDown","keyUp"])
      await send("Input.dispatchKeyEvent",{type,key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
    await wait('!document.querySelector("#modal[open]")',"profile dismiss");
    await click('[data-action="settings"]');
    await click('#modal.accountPop [data-action="prefs"][data-i="general"]');
    for(const expected of [lang==="en"?"zh-CN":"en",lang]){
      await ready("#modal.settingsPage[open]");
      await check(`Array.from(document.querySelectorAll("#modal .sheetTabs button"),b=>b.dataset.i).join(",")==="general,analysis,privacy"`);
      await click('#modal [data-action="language"][data-i="language:'+expected+'"]');
      await ready(library);
      await ready("#modal.settingsPage[open]");
      await check("document.documentElement.lang==="+JSON.stringify(expected));
      await check("document.querySelector('#modal').scrollWidth<=document.querySelector('#modal').clientWidth+1");
    }
    await click('#modal.settingsPage [data-action="close"]');
    await check('!document.querySelector("#modal[open]")');
    await mark("create");
    await logout();
    await mark("exit");
    if(probe)await probe.reenter(second,credentials,logout,go,library);
    await enter(owner);
    await ready(library);
    await check('location.pathname==="/studio/" && document.querySelector("#project").textContent.includes("A1-private")');
    await go("/studio/?refresh");
    await ready(library);
    await mark("enter");
    await logout();
    const deep="/studio/#"+pid+"/"+uid+"/work";
    await go(deep);
    await enter(owner);
    await ready("#entry");
    await check("location.hash==="+JSON.stringify(deep.split("/studio/")[1]));
    await mark("resume");
    await clock(true);
    await click('[data-action="history"]');
    await ready(".auth-pane");
    await check('!document.querySelector(".talk") && !document.body.innerText.includes("1,415.00")');
    await clock(false);
    await mark("expired");
    await go("/studio/?check#"+deep.split("#")[1]);
    await enter(second);
    await ready(library);
    await check('!location.hash && !document.querySelector("#project,.surface") && !document.body.innerText.includes("A1-private")');
    // A real Workspace logout in a second tab must invalidate Studio, even at rest.
    const {targetId}=await send("Target.createTarget",{url:"about:blank",background:true});
    const peer=(await send("Target.attachToTarget",{targetId,flatten:true})).sessionId;
    await send("Page.navigate",{url:origin+"/"},peer);
    for(let i=0;i<200;i++){
      const response=await send("Runtime.evaluate",{expression:
        '!!document.querySelector("#sign-out") && (document.querySelector("#sign-out").click(),true)'},peer);
      if(response.result.value)break;
      await delay(100);
    }
    await ready(".auth-pane");
    await check('!document.querySelector("nav,.talk,.surface")');
    await send("Target.closeTarget",{targetId});
    await mark("isolation");
    await go("/studio/?invalid#https://invalid.example/");
    await enter(second);
    await ready(library);
    await check('!location.hash && location.pathname==="/studio/"');
    await logout();
    await go("/#login");
    await enter(owner);
    await ready('#app[data-page="overview"] #sign-out');
    await check('location.pathname==="/"');
    if(probe)await probe.cleanup();
    await mark("legacy");
  }catch(error){
    console.error("A1 stopped after",stage,/^[a-z_ ]+$/.test(error.message)?error.message:"driver");
    throw error;
  }
};
