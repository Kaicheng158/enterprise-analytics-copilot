// Same isolated Chrome pipe as monthly_brief_browser.cjs. The Python gate owns
// the temporary folder, loopback instance, synthetic file and PG17 lifetime.
const {spawn}=require("node:child_process"), path=require("node:path");
const {randomBytes}=require("node:crypto"), fs=require("node:fs");
const folder=process.argv[2], width=Number(process.argv[3]), origin="http://127.0.0.1:18857";
const simulated=process.argv[4]==="--simulated-planner";
if(![390,1320].includes(width)||!path.basename(folder).startsWith("eac-enterprise-ui-")||
   fs.existsSync(path.join(folder,"fresh")))throw Error("isolated profile required");
const chrome=spawn(process.env.EAC_CHROME||"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",[
  "--headless=new","--disable-background-networking","--disable-component-update","--disable-default-apps",
  "--disable-sync","--no-first-run","--no-default-browser-check","--disable-extensions","--no-proxy-server",
  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1","--user-data-dir="+path.join(folder,"fresh"),
  "--remote-debugging-pipe","about:blank"
],{stdio:["ignore","ignore","ignore","pipe","pipe"]});
const pending=new Map(), delay=ms=>new Promise(r=>setTimeout(r,ms));
let guideTurns=0;
let id=0, stash="", sid, stage="chrome", issue="", localQuestions=0, done=false;
function send(method,params={}){
  const key=++id;
  const p=new Promise(resolve=>pending.set(key,resolve));
  chrome.stdio[3].write(JSON.stringify({id:key,sessionId:sid,method,params})+"\0");
  return p.then(m=>{if(m.error)throw Error("driver");return m.result});
}
function frame(m){
  if(pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id);return;}
  if(m.method==="Runtime.exceptionThrown")issue="script";
  if(m.method!=="Fetch.requestPaused")return;
  const {requestId,request}=m.params, url=new URL(request.url);
  if(url.origin!==origin||/\/(?:brevo|send|mail|issue|deliver)(?:\/|$)/.test(url.pathname))issue="external";
  if(url.pathname.endsWith("/ask")){
    const body=JSON.parse(request.postData||"{}");
    if(simulated&&guideTurns<2){
      if(!request.postData||body.live!==true||body.funding!=="platform"||!!body.previous!==!!guideTurns)issue="guide mode";
      guideTurns++;
    }else{
      if(!request.postData||(simulated?
          (body.live!==true||body.funding!=="platform"||!!body.previous!==!!localQuestions||localQuestions>=5):
          !!body.live))issue="mode";
      localQuestions++;
    }
  }
  const proceed=issue?send("Fetch.failRequest",{requestId,errorReason:"BlockedByClient"}):
                      send("Fetch.continueRequest",{requestId});
  proceed.catch(()=>{issue="request"});
}
chrome.stdio[4].setEncoding("utf8");
chrome.stdio[4].on("data",buf=>{
  stash+=buf;
  while(stash.includes("\0")){
    const n=stash.indexOf("\0");frame(JSON.parse(stash.slice(0,n)));stash=stash.slice(n+1);
  }
});
async function dom(fn,...args){
  const expression="("+fn.toString()+")(..."+JSON.stringify(args)+")";
  const m=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
  if(m.exceptionDetails)throw Error("dom");
  return m.result.value;
}
async function wait(name,fn,...args){
  stage=name;
  for(let i=0;i<180;i++){
    if(issue)throw Error("unsafe");
    if(await dom(fn,...args))return;
    await delay(100);
  }
  throw Error("timeout");
}
async function click(selector){
  await wait(selector,s=>{
    const e=document.querySelector(s);
    if(!e?.offsetWidth||e.disabled||e.closest("[inert]")||document.body.classList.contains("loading"))return false;
    e.scrollIntoView({block:"center",behavior:"instant"});
    e.click();return true;
  },selector);
}
async function fill(selector,value){
  await wait(selector,(s,v)=>{
    const e=document.querySelector(s);
    if(!e?.offsetWidth||e.disabled||e.closest("[inert]"))return false;
    e.value=v;
    e.dispatchEvent(new Event("input",{bubbles:true}));
    e.dispatchEvent(new Event("change",{bubbles:true}));
    return e.value===v;
  },selector,value);
}
async function check(name,fn,...args){
  stage=name;
  if(issue||!await dom(fn,...args))throw Error("assertion");
}
async function layout(){
  await check("layout",w=>{
    const d=document.querySelector("dialog.operatingLab[open]"),root=document.documentElement;
    return innerWidth===w&&root.scrollWidth<=w&&d.scrollWidth<=d.clientWidth&&
      [...d.querySelectorAll(".labForm select,.labForm input,.labForm button,.labSave,.labCard")].every(e=>{
        const r=e.getBoundingClientRect();return r.width>0&&r.left>=0&&r.right<=w;
      });
  },width);
}
async function loadWorkbook(weekly=false){
  await wait("page",initial=>{
    const input=document.querySelector("#rawFile");
    return !!input&&(!initial||(!input.disabled&&!!input.onchange&&!!input.closest('[data-empty="true"]')));
  },simulated);
  const {root}=await send("DOM.getDocument");
  const {nodeId}=await send("DOM.querySelector",{nodeId:root.nodeId,selector:"#rawFile"});
  const field=weekly?(await send("DOM.querySelector",{nodeId:root.nodeId,selector:"#wkUpload"})).nodeId:nodeId;
  await send("DOM.setFileInputFiles",{nodeId:field,files:[path.join(folder,"operating-trial.xlsx")]});
  await wait("offer",()=>document.querySelectorAll("#sheetPicker input").length===5);
  return nodeId;
}
async function openSales(name,csv){
  await dom((name,csv)=>{
    const input=document.querySelector("#wkUpload"),transfer=new DataTransfer();
    transfer.items.add(new File([csv],name,{type:"text/csv"}));
    input.files=transfer.files;
    input.dispatchEvent(new Event("change",{bubbles:true}));
    if(!document.querySelector("#weekly #importActivity:not([hidden])")?.offsetWidth||
       document.querySelector("#modeWeekly").ariaPressed!=="true")throw Error("progress");
  },name,csv);
  await wait("return "+name,name=>!!document.querySelector("#wkCheck")?.offsetWidth&&
    document.querySelector("#wkCurrent").innerText.includes(name),name);
  await check("progress released",()=>!!document.querySelector("#rawGrid #importActivity[hidden]"));
  await click("#wkCheck");
  await wait("matched "+name,()=>document.querySelectorAll(".opSheet input:checked").length===1);
  await check("explicit "+name,()=>!document.querySelector("#opForm [name=confirmed]").checked&&
    !document.querySelector(".opResult .labCard"));
}
async function rawCheck(name,csv,amount){
  await openSales(name,csv);
  await click("#opForm [name=confirmed]");
  await click("#opForm button[type=submit]");
  await wait("result "+name,a=>document.querySelector(".opResult .labCard strong")?.innerText===a,amount);
  await layout();
}
async function rollingChecks(){
  const fixture=(start,days,price)=>"InvoiceDate,StockCode,Quantity,UnitPrice\n"+
    Array.from({length:days},(_,i)=>(`2026-01-${String(start+i).padStart(2,"0")},S1,1,${price}\n`).repeat(101)).join("");
  await openSales("history.csv",fixture(5,21,1));
  await click("#opHistory");
  await check("holdout dates",()=>document.querySelector(".opWindow").innerText.includes("2026-01-05 – 2026-01-18")&&
    document.querySelector(".opWindow").innerText.includes("2026-01-19 – 2026-01-25"));
  await click("#opForm [name=confirmed]");await click("#opForm button[type=submit]");
  await wait("rolling consent",()=>!!document.querySelector("#opSave")?.disabled);
  await check("two weeks only",()=>!document.querySelector("#opConsent").checked&&
    document.querySelector(".opTotals tbody").rows.length===2&&!document.querySelector("#opReview"));
  await click("#opConsent");await click("#opSave");
  await wait("separate review consent",()=>!!document.querySelector("#opReview")?.disabled);
  await click("#opReviewConsent");await click("#opReview");
  await wait("rolling review",()=>document.querySelector(".opJournalReport")?.innerText.includes("707.00"));
  await check("single review action",()=>document.querySelectorAll(".opRolling .opJournalLink").length===1);
  await layout();
  await click("#opOpenJournal");
  await click("#wjLoad");
  await wait("rolling reloaded",()=>!document.querySelector("#wjLoad").disabled&&
    !!document.querySelector("#wjRecord")&&!document.querySelector("#wjNext")&&
    document.querySelector(".wjSaved").innerText.includes("707.00"));
  await openSales("revision.csv",fixture(19,7,2));
  await check("review defaults",()=>document.querySelector("#opForm [name=period]").value==="single"&&
    document.querySelector("#opForm [name=through]").value==="2026-01-25");
  await click("#opForm [name=confirmed]");await click("#opForm button[type=submit]");
  await click("#opReviewConsent");await click("#opReview");
  await wait("rolling correction",()=>document.querySelector(".opJournalReport")?.innerText.includes("1,414.00"));
  await layout();await click("#opOpenJournal");
  await wait("previous retained",()=>document.querySelector(".wjSaved")&&/Previous review|历史复盘/.test(document.querySelector(".wjSaved").innerText)&&
    document.querySelector(".wjSaved").innerText.includes("1,414.00")&&document.documentElement.scrollWidth<=innerWidth);
  await click(".wjSaved>details:last-of-type>summary");
  await click("#wjErase input");await click("#wjErase button");
  await wait("rolling removed",()=>!document.querySelector(".wjSaved")&&!document.querySelector("#wjLoad").disabled&&
    /Deleted|已删除/.test(document.querySelector("#wjMessage").innerText));
  await click("#wkJournal>summary");
}
async function investigation(){
  await loadWorkbook();
  await click('#sheetPicker input[value="0"]');
  await click("#readTables");
  await wait("pricing",()=>!!document.querySelector("#rawAsk")?.offsetWidth&&
    document.querySelector("#rawMode")?.value==="deepseek");
  const advice=width===390?["预测未来两年销售额，推荐哪种方法？","如何验证？"]:
    ["Which method should I use to predict sales over the next two years?","How can I validate it?"];
  for(let i=0;i<advice.length;i++){
    if(i)await click("#rawFollow");
    await fill("#rawQuestion",advice[i]);
    await click("#rawAsk");
    await wait("forecast advice "+i,i=>{
      const report=document.querySelector("#rawReport");
      const focus=report?.querySelector(".reportFocus"),advice=report?.querySelector(".reportReading");
      return !!focus?.offsetWidth&&!!advice?.offsetWidth&&/no model call|不扣次数/i.test(focus.innerText)&&
        (i?/validation|验证方法/i:/start here|建议/i).test(advice.innerText)&&
        /24/.test(report.querySelector(".reportFindings")?.innerText)&&
        document.querySelector("#rawMode").selectedOptions[0].textContent.includes("5/5");
    },i);
    await check("advice layout",()=>document.documentElement.scrollWidth<=innerWidth);
  }
  if(guideTurns!==2||localQuestions!==0)throw Error("forecast advice");
  await click("#rawReset");
  const questions=JSON.parse(fs.readFileSync(path.join(folder,"questions.json"),"utf8"));
  for(let i=0;i<5;i++){
    if(i)await click("#rawFollow");
    await fill("#rawQuestion",questions[i]);
    await check("active model",()=>document.querySelector("#rawMode")?.value==="deepseek"&&
      document.querySelector("#rawAsk").innerText.includes("DeepSeek"));
    await click("#rawAsk");
    await wait("answer "+i,(i,v)=>{
      const focus=document.querySelector("#rawReport .reportFocus");
      const report=document.querySelector("#rawReport");
      return !!focus?.offsetWidth&&focus.innerText.includes("DeepSeek")&&
        report.textContent.includes(v)&&document.querySelector("#rawAsk").disabled===(i===4)&&
        document.querySelector("#rawMode").selectedOptions[0].textContent.includes(String(4-i)+"/5");
    },i,["595","750","490","210","210"][i]);
    await check("follow-up "+i,i=>i===0||/Follow-up|追问结果/.test(document.querySelector("#rawReport .reportFocus").innerText),i);
    if(i===4)await check("14 rows",()=>document.querySelector("#showSource").innerText.includes("14"));
  }
  if(issue||localQuestions!==5)throw Error("boundary");
}
async function run(){
  const {targetId}=await send("Target.createTarget",{url:"about:blank"});
  sid=(await send("Target.attachToTarget",{targetId,flatten:true})).sessionId;
  for(const k of ["Runtime","Page","DOM","Fetch"])await send(k+".enable");
  await send("Emulation.setDeviceMetricsOverride",{width,height:width===390?844:870,mobile:width===390,deviceScaleFactor:1});
  await send("Page.addScriptToEvaluateOnNewDocument",{source:
    "if(location.origin==="+JSON.stringify(origin)+") localStorage.setItem('analytics-ui-locale-v41',"+
    JSON.stringify(width===390?"zh-CN":"en")+")"});
  await send("Page.navigate",{url:origin+"/studio/#register"});
  const pwd=randomBytes(18).toString("hex")+"Az9!";
  await fill("#demo-name","Synthetic Analyst");
  await fill("#demo-email",randomBytes(12).toString("hex")+"@example.com");
  await click("#demo-send-code");
  await wait("local inbox",()=>{
    const code=document.querySelector("#demo-preview-code")?.textContent;
    const field=document.querySelector("#demo-code");
    if(!field||!/^\d{6}$/.test(code))return false;
    field.value=code;
    field.dispatchEvent(new Event("input",{bubbles:true}));
    return true;
  });
  await fill("#demo-password",pwd);await fill("#demo-confirm",pwd);
  await click(".auth-pane>.wide");await click('[data-action="create"]');
  await fill("#name","Synthetic operating check");await click("#save");
  if(simulated)return investigation();
  const draft="Which product sold the most units?";
  await fill("#rawQuestion",draft);
  await click("#modeWeekly");
  await check("two modes",()=>document.querySelectorAll("#analysisModes button").length===2&&
    !document.querySelector("#wkCheck").offsetWidth&&!!document.querySelector("#wkUpload").offsetWidth&&
    !document.querySelector("#wkCompare").open&&document.documentElement.scrollWidth<=innerWidth);
  await check("one upload and one settings entry",()=>{
    const shown=s=>!!document.querySelector(s)?.offsetWidth;
    return shown("#wkExample")&&shown("#wkGuide summary")&&shown("#wkJournal>summary")&&
      !shown("#wkCompare")&&!shown("#wkMonitor")&&!shown("#wkReminder")&&!shown("#weeklyFile")&&
      !/MiB|128|2,000/.test(document.querySelector("#weekly").innerText);
  });
  await click("#wkGuide summary");
  await check("progressive file requirements",()=>document.querySelector("#wkLimits").innerText.includes("134 MB")&&
    document.querySelectorAll("#wkGuide dt").length===4&&document.documentElement.scrollWidth<=innerWidth);
  await click("#wkDaily");
  await check("open optional comparison",()=>document.querySelector("#wkCompare").open&&
    !!document.querySelector("#weeklyFile").offsetWidth&&!document.querySelector("#wkGuide").open&&
    !document.querySelector("#weeklyScope")&&!document.querySelector("#weeklyReport"));
  await click("#wkCompare>summary");
  await click("#wkJournal>summary");
  await wait("explicit saved analysis",()=>/Nothing saved|还没有记录/.test(document.querySelector("#wjMessage").innerText));
  await check("empty history",()=>!document.querySelector("#wjSave")&&!document.querySelector("#wjRecord")&&
    !document.querySelector(".wjPolicy").offsetWidth&&!!document.querySelector("#wjLoad").offsetWidth&&
    document.querySelectorAll("#wjMessage").length===1&&document.documentElement.scrollWidth<=innerWidth);
  await click("#wkJournal>summary");
  await check("dismiss while loading",()=>{
    document.querySelector("#wkSettings").click();
    const panel=document.querySelector("dialog.opConfig");
    if(!panel?.querySelector("#opDefaults[inert]"))return false;
    panel.querySelector("header button").click();
    return !panel.isConnected;
  });
  await click("#wkSettings");
  await wait("settings ready",()=>!!document.querySelector("#opDefaults:not([inert]) select[name=currency]"));
  await layout();
  await check("optional settings",()=>!document.querySelector("#opDefaults [open]")&&
    !document.querySelector("#opDefaults [name=currency]").value&&!document.querySelector("#opDefaults [name=basis]").value&&
    document.querySelector("#opDefaults [name=currencyCode]").disabled);
  await fill("#opDefaults [name=currency]","other");
  await fill("#opDefaults [name=currencyCode]","CHF");
  await fill("#opDefaults [name=basis]","net");
  await check("keep unsaved settings on cancelled close",()=>{
    const original=window.confirm;
    let asked=false;
    try{
      window.confirm=()=>{asked=true;return false};
      document.querySelector("dialog.opConfig header button").click();
      return asked&&document.querySelector("#opDefaults[data-dirty] [name=currencyCode]")?.value==="CHF";
    }finally{window.confirm=original;}
  });
  await click("#opDefaults .labSave");
  await wait("custom currency saved",()=>/Saved|已保存/.test(document.querySelector("#opDefaults .opNotice")?.innerText));
  await click("dialog.operatingLab header button");
  await click("#wkSettings");
  await wait("custom currency restored",()=>document.querySelector("#opDefaults [name=currencyCode]")?.value==="CHF"&&
    document.querySelector("#opDefaults [name=basis]").value==="net");
  await click("#opDefaults .opClear");
  await wait("settings reset",()=>document.querySelector("#opDefaults .opClear")?.hidden&&
    document.querySelector("#opDefaults [name=currencyCode]").disabled&&!document.querySelector("#opDefaults [name=basis]").value);
  await fill("#opDefaults [name=currency]","AUD");
  await fill("#opDefaults [name=basis]","gross");
  await click("#opDefaults .opThresholds summary");
  await fill("#opDefaults [name=age]","13");
  await check("threshold validation",()=>!document.querySelector("#opDefaults [name=age]").validity.valid);
  await fill("#opDefaults [name=age]","61");
  await check("threshold preview",()=>document.querySelector(".opDays").textContent.includes("61"));
  await click("#opDefaults .labSave");
  await wait("project defaults",()=>/Saved|已保存/.test(document.querySelector("#opDefaults .opNotice")?.innerText));
  await layout();
  await click("#opWeeklyTab");
  await wait("inline email loaded",()=>!!document.querySelector("dialog.opConfig #wmMail-reminders")?.offsetWidth);
  await check("optional schedule, no account dialog or second calendar",()=>{
    const panel=document.querySelector("dialog.opConfig[open]");
    return panel&&!document.querySelector("#wmMailDetail").offsetWidth&&!document.querySelector("#wmConfirm").checked&&!document.querySelector("#wmMail-reminders").checked&&
      !document.querySelector("#wkReminder").offsetWidth&&document.querySelector("#wmDay").options.length===7&&
      !panel.querySelector("form form")&&!document.querySelector("#opDefaults").offsetWidth&&
      panel.scrollWidth<=panel.clientWidth&&document.documentElement.scrollWidth<=innerWidth;
  });
  await click("#wmPostgres");await click("#wmMail-reports");await click("#wmAlerts");await click("#wmMail-alerts");
  await check("automatic report scope",()=>!!document.querySelector("#wmMailDetail").offsetWidth&&
    !!document.querySelector("#wmSource").offsetWidth);
  await click("#wmManual");
  await check("hidden subscriptions not granted",()=>!document.querySelector("#wmMail-reports").checked&&
    !document.querySelector("#wmMail-alerts").checked&&!document.querySelector("#wmMailDetail").offsetWidth);
  await click("#wmConfirm");
  await fill("#wmDay","4");await fill("#wmTime","16:35");
  await fill("#wmZone","Asia/Shanghai");
  await click("#wmMail-reminders");
  await check("same dialog and opt-in reset on change",()=>!document.querySelector("#wmConfirm").checked&&
    document.querySelector("#wmMail-reminders").checked&&!!document.querySelector("dialog.opConfig #wmSave")?.offsetWidth);
  await click("#opRulesTab");await layout();
  await check("rule retained",()=>document.querySelector("#opDefaults [name=age]").value==="61");
  await click("#opWeeklyTab");
  await check("draft retained and calendar uses these exact fields",async()=>{
    const dialog=document.querySelector("dialog.opConfig"),download=dialog.querySelector("#wmDownload");
    const old=HTMLAnchorElement.prototype.click,create=URL.createObjectURL;
    let calendar;
    try{
      // Capture the local file, never call a calendar service or start a real download.
      URL.createObjectURL=blob=>{calendar=blob.text();return create.call(URL,blob);};
      HTMLAnchorElement.prototype.click=()=>{};
      download.click();
      const text=await calendar;
      return text.includes("BYDAY=FR")&&/DTSTART;TZID=Asia\/Shanghai:\d{8}T163500/.test(text)&&
        dialog.open&&dialog.scrollWidth<=dialog.clientWidth&&!document.querySelector("#wmConfirm").checked;
    }finally{HTMLAnchorElement.prototype.click=old;URL.createObjectURL=create;}
  });
  await click("#wmConfirm");await click("#wmSave");
  await wait("schedule and mail saved",()=>!!document.querySelector("#wmPause")?.offsetWidth&&
    document.querySelector("#wmMail-reminders")?.checked&&document.querySelector("#wmDay").value==="4");
  await click("dialog.opConfig header button");
  await check("restore dashboard",()=>document.querySelector("#weekly #wmToggle").offsetWidth&&
    !document.querySelector("#wkReminder").offsetWidth&&!document.querySelector("#wmPanel").offsetWidth&&
    document.activeElement.id==="wkSettings");
  await click("#wmToggle");await click("#wmEdit");
  await wait("saved reminder opens in same settings",()=>document.querySelector("dialog.opConfig #wmMail-reminders")?.checked&&
    document.querySelector("#wmTime").value==="16:35"&&document.querySelector("#wmZone").value==="Asia/Shanghai"&&
    document.querySelector("#wmDay").value==="4"&&document.querySelectorAll("#wmSettings").length===1);
  await click("#wmPause");
  await wait("paused in place",()=>!!document.querySelector("dialog.opConfig #wmResume")?.offsetWidth&&
    document.querySelector("dialog.opConfig #wmMail-reminders")?.checked);
  await click("dialog.opConfig header button");await click("#wmDisconnect");await click("#wmRevoke");
  await wait("schedule removed",()=>!document.querySelector("#wkMonitor").offsetWidth&&!document.querySelector("#wkReminder").offsetWidth);
  await click("#wkExample");
  await check("sample identified",()=>/built-in data|内置数据/.test(document.querySelector(".opHelp").innerText)&&
    !document.querySelector(".opPractice").open&&!!document.querySelector(".opPractice a[download]"));
  await click(".sampleRules summary");
  const product=".labOutcome>details:first-of-type", submit=".labForm button";
  await click(product+">summary");
  await check("settlement",s=>{
    const rows=document.querySelectorAll(s+" tbody tr");
    return rows.length===3&&rows[0].cells[1].innerText==="Cloud Tote"&&
      rows[0].cells[6].innerText==="$80.00"&&rows[2].cells[6].innerText==="-$100.00";
  },product);
  await layout();
  await click(submit);await click(".labSave");
  await wait("v1",()=>document.querySelector(".labLine b")?.innerText==="V1");
  await fill('[name="cost"]',"unit");await click(submit);
  await wait("unit",()=>!!document.querySelector(".labOutcome:not([hidden]) [role=alert]")?.offsetWidth);
  await check("unit blocked",()=>!document.querySelector(".labSave"));
  await fill('[name="cost"]',"line");await fill('[name="refund"]',"order");
  await click(submit);
  await wait("preview",()=>!!document.querySelector(".labSave")?.offsetWidth);
  await check("restatement",()=>{
    const card=document.querySelector(".labOutcome .labCard");
    const rows=document.querySelectorAll(".labOutcome>.labScroll tbody tr");
    return card.innerText.includes("Cloud Tote")&&card.innerText.includes("2026-03-09")&&
      card.querySelector("strong").innerText==="-$20.00"&&rows.length===2&&
      rows[0].cells[2].innerText==="$80.00"&&rows[0].cells[3].innerText==="-$20.00"&&
      /4 (flags|项提示)/.test(document.querySelector(".labOutcome").innerText);
  });
  await click(".labOutcome>details:last-of-type>summary");
  await check("source",()=>document.querySelector(".labOutcome>details:last-of-type").innerText.includes("12000"));
  await layout();await click(".labSave");
  await wait("v2",()=>document.querySelector(".labLine b")?.innerText==="V2");
  await click("dialog.operatingLab header button");
  await check("draft",q=>document.querySelector("#rawQuestion").value===q,draft);
  await click("#modeWeekly");await wait("weekly",()=>document.querySelector("#weekly")?.open);
  await click("#modeAnalyze");await click("#modeWeekly");await click("#wkExample");
  await wait("reopen",()=>document.querySelector(".labLine b")?.innerText==="V2");
  await click(".labData>details:last-of-type>summary");
  await click(".labData>details:last-of-type>details:first-of-type>summary");
  await check("history",()=>{
    const rows=document.querySelectorAll(".labData>details");
    return rows.length===2&&rows[0].querySelector("summary").innerText.startsWith("V2")&&
      rows[1].querySelector("summary").innerText.startsWith("V1")&&
      rows[1].querySelector("tbody tr").cells[6].innerText==="$80.00"&&
      document.querySelector(".labOutcome .labCard strong").innerText==="-$20.00";
  });
  await click(".sampleRules summary");await layout();await click("dialog.operatingLab header button");
  await check("weekly draft",q=>document.querySelector("#rawQuestion").value===q,draft);
  await rawCheck("stock.csv","LotID,Product,ReceivedDate,AsOf,OnHand,UnitCost,Shipped14d,Currency\n"+
    "L1,C,2025-10-15,2026-01-18,40,8,0,AUD\n","320.00");
  await check("inventory needs no free analysis",()=>!document.querySelector("#rawAsk")&&
    document.querySelector(".opResult .labCard").innerText.includes("C"));
  await click("dialog.operatingLab header button");
  await rawCheck("sales.csv","InvoiceDate,StockCode,Quantity,UnitPrice\n"+
    "2026-01-05,S1,10,1\n2026-01-05,S2,-2,1.25\n"+
    "2026-01-18,S1,10,1.25\n2026-01-18,S1,-1,1.25\n","1.25");
  await check("signed sales",()=>document.querySelector(".opTotals tbody").innerText.includes("11.25")&&
    /reversals|冲销/i.test(document.querySelector(".opResult .labCard").innerText)&&
    !/Contribution|贡献额/.test(document.querySelector(".opTotals").innerText));
  await check("nonleader reversal comparison",()=>{
    const panel=document.querySelector(".opInsight");
    return panel.querySelector(".opCaution").innerText.length>0&&
      panel.querySelector(".opFollowUp b").innerText.includes("S2")&&
      [...panel.querySelectorAll(".opMetrics b")].map(b=>b.innerText).join("|")==="+50.00%|+12.50%|66.67%";
  });
  await click(".opFollowUp .opProof>summary");
  await check("one click to reversal evidence",()=>{
    const rows=document.querySelectorAll(".opFollowUp tbody tr");
    return rows.length===1&&rows[0].cells[0].innerText==="3"&&rows[0].innerText.includes("S2");
  });
  await click(".opMover .opProof>summary");await layout();
  await click(".opGoReview");
  await check("jump to consent without saving",()=>document.activeElement.id==="opConsent"&&
    !document.querySelector("#opConsent").checked&&document.querySelector("#opSave").disabled);
  await click("dialog.operatingLab header button");
  await rollingChecks();
  const nodeId=await loadWorkbook(true);
  await wait("weekly upload",()=>!!document.querySelector("#wkCheck")?.offsetWidth&&
    document.querySelector("#wkCurrent").innerText.includes("operating-trial")&&
    !!document.querySelector("#wkReuse")&&!document.querySelector("#wkReuse").hidden);
  await click("#modeAnalyze");await click("#modeWeekly");
  await check("same file",()=>document.querySelector("#wkCurrent").innerText.includes("operating-trial")&&
    !!document.querySelector("#wkCheck").offsetWidth&&!!document.querySelector("#wkUpload").offsetWidth&&
    document.documentElement.scrollWidth<=innerWidth&&!document.querySelector("#opForm"));
  await click("#wkCheck");
  await wait("file options",()=>document.querySelectorAll(".opSheet input:checked").length===4);
  await check("no auto-run",()=>!document.querySelector(".opResult .labCard"));
  await layout();
  await check("rules applied",()=>document.querySelector("#opForm [name=basis]").value==="gross"&&
    document.querySelector("#opForm [name=age]").value==="61"&&document.querySelector("#opForm [name=currency]").value==="AUD");
  if(await dom(()=>!!document.querySelector("#opForm .opRules:not([open])")))await click("#opForm .opRules>summary");
  await fill("#opForm [name=basis]","gross");
  await click("#opForm [name=confirmed]");
  await click("#opForm button[type=submit]");
  await wait("priorities",()=>document.querySelectorAll(".opResult .labCard").length===3);
  await check("loss and exposure",()=>[...document.querySelectorAll(".opResult .labCard strong")].map(n=>n.innerText).join("|")==="-210.00|320.00|250.00");
  await layout();
  await click(".opRaw>summary");await click(".opRaw details>summary");
  await check("original",()=>document.querySelector(".opRaw details table tbody").rows.length===28);
  if(await dom(()=>!!document.querySelector("#opForm .opRules:not([open])")))await click("#opForm .opRules>summary");
  await fill("#opForm [name=age]","100");
  await check("reconfirm",()=>!document.querySelector("#opForm [name=confirmed]").checked&&!document.querySelector(".opResult .labCard"));
  await click("#opForm [name=confirmed]");
  await click("#opForm button[type=submit]");
  await click(".opDelta summary");
  await check("rule delta",()=>document.querySelector(".opDelta tbody").rows.length===1&&
    document.querySelector(".opDelta tbody tr").cells[0].innerText==="L1"&&document.querySelector(".opResult").innerText.includes("4 → 3"));
  await layout();
  await click(".opWeekly");
  await wait("handoff",()=>document.querySelector("#weekly")?.open&&document.querySelector("#wkCompare")?.open&&
    document.querySelector("#weeklyInfo")?.innerText.includes("operating-trial"));
  await click("#modeAnalyze");
  await click('#sheetPicker input[value="0"]');
  await click("#readTables");
  await wait("pricing",()=>!!document.querySelector("#rawAsk")?.offsetWidth);
  await fill("#rawQuestion",width===390?"最近生意怎么样，哪些商品拖累了业绩？":"How is business doing?");
  await click("#rawAsk");
  await wait("recent",()=>document.querySelector("#rawReport")?.innerText.includes("595")&&document.querySelector("#rawReport")?.innerText.includes("875"));
  await check("paired dates",()=>/7 组同星期|7 matched weekdays/.test(document.querySelector("#rawReport").textContent));
  await send("DOM.setFileInputFiles",{nodeId,files:[path.join(folder,"prices.csv")]});
  await wait("csv",()=>!!document.querySelector("#rawAsk")?.offsetWidth);
  await check("local",()=>!document.querySelector("#rawMode"));
  await fill("#rawQuestion",draft);await click("#rawAsk");
  await wait("answer",()=>document.querySelector("#rawReport")?.innerText.includes("SeaGlass")&&
    document.querySelector("#rawReport").innerText.includes("17.00"));
  if(issue||localQuestions!==2)throw Error("boundary");
}
function finish(code){
  if(done)return;
  done=true;
  process.exitCode=code?1:0;
  const output=simulated?{width,simulated:localQuestions}:{width,active:2,exposures:4,localQuestions,fileChecks:4,rollingChecks:2};
  console.log(JSON.stringify(code?{stage,code:issue||code}:output));
  if(chrome.exitCode===null&&chrome.signalCode===null)chrome.kill();
}
const watchdog=setTimeout(()=>finish("watchdog"),135000);
chrome.once("error",()=>finish("launch"));
chrome.once("close",()=>{clearTimeout(watchdog);finish("closed");});
chrome.stdio[3].on("error",()=>finish("pipe"));
run().then(()=>finish()).catch(e=>finish(["assertion","dom","timeout","driver"].includes(e.message)?e.message:"test"));
