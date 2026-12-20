// D1 controls only the fresh offline test profile created by monthly_brief_browser.
const fs=require("node:fs"), path=require("node:path");
module.exports=async ({send,dom,wait,delay,origin,pwd,studio,listen})=>{
  const {narrow,files}=studio;
  let error=false,external=false,paused,writes=0;
  listen(({method,params})=>{
    if(method==="Network.requestWillBeSent"&&params.request.method==="POST"&&
       new URL(params.request.url).pathname.endsWith("/datasets"))writes++;
    if(method==="Fetch.requestPaused")paused=params.requestId;
    if(method==="Runtime.exceptionThrown")error=true;
    if(method==="Network.requestWillBeSent" && /^https?:/.test(params.request.url)
        && new URL(params.request.url).origin!==origin)external=true;
  });
  for(const name of ["Runtime","Page","Network"])await send(name+".enable");
  await send("Emulation.setDeviceMetricsOverride",{width:narrow?390:1410,height:narrow?844:910,
    mobile:narrow,deviceScaleFactor:1});
  const sel=(a,i)=>'[data-action="'+a+'"]'+(i===undefined?"":'[data-i="'+i+'"]');
  const query=s=>"document.querySelector("+JSON.stringify(s)+")";
  const idle='document.querySelector("#app") && !document.body.classList.contains("loading")';
  let target="";
  const ready=async (s,test="true")=>{
    target=s;
    await wait(idle+" && "+query(s)+" && ("+test+")","ready");
  };
  const click=async s=>{await ready(s);await dom(query(s)+".click()");};
  const act=(a,i)=>click(sel(a,i));
  const enter=async(s,v)=>dom("(()=>{let b="+query(s)+";b.value="+JSON.stringify(v)+";b.dispatchEvent(new Event('input',{bubbles:true}));})()");
  const check=async (test,name)=>{
    if(!await dom(test))throw Error(name);
  };
  const step=async name=>{
    await check("document.documentElement.scrollWidth<=innerWidth+1","overflow");
    if(error||external)throw Error(error?"exception":"external");
    console.log(JSON.stringify({step:name}));
  };
  const shot=async name=>{
    if(studio.shots)fs.writeFileSync(path.join(studio.shots,(narrow?"zh":"en")+name+".png"),
      Buffer.from((await send("Page.captureScreenshot")).data,"base64"));
  };
  try {
    if(narrow)await send("Page.addScriptToEvaluateOnNewDocument",{
      source:`if(location.origin===${JSON.stringify(origin)} && !localStorage.getItem("analytics-ui-locale-v41"))
        localStorage.setItem("analytics-ui-locale-v41","zh-CN")`});
    await send("Page.navigate",{url:origin+"/studio/"});
    await ready("#demo-email");
    await enter("#demo-email","owner@example.com");
    await enter("#demo-password",pwd);
    await click(".auth-pane>.wide");
    await act("create");
    await enter("#name","Test");
    await click("#save");
    await ready("#file");
    await shot("library");
    if(studio.headers){
      const set=async (id,v)=>dom(`(()=>{const el=document.getElementById("${id}");el.value="${v}";el.dispatchEvent(new Event("change",{bubbles:true}));})()`);
      for(const [index,file] of files.entries()){
        const i=index-studio.measures-(studio.basis?4:0);
        await dom('document.querySelector("#file").value=""');
        const tree=await send("DOM.getDocument");
        const {nodeId}=await send("DOM.querySelector",{nodeId:tree.root.nodeId,selector:"#file"});
        await send("DOM.setFileInputFiles",{nodeId,files:[file]});
        if(studio.basis&&index<4){
          await ready("#map2");
          await set("map2","due");
          await set("currency","USD");
          await check('document.querySelector("#confirm").disabled',"basis");
          const hint=await dom('document.querySelector("#mapHelp").innerText');
          const words=narrow?[/量级/,/量级/,/币种/,/角色/]:[/scale/,/scale/,/Unsupported/,/role/];
          if(!words[index].test(hint))throw Error("basis hint");
          await dom('document.querySelector("#upload").dispatchEvent(new Event("submit",{cancelable:true}))');
          await check('document.querySelector("dialog").open',"basis retained");
          await act("close");
          if(writes!==0)throw Error("basis upload");
          if(index===3)await step("basis");
          continue;
        }
        if(i<0){
          await ready("#map1");
          await check('!document.querySelector("#map1").value',"no amount default");
          await set("map1","revenue");
          await set("currency","USD");
          await check('document.querySelector("#confirm").disabled',"incompatible");
          const label=await dom('document.querySelector("#mapHelp").innerText');
          if(!label.includes(narrow?"不能用作":"cannot be used"))throw Error("measure hint");
          await dom('document.querySelector("#upload").dispatchEvent(new Event("submit",{cancelable:true}))');
          await check('document.querySelector("dialog").open',"retained");
          await act("close");
          if(writes!==0)throw Error("incompatible upload");
          continue;
        }
        await ready("#map2");
        const selected=["due","due","paid","paid","paid","due","paid"][i];
        if(i>=5)await check('!document.querySelector("#map2").value&&!document.querySelector("#currency").value',"ambiguity");
        await set("map2",selected);
        await set("currency",i===4?"EUR":"USD");
        if(i<5){
          await check('document.querySelector("#confirm").disabled',"reject");
          const label=await dom('document.querySelector("#mapHelp").innerText');
          const match=narrow?[/不支持/,/角色/,/角色/,/币种/,/币种/]:[/Unsupported/,/role/,/role/,/Currency/,/Currency/];
          if(!match[i].test(label))throw Error("hint");
          // Bypass the disabled button to exercise the submit handler independently.
          await dom('document.querySelector("#upload").dispatchEvent(new Event("submit",{cancelable:true}))');
          await check('document.querySelector("dialog").open',"retained");
          await act("close");
          if(i===4){
            if(writes!==0)throw Error("upload");
            await step("conflicts");
          }
        }else{
          await click("#confirm");
          await ready("#file",'document.querySelectorAll("main .archiveItem").length==='+String(i-4));
        }
      }
      if(writes!==2)throw Error("uploads");
      await step("unknown");
      await act("pair");
      await ready("#orders");
      await dom('document.querySelector("#orders").selectedIndex=1;document.querySelector("#settlements").selectedIndex=2');
      await click("#match");
      await ready(".pairReport");
      await check('document.querySelector(".pairReport h2").innerText.includes("-0.01")',"amount");
      await step("direction");
      return;
    }
    for(const [index,file] of files.entries()){
      const tree=await send("DOM.getDocument");
      const {nodeId}=await send("DOM.querySelector",{nodeId:tree.root.nodeId,selector:"#file"});
      await send("DOM.setFileInputFiles",{nodeId,files:[file]});
      await ready("dialog[open] #currency");
      if(origin.endsWith(":8836"))await check('!document.querySelector("#currency").value && document.querySelector("#confirm").disabled && document.querySelectorAll(".map-field").length===4',"unit");
      await dom('document.querySelector("#currency").value="USD";document.querySelector("#currency").dispatchEvent(new Event("change",{bubbles:true}))');
      await click("dialog[open] #confirm");
      if(studio.pair){
        await ready("#file",'document.querySelectorAll("main .archiveItem").length==='+String(index+1));
        continue;
      }
      await ready("#goal");
      await check('document.querySelector("main").innerText.includes("V'+(index+1)+'")',"version");
      if(!index){await act("home");await ready("#file");}
    }
    if(studio.pair){
      await act("pair");
      await ready("#orders");
      await dom('document.querySelector("#orders").selectedIndex=1;document.querySelector("#settlements").selectedIndex=1');
      await click("#match");
      await check('!!document.querySelector("#pairMessage").innerText',"same");
      await dom('document.querySelector("#settlements").selectedIndex=2');
      await click("#match");
      await ready(".pairReport");
      await check('document.querySelectorAll(".pairRows tbody tr").length===4 && document.querySelector(".pairReport h2").innerText.includes("-1.01")',"amount");
      await step("pair");
      await act("history");
      await ready("#reader .pairReport");
      await enter("#search","001");
      await act("resume");
      await ready(".sheet .pairReport");
      const oldTime=await dom("performance.timeOrigin");
      await send("Page.reload",{ignoreCache:true});
      await ready(".pairReport","performance.timeOrigin!=="+oldTime);
      await check('document.querySelectorAll(".pairReport details").length===2',"sources");
      await step("history");
      return;
    }
    await act("versions");
    await ready("dialog[open] .archiveItem");
    await dom('[...document.querySelectorAll("dialog .archiveItem")].find(b=>b.textContent.includes("V1")).click()');
    await ready("#goal",'document.querySelector("main").innerText.includes("V1")');
    await step("upload");
    await act("goal",0);
    await act("begin");
    await ready(".sheet .surface");
    await check('document.querySelector(".big").innerText.includes("1,415.00")',"amount");
    await act("proof");
    await ready("dialog[open] table");
    await check('document.querySelector("dialog").innerText.includes("410.00") && document.querySelectorAll("dialog tbody tr").length===3',"table");
    await act("close");
    await step("insights");
    await act("copilot");
    await ready("#entry");
    await click(".chips button");
    await ready(".heat");
    await act("cell","2:1");
    await ready(".heat .selected");
    await enter("#entry",narrow?"上个月呢":"Previous month");
    await act("send");
    await ready("#log2");
    await check('document.querySelector("#log2").innerText.includes("1,130.00")',"inherit");
    await check('document.querySelector("#entry").getBoundingClientRect().bottom<=(innerWidth<=550?document.querySelector("nav").getBoundingClientRect().top:innerHeight)',"compose");
    await shot("board");
    await step("linked");
    await act("fold");
    await ready(".float");
    await act("copilot");
    await act("expand");
    await ready(".expanded .talk");
    await act("expand");
    await act("rounds");
    await click("dialog "+sel("jump",1));
    await ready(".heat");
    await check('document.querySelectorAll(".msgs .bot").length===3',"rounds");
    await step("rounds");
    await act("cell","2:1");
    await act("pin");
    await act("tab","report");
    await ready(".reportGrid article");
    await check('document.querySelector("article").innerText.includes("West")',"pin");
    await act("restore",0);
    await ready(".heat .selected");
    await act("remove",0);
    await ready(sel("pin"));
    await step("report");
    await enter("#entry",narrow?"对比两版销售额":"Compare versions");
    await act("send");
    await click("dialog[open] "+sel("peer"));
    await ready("#log3");
    await check('document.querySelector(".big").innerText.includes("+300.15")',"revision");
    await act("proof");
    await ready("dialog[open] table");
    await check('document.querySelectorAll("dialog code").length===2',"receipts");
    await act("close");
    await act("pin");
    await ready(sel("remove"));
    await step("compare");
    await act("history");
    await ready("#search");
    await enter("#search","710.15");
    await check('document.querySelector(".match").innerText.includes("710.15")',"number");
    await dom('let filter=document.querySelector("#filter");filter.selectedIndex=1;filter.dispatchEvent(new Event("change",{bubbles:true}))');
    await act("section",2);
    await ready("#reader #log3");
    await act("section",0);
    await ready("#reader article");
    await shot("history");
    await step("history");
    await act("resume");
    await ready("#entry");
    const before=await dom("performance.timeOrigin");
    await send("Page.reload",{ignoreCache:true});
    await ready("#entry","performance.timeOrigin!=="+before);
    await check('document.querySelector(".big").innerText.includes("300.15") && document.querySelectorAll(".msgs .bot").length===4',"resume");
    await act("tab","insights");
    await ready(".sheet .chart g");
    await dom('document.querySelector("g[data-action]").focus()');
    await send("Input.dispatchKeyEvent",{type:"keyDown",key:"Enter",code:"Enter",windowsVirtualKeyCode:13});
    await send("Input.dispatchKeyEvent",{type:"keyUp",key:"Enter",code:"Enter",windowsVirtualKeyCode:13});
    await ready("#entry",'document.querySelector("#month").value==="0"');
    // Hold a successful evidence response past a navigation boundary.
    await send("Fetch.enable",{patterns:[{urlPattern:"*/studio/*",resourceType:"Fetch",requestStage:"Response"}]});
    await act("proof");
    for(let i=0;i<240&&!paused;i++)await delay(100);
    if(!paused)throw Error("intercept");
    await dom('document.querySelector(\'[data-action="home"]\').click()');
    await send("Fetch.disable");
    await ready("#file");
    await check('!document.querySelector("dialog[open],.surface,#entry")',"stale");
    await act("sample",0);
    await click("dialog[open] #confirm");
    await ready("#goal");
    await check('document.querySelector("main").innerText.includes("72")',"sample");
    if(studio.review){
      await act("goal",0);
      await act("begin");
      await ready(".sheet .periodReview details");
      await check('document.querySelector(".periodReview").textContent.includes("2023-01") && document.querySelector(".periodReview").textContent.includes("2024-12")',"period");
      await act("copilot");
      await ready("#entry");
      await enter("#entry",narrow?"有反例吗":"Check counterexamples");
      await act("send");
      await ready("#log1 .periodReview details[open]");
      await act("pin");
      await act("tab","report");
      await ready(".reportGrid .periodReview");
    }
    await act("settings");
    await act("logout");
    await ready("#demo-email");
    await check('!document.body.innerText.includes("300.15")',"leak");
    await step("isolation");
  }catch(e){
    await shot("failure");
    console.error("stage",target,/^[a-z_ ]+$/.test(e.message)?e.message:"driver",error,external);
    throw e;
  }
};
