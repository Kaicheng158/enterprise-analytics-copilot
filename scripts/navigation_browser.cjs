// Browser contract for the signed-in monthly profile. Observe rendered text and transport.
const path = require("node:path");
module.exports = async function journey({send,dom,wait,delay,folder,origin,pwd,file,narrow,locale,listen}) {
  const zh = locale === "zh-CN";
  let held, hold = false;
  let unsafe = false, asks = 0, regions = 0, resumes = 0;
  const assert = (ok,label) => { if (!ok) throw Error(label); };
  listen(({method,params}) => {
    if (method === "Fetch.requestPaused") {
      if (hold && !held) held = params.requestId;
      else send("Fetch.continueRequest",{requestId:params.requestId}).catch(()=>{unsafe=true;});
      return;
    }
    if (method === "Runtime.exceptionThrown") unsafe = true;
    if (method !== "Network.requestWillBeSent") return;
    const url = new URL(params.request.url);
    if (url.origin !== origin || url.pathname.startsWith("/workspace-api/")) unsafe = true;
    if (params.request.method === "POST") {
      if (url.pathname.endsWith("/briefs")) asks++;
      if (url.pathname.endsWith("/regions")) regions++;
      if (url.pathname.endsWith("/resume")) resumes++;
    }
  });
  await send("Runtime.enable");
  await send("Network.enable");
  await send("Emulation.setDeviceMetricsOverride",{width:narrow?390:1366,height:narrow?844:900,
    deviceScaleFactor:1,mobile:narrow});
  const id = key => 'document.getElementById('+JSON.stringify(key)+')';
  const visible = key => '!!'+id(key)+'?.offsetWidth';
  const ready = key => visible(key)+' && !'+id(key)+'.disabled';
  const label = key => dom(id(key)+'.innerText');
  const value = key => dom(id(key)+'.value');
  const contains = (key,word) => id(key)+'?.innerText.includes('+JSON.stringify(word)+')';
  const click = async key => {
    await wait(ready(key),key.replaceAll("-","_"));
    await dom(id(key)+'.click()');
  };
  async function type(key,text) {
    await dom('(()=>{const e='+id(key)+';e.value='+JSON.stringify(text)+';e.dispatchEvent(new Event("input"))})()');
  }
  const body = () => dom("document.body.innerText");
  async function capture(name) {
    if (!process.env.EAC_NAV_SCREENSHOTS) return;
    const {data} = await send("Page.captureScreenshot",{format:"png"});
    const destination = path.join(process.env.EAC_NAV_SCREENSHOTS,
      (narrow?"mobile-":"desktop-")+locale+"-"+name+".png");
    require("node:fs").writeFileSync(destination,Buffer.from(data,"base64"),{flag:"wx",mode:0o600});
  }
  async function surface() {
    assert(!unsafe,"network_or_script");
    assert(await dom("document.documentElement.scrollWidth<=innerWidth+1"),"overflow");
    const text = await body();
    assert(!/sales_2026_sample|USD 600|analytics.sales_orders|2026-Q1/.test(text),"sample");
    if (await dom('document.documentElement.lang==="en"')) {
      const strings = await dom('Array.from(document.querySelectorAll("input,button,select,a,textarea"),e=>e.offsetWidth?[e.placeholder,e.title,e.getAttribute("aria-label")].join(" "):"").join(" ")');
      // The XLSX fixture has a Chinese sheet name. Require the exact citation, including
      // its English UI labels, before excluding the user-provided token from the scan.
      let system = (text+strings).replaceAll("简体中文","").replaceAll("北仓","");
      if (file.endsWith(".xlsx") && await dom(visible("source"))) {
        const expected = file+" · Version 1 · 合成数据 · Row numbers include the header";
        assert(await label("source")===expected,"sheet_citation");
        system = system.replace(expected,"");
      }
      assert(!/\p{Script=Han}/u.test(system),"english_residue");
    }
  }
  async function frame(step) {
    await surface();
    console.log(JSON.stringify({step,asks,regions,resumes}));
  }
  async function page(name) {
    await wait(visible(name+"-page"),name);
    assert(await dom('document.querySelectorAll("#dataset-panel>section:not([hidden])").length===1'),"distinct");
    await surface();
  }
  async function go(name) {
    const selector=(narrow?".mobile-primary":"#navigation")+' a[href="#'+name+'"]';
    const a='document.querySelector('+JSON.stringify(selector)+')';
    assert(await dom('!!'+a+'?.offsetWidth'),"navigation");
    await dom(a+".click()");
    await page(name);
  }
  async function language(code) {
    await go("settings");
    await dom('(()=>{const s='+id("settings-locale")+';s.value='+JSON.stringify(code)+';s.dispatchEvent(new Event("change"))})()');
    assert(await dom("document.documentElement.lang")===(code),"locale");
    await surface();
  }
  async function reload(check) {
    const previous = await dom("performance.timeOrigin");
    await send("Page.reload",{ignoreCache:true});
    await wait("performance.timeOrigin!=="+previous+" && "+check,"reload");
  }
  async function login(account,invalid=false) {
    await wait(ready("demo-password"),"login");
    await type("demo-email", account);
    await type("demo-password", invalid ? pwd+"!" : pwd);
    await dom('document.querySelector(".auth-pane .wide").click()');
    if (!invalid) await page("overview");
  }
  async function logout() {
    await go("settings");
    await dom('document.querySelector("#settings-account button").click()');
    await wait(ready("demo-password"),"logout");
    await surface();
  }
  async function choose(name) {
    const {root}=await send("DOM.getDocument");
    const {nodeId}=await send("DOM.querySelector",{nodeId:root.nodeId,selector:"#dataset-file"});
    await send("DOM.setFileInputFiles",{files:[path.join(folder,name)],nodeId});
    await click("upload-dataset");
  }
  async function question(text) {
    await type("question",text);
    await click("submit-brief");
  }
  await send("Page.navigate",{url:origin+"/#register"});
  await wait(ready("demo-confirm"),"register");
  assert(await dom('document.documentElement.lang==="en" && !document.querySelector("select")'),"default");
  await surface();
  await dom('location.hash="login"');
  await wait('!document.getElementById("demo-confirm")',"signin");
  await login("owner@example.com",true);
  await wait('!!document.querySelector(".field-error")?.offsetWidth',"invalid_login");
  await surface();
  await login("owner@example.com");
  assert(await dom('!document.querySelector("header select") && !document.querySelector("nav a[href=\\"#account\\"]") && document.querySelectorAll("#navigation nav a small").length===4 && document.querySelectorAll(".mobile-primary a").length===4'),"nav");
  assert((await body()).includes("Synthetic"),"warning");
  await capture('overview');
  await frame(1);
  await dom('location.hash="account"');
  await page("settings");
  assert((await label("settings-account")).includes("Account"),"account");
  await language(locale);
  await reload(ready("settings-locale"));
  assert(await value("settings-locale")===locale,"remembered");
  await logout();
  assert((await body()).includes(zh?"登录":"Sign in"),"login_language");
  await send("Fetch.enable",{patterns:[{urlPattern:origin+"/product-api/v2/workspace",requestStage:"Response"}]});
  hold = true;
  await login("owner@example.com");
  await go("analysis");
  assert(await dom(visible("choose-data")+" && !"+visible("question")),"empty");
  await click("choose-data");
  await page("library");
  await dom('location.hash="source"');
  await page("library");
  await frame(2);
  await go("overview");
  await click("open-datasets");
  await page("library");
  assert((await value("project-name"))===(zh?"月度销售分析":"Monthly sales analysis"),"default_project");
  for (let i=0;i<150 && !held;i++) await delay(100);
  assert(held && await dom(id("create-project")+".disabled"),"pending_list");
  await type("project-name","North 北仓");
  await type("dataset-name","UAT sales");
  hold = false;
  await send("Fetch.continueRequest",{requestId:held});
  await send("Fetch.disable");
  await click("create-project");
  await wait(ready("dataset-file"),"create");
  await dom(id("dataset-file")+".focus()");
  assert(await dom('document.activeElement.id==="dataset-file" && document.activeElement.labels[0].innerText.includes('+
    JSON.stringify(zh?"选择合成":"Choose a synthetic")+') && getComputedStyle(document.activeElement.parentElement).outlineStyle!=="none"'),"file_label");
  assert((await label("file-name")).includes(zh?"未选择":"No file"),"file_hint");
  await choose("invalid.csv");
  try{
    await wait(contains("upload-result",zh?"上传未完成":"Upload failed"),"invalid_upload");
  }catch(error){
    // Only report closed categories, never the content of the upload or API response.
    const message=await label("upload-result").catch(()=>"");
    const reason=/validation|校验未完成/.test(message)?"parser":
      /unknown|未确认/.test(message)?"unknown":message?"other":"empty";
    console.error("invalid_upload",reason,unsafe?"unsafe":"observed");
    throw error;
  }
  await capture('library');
  await frame(3);
  await choose(file);
  await wait(ready("analyze-version"),"ready");
  const revision = await value("revision-picker");
  assert(revision && !await dom(visible("question")) && (await label("preview-result")).includes("•••"),"preview");
  await go("overview");
  await click("continue-analysis");
  await page("analysis");
  assert(!await dom(visible("dataset-file")) && (await label("selected")).includes(file),"context");
  await capture('analysis');
  await frame(4);
  await question(zh?"毛利率环比":"Compare profits");
  await wait(contains("brief-status",zh?"指标":"metric"),"metric");
  await surface();
  const scope = zh?"这两年的销售额趋势":"Show the sales trend for all months";
  await question(scope);
  await wait(ready("accept"),"scope");
  const other = zh?"en":"zh-CN";
  await language(other);
  await go("library");
  assert(await value("revision-picker")===revision && await value("project-name")==="North 北仓" &&
         await value("dataset-name")==="UAT sales" && await label("file-name")===file,"preservation");
  await go("analysis");
  assert(await value("question")===scope && (await label("brief-status")).includes(zh?"full period":"全期未覆盖"),"pending");
  await language(locale);
  await go("analysis");
  const prompt=await label("brief-status");
  assert(prompt.includes("2025-11") && prompt.includes("2025-12") && asks===2 && !regions,"confirmation");
  await frame(5);
  await click("accept");
  await wait(visible("report"),"report");
  await wait(ready("region-question"),"followup");
  await dom('document.querySelector("#report details").open=true');
  const parent=await dom(id("report")+".dataset.task");
  const report=await label("report");
  assert(["2025-11","2025-12","2130.00","1415.00","-715.00","USD",zh?"下降":"decreased",revision].every(v=>report.includes(v)),"amounts");
  assert(asks===3 && !regions && !resumes,"parent_once");
  await frame(6);
  await type("region-question",zh?"哪个地区拖累了销售":"Which region dragged down sales?");
  await click("region-submit");
  await wait(visible("region-table"),"regions");
  const task=await dom(id("region-answer")+".dataset.task");
  await dom('document.querySelector("#region-answer details").open=true');
  const result=await label("region-answer");
  assert([parent,task,"East","West","-715.00 = -720.00 + 5.00 USD",zh?"不能推断因果":"do not establish cause"].every(v=>result.includes(v)),"sum");
  await language(other);
  await go("analysis");
  assert((await label("region-limit")).includes(zh?"cause":"因果") &&
         (await label("finding")).includes(zh?"decreased":"下降"),"translation");
  await language(locale);
  await go("analysis");
  await reload(visible("region-table"));
  assert(await value("revision-picker")===revision && await dom(id("report")+".dataset.task")===parent &&
         await dom(id("region-answer")+".dataset.task")===task && asks===3 && regions===1 && !resumes,"same_tasks");
  await capture('report');
  await frame(7);
  await logout();
  await login("other@example.com");
  await go("library");
  await wait(ready("create-project"),"other");
  assert(await dom('document.getElementById("project-picker").options.length===1 && !document.getElementById("revision-picker").value && !document.getElementById("region-table")'),"identity");
  assert(!(await body()).includes("北仓"),"name");
  await frame(8);
};
