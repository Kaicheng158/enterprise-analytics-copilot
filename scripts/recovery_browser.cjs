// Disposable accounts only. Never write credentials, recovery codes or page dumps.
module.exports=async ({send,dom,wait,delay,origin,pwd,studio,listen})=>{
  const {lang,narrow}=studio;
  const zh=lang==="zh-CN";
  let unsafe=false, resets=0, issues=0;
  const account="owner@example.org";
  const updated=require("node:crypto").randomBytes(24).toString("hex");
  const q=JSON.stringify;
  listen(({method,params})=>{
    if(method==="Runtime.exceptionThrown")unsafe=true;
    if(method!=="Network.requestWillBeSent")return;
    const req=params.request;
    const url=new URL(req.url);
    if(url.origin!==origin||url.search||req.url.includes(updated)||req.url.includes(pwd))unsafe=true;
    if(!url.pathname.startsWith("/auth-api/recovery/"))return;
    try{
      const reset=url.pathname.endsWith("/reset");
      if(req.method!=="POST"||Object.keys(JSON.parse(req.postData)).sort().join()!==
        (reset?"account,code,new_password":"action,current_password"))unsafe=true;
      if(reset)resets++;else issues++;
    }catch{unsafe=true;}
  });
  const by=selector=>"document.querySelector("+q(selector)+")";
  const ready=selector=>wait(by(selector)+"?.offsetWidth","control");
  const click=async selector=>{await ready(selector);await dom(by(selector)+".click()");};
  const fill=async (selector,value)=>{
    await ready(selector);
    await dom(by(selector)+".value="+q(value)+";void 0");
  };
  const check=async expr=>{if(!await dom(expr))throw Error("condition");};
  const pass=async n=>{
    if(unsafe)throw Error("unsafe");
    await check("document.documentElement.scrollWidth<=innerWidth+1 && document.documentElement.lang==="+q(lang));
    console.log(JSON.stringify({step:n}));
  };
  for(const domain of ["Runtime","Network","Page"])await send(domain+".enable");
  await send("Emulation.setDeviceMetricsOverride",{width:narrow?390:1410,height:narrow?844:910,mobile:narrow,deviceScaleFactor:1});
  if(zh)await send("Page.addScriptToEvaluateOnNewDocument",{source:'if(location.origin==='+q(origin)+')localStorage.setItem("analytics-ui-locale-v41","zh-CN")'});
  const library='[data-action="create"]';
  const open=async()=>{
    await click(".forgot");
    await ready("#code-account");
    await check('document.querySelector("#code-dialog").scrollWidth<=document.querySelector("#code-dialog").clientWidth+1');
  };
  const error=()=>wait(by("#code-status")+'?.innerText.length && !'+by("#code-submit")+'?.disabled',"error");
  const login=async value=>{
    await fill("#demo-email",account);
    await fill("#demo-password",value);
    await click(".auth-pane>.wide");
  };
  await send("Page.navigate",{url:origin+"/studio/#register"});
  await fill("#demo-name","Test");
  await fill("#demo-confirm",pwd);
  await login(pwd);
  await ready(library);
  await pass(1);
  await click('[data-action="settings"]');
  await click('#modal.accountPop [data-action="prefs"][data-i="general"]');
  await click('#modal.settingsPage [data-action="prefs"][data-i="privacy"]');
  await click('#modal.settingsPage [data-action="recovery"]');
  await fill("#code-proof",pwd+"!");
  await click("#code-submit");
  await error();
  await check('!document.querySelector("#saved-code")');
  await pass(2);
  await fill("#code-proof",pwd);
  await click("#code-submit");
  await ready("#saved-code");
  const code=await dom(by("#saved-code")+".textContent");
  if(issues!==2||code.length!==32)throw Error("issue");
  const hidden=async value=>check('!([location.href,JSON.stringify(localStorage),JSON.stringify(sessionStorage)].join("|").includes('+q(value)+'))');
  await hidden(code);
  await click("#code-close");
  await check('!document.querySelector("#code-dialog,#saved-code")');
  await pass(3);
  await click('[data-action="settings"]');
  await click('[data-action="logout"]');
  await open();
  await check('/Without either proof|两种凭证/.test(document.querySelector("#code-dialog").innerText)');
  await pass(4);
  async function submit(proof,confirm=updated){
    for(const [id,v] of Object.entries({account,proof,new:updated,confirm}))await fill("#code-"+id,v);
    await click("#code-submit");
  }
  await submit(code,"different");
  await error();
  if(resets)throw Error("mismatch");
  await pass(5);
  await submit("incorrect");
  await error();
  if(resets!==1)throw Error("invalid");
  await pass(6);
  await submit(code);
  await ready("#saved-code");
  const next=await dom(by("#saved-code")+".textContent");
  if(code===next||next.length!==32)throw Error("replace");
  for(const secret of [code,next,updated])await hidden(secret);
  await click("#code-close");
  await open();
  await submit(code);
  await error();
  await check('!document.querySelector("#saved-code")');
  if(resets!==3)throw Error("replay");
  await click("#code-close");
  await pass(7);
  await login(pwd);
  await ready(".field-error");
  await login(updated);
  await ready(library);
  await pass(8);
};
