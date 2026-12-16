// Exercise the real shell. Delay completed responses at Chrome's network boundary.
const path = require("node:path");
module.exports = async function journey({send, dom, wait, delay, input, folder, origin, pwd, file, listen}) {
  let held, match, unsafe = false;
  const ensure = (ok, stage) => { if (!ok) throw Error(stage); };
  listen(message => {
    if (message.method === "Runtime.exceptionThrown") unsafe = true;
    if (message.method === "Network.requestWillBeSent") {
      const url = new URL(message.params.request.url);
      if (url.origin !== origin || url.pathname.startsWith("/workspace-api/")) unsafe = true;
    }
    if (message.method !== "Fetch.requestPaused") return;
    const {requestId, request, responseStatusCode} = message.params;
    if (match && match.test(new URL(request.url).pathname) && responseStatusCode>=200 && responseStatusCode<300) {
      held = requestId;
      match = null;
    } else send("Fetch.continueRequest",{requestId}).catch(() => { unsafe=true; });
  });
  await send("Network.enable");
  await send("Runtime.enable");
  await send("Page.addScriptToEvaluateOnNewDocument",{source:`
    new MutationObserver(() => {
      if (/sales_2026_sample|USD 600|analytics.sales_orders|2026-Q1/.test(document.body?.innerText || ""))
        window.sampleShown = true;
    }).observe(document,{childList:true,subtree:true,characterData:true});`});
  await send("Fetch.enable",{patterns:[{urlPattern:origin+"/product-api/*",requestStage:"Response"}]});
  if (file.endsWith("xlsx")) await send("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
  const pause = regex => { held=null; match=regex; };
  async function pending() {
    for (let i=0;i<200 && !held;i++) await delay(100);
    ensure(held,"no_delayed_response");
  }
  async function release() {
    await send("Fetch.continueRequest",{requestId:held});
    await delay(350);
  }
  const click = id => dom('document.getElementById('+JSON.stringify(id)+').click()');
  const value = id => dom('document.getElementById('+JSON.stringify(id)+').value');
  const shown = id => '!!document.getElementById("'+id+'")?.offsetWidth';
  const active = id => shown(id)+' && !document.getElementById("'+id+'").disabled';
  const preview = 'document.querySelector("#preview-result table")?.dataset.revision';
  const empty = '!document.querySelector("#report")?.offsetWidth && !document.querySelector("#preview-result table") && !document.querySelector("#choice")?.offsetWidth';
  const ready = 'document.getElementById("brief-status")?.dataset.state==="completed"';
  const answer = async id => wait(ready+" && "+preview+"==="+JSON.stringify(id),"answer");
  async function select(id, choice) {
    await dom('(()=>{const s=document.getElementById('+JSON.stringify(id)+'); s.value='+JSON.stringify(choice)+';s.dispatchEvent(new Event("change"))})()');
  }
  async function checkSurface() {
    ensure(!unsafe && await dom(`location.pathname==="/" && !window.sampleShown && !/sales_2026_sample|USD 600|analytics.sales_orders|2026-Q1/.test(document.body.innerText) &&
      document.documentElement.scrollWidth<=innerWidth+1`),"surface");
  }
  async function frame(step, info={}) {
    await checkSurface();
    console.log(JSON.stringify({step,...info}));
    if ((await input.next()).value!=="continue") throw Error("observer");
  }
  async function login(account) {
    await wait(active("demo-password"),"login");
    await dom('document.getElementById("demo-email").value='+JSON.stringify(account)+';document.getElementById("demo-password").value='+JSON.stringify(pwd)+';document.querySelector(".auth-pane .wide").click()');
    await wait(shown("open-datasets"),"overview");
    await checkSurface();
    await dom('location.hash="settings"');
    await wait(active("settings-locale"),"settings");
    await select("settings-locale","zh-CN");
    await dom('location.hash="overview"');
    await wait(shown("open-datasets"),"start");
    await click("open-datasets");
    await wait(active("create-project"),"source");
  }
  async function library() {
    await dom('location.hash="library"');
    await wait(active("dataset-file"),"library");
  }
  async function choose(filename) {
    await library();
    const {root}=await send("DOM.getDocument");
    const {nodeId}=await send("DOM.querySelector",{nodeId:root.nodeId,selector:"#dataset-file"});
    await send("DOM.setFileInputFiles",{files:[path.join(folder,filename)],nodeId});
    ensure(await dom(empty+" && !document.getElementById('revision-picker').value"),"old_content");
  }
  async function ask(text) {
    if (await dom(shown("dataset-file"))) {
      await wait(active("analyze-version"),"selected");
      await click("analyze-version");
    }
    await wait(active("question"),"question");
    await dom('document.getElementById("question").value='+JSON.stringify(text));
    await click("submit-brief");
  }
  async function reload() {
    const previous=await dom("performance.timeOrigin");
    await send("Page.reload",{ignoreCache:true});
    await wait("performance.timeOrigin!=="+previous+' && document.getElementById("create-project")?.disabled===false',"reload");
  }
  async function snapshot() {
    return dom(`(()=>{
      const el=id=>document.getElementById(id), txt=id=>el(id).innerText,
        field=name=>document.querySelector('[data-field="'+name+'"]').innerText,
        cell=(i,j)=>el("amounts").rows[i].cells[j].innerText;
      return {revision:el("revision-picker").value,source:txt("source"),task:el("report").dataset.task,
        proof:el("proof").textContent,caption:el("preview-result").querySelector("caption").innerText,
        redacted:[...el("preview-result").querySelectorAll("td")].every(td=>td.innerText==="•••")
          && el("preview-result").querySelectorAll("td").length===15,
        visible:[cell(0,0),cell(1,0),cell(0,1),cell(1,1),field("delta"),field("direction"),field("rate"),txt("currency")],
        lines:[cell(0,2),cell(1,2)],limited:txt("coverage").includes("全期未覆盖")};
    })()`);
  }
  async function signOut() {
    if (await dom(shown("menu"))) await click("menu");
    await click("sign-out");
    await wait(active("demo-password"),"logout");
  }
  const pick = async choice => {
    await library();
    await select("revision-picker",choice);
    await dom('location.hash="analysis"');
    await wait('location.hash==="#analysis" && !document.getElementById("analysis-page").hidden',"analysis");
  };
  const second=file.endsWith(".csv")?"next.xlsx":"next.csv";
  await send("Page.navigate",{url:origin+"/#login"});
  await login("owner@example.com");
  await click("create-project");
  await wait(active("dataset-file"),"project");
  const project=await value("project-picker");
  await choose(file);
  await click("upload-dataset");
  await ask("请帮我看看销售额环比");
  const a=await value("revision-picker");
  await answer(a);
  await frame(1,await snapshot());
  await reload();
  await answer(a);
  await frame(2,await snapshot());
  await ask("这两年销售额趋势");
  await wait(shown("choice"),"scope");
  await choose(second);
  await click("upload-dataset");
  await ask("全部月份销售额变化");
  await wait(shown("choice"),"confirm");
  ensure(await dom('document.getElementById("brief-status").innerText.includes("全期未覆盖")'),"scope_warning");
  await frame("before");
  const b=await value("revision-picker");
  ensure(a!==b && await dom('document.getElementById("revision-picker").options.length===3'),"versions");
  await click("accept");
  await answer(b);
  const other=await snapshot();
  await pick(a);
  await answer(a);
  await frame(3,{other,...await snapshot()});
  await choose(second);
  pause(/\/datasets$/);
  await click("upload-dataset");
  await pending();
  await choose("invalid.csv");
  await release();
  ensure(await dom(empty),"late_upload");
  await click("upload-dataset");
  await wait('document.getElementById("upload-result").innerText.includes("上传未完成")',"invalid");
  await reload();
  await wait(active("revision-picker"),"reselect");
  ensure(await dom(empty) && !(await value("revision-picker")),"reloaded_stale");
  await frame(4);
  pause(/\/preview$/);
  await pick(a);
  await pending();
  await pick(b);
  await answer(b);
  await release();
  await frame(5,await snapshot());
  pause(/\/briefs\/[a-f0-9-]+$/);
  await click("reopen");
  await pending();
  await pick(a);
  await answer(a);
  await release();
  await frame(6,await snapshot());
  pause(/\/briefs\/[a-f0-9-]+$/);
  await click("reopen");
  await pending();
  await signOut();
  await login("other@example.com");
  await release();
  ensure(await dom(empty+' && document.getElementById("project-picker").options.length===1 && !document.getElementById("revision-picker").options.length'),"other_account");
  await signOut();
  await login("owner@example.com");
  await select("project-picker",project);
  await wait(active("revision-picker"),"projects");
  await pick(a);
  await answer(a);
  await frame(7,await snapshot());
  await click("reopen");
  await wait('document.getElementById("session-error").innerText.includes("失效")',"revoke");
  await dom('location.hash="library"');
  ensure(await dom(empty),"revoked");
  await reload();
  ensure(await dom(empty+' && document.getElementById("project-picker").options.length===1'),"revoked_reload");
  await frame(8);
};
