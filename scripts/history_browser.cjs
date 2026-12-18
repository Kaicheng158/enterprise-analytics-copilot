// H1 observes the real app and pauses a response only after the server has sent it.
module.exports = async function journey({send,dom,wait,delay,input,origin,pwd,history,listen}) {
  const {pid,revision,second,parents,children,hashes,expected,fmt} = history;
  const zh = fmt === "xlsx";
  const check = (ok,stage) => { if (!ok) throw Error(stage); };
  let unsafe = false, held = null;
  listen(({method,params}) => {
    if (method === "Runtime.exceptionThrown") unsafe = true;
    if (method === "Fetch.requestPaused") {
      if (params.responseStatusCode === 200 && !held) held=params.requestId;
      else send("Fetch.continueRequest",{requestId:params.requestId}).catch(()=>{unsafe=true;});
    }
    if (method === "Network.requestWillBeSent") {
      const url = new URL(params.request.url);
      if (url.origin!==origin || url.pathname.startsWith("/workspace-api/") ||
          (url.pathname.startsWith("/product-api/") && params.request.method!=="GET")) unsafe=true;
    }
  });
  await send("Network.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride",{width:zh?390:1366,height:zh?844:900,
    deviceScaleFactor:1,mobile:zh});
  const q = JSON.stringify;
  const el = id => 'document.getElementById('+q(id)+')';
  const active = id => '!!'+el(id)+'?.offsetWidth && !'+el(id)+'.disabled';
  const task = id => el(id)+'?.dataset.task';
  const text = id => dom(el(id)+'.textContent');
  const click = async id => {
    await wait(active(id),id.replaceAll("-","_"));
    await dom(el(id)+".click()");
  };
  const page = async id => {
    await dom("location.hash="+q(id));
    await wait(active(id+"-page"),id);
  };
  async function select(id,value) {
    await wait(active(id), "picker");
    await dom('(()=>{const s='+el(id)+';s.value='+q(value)+';s.dispatchEvent(new Event("change"))})()');
  }
  async function frame(step) {
    check(!unsafe && await dom("document.documentElement.scrollWidth<=innerWidth+1"),"surface");
    console.log(JSON.stringify({step}));
  }
  async function login(account) {
    await wait(active("demo-password"),"login");
    await dom(el("demo-email")+".value="+q(account)+";"+el("demo-password")+".value="+q(pwd)+
      ';document.querySelector(".auth-pane .wide").click()');
    await wait(active("open-datasets"),"overview");
    await page("settings");
    await select("settings-locale",zh?"zh-CN":"en");
    await page("library");
    await wait(active("create-project"),"projects");
  }
  async function logout() {
    await page("settings");
    await dom('document.querySelector("#settings-account button").click()');
    await wait(active("demo-password"),"logout");
  }
  async function choose(reopenLatest=false) {
    await select("project-picker",pid);
    await select("revision-picker",revision);
    await click("analyze-version");
    if (reopenLatest) await click("reopen");
    await wait(task("region-answer")+"==="+q(children[2]),"latest");
    check(await dom(task("report"))===parents[3],"wrong_latest");
  }
  async function order(name,ids) {
    await wait(active(name+"-"+(ids.length-1)),"history_page");
    const tasks=await dom('Array.from(document.querySelectorAll("#'+name+'-list button"),b=>b.dataset.task)');
    check(q(tasks)===q(ids),"order");
    check((await text(name+"-list")).includes("UTC"),"time");
  }
  async function verifyPair() {
    await wait(task("region-answer")+"==="+q(children[0]),"child");
    check(await dom(task("report"))===parents[0],"parent");
    const proof=await text("region-proof");
    check([revision,parents[0],children[0],...hashes].every(v=>proof.includes(v)),"receipts");
    const rows=await dom('Array.from(document.querySelectorAll("#region-table tbody tr"),r=>Array.from(r.cells,c=>c.textContent))');
    check(q(rows)===q(expected.rows.map(([n,a,b,d,x,y])=>[n,a,b,d,x+" / "+y])),"region_rows");
    check((await text("region-equation")).startsWith(expected.delta+" = "),"delta");
  }

  await send("Page.navigate",{url:origin+"/#login"});
  await login("owner@example.com");
  await choose();
  await frame(1);
  check((await text("brief-history")).includes(zh?"历史月报":"Brief history"),"language");
  await click("brief-history");
  await order("brief-history",parents.slice(1).reverse());
  await click("brief-history-more");
  await order("brief-history",parents.slice().reverse());
  await frame(2);
  await click("brief-history-3");
  await wait(task("report")+"==="+q(parents[0]),"old_parent");
  const amounts=await text("amounts");
  check([...expected.months,...expected.amounts].every(s=>amounts.includes(s)) &&
    (await text("proof")).includes(revision) && (await text("source")).includes("sales."+fmt) &&
    (await text("source")).includes(zh?"修订 1":"Version 1") && !await dom(task("region-answer")),"source");
  await frame(3);
  check((await text("region-history")).includes(zh?"追问记录":"Follow-ups"),"child_language");
  await click("region-history");
  await order("region-history",[children[1],children[0]]);
  await click("region-history-1");
  await verifyPair();
  await frame(4);
  const start=await dom("performance.timeOrigin");
  await send("Page.reload",{ignoreCache:true});
  await wait("performance.timeOrigin!=="+start,"reload");
  await verifyPair();
  await frame(5);

  await send("Fetch.enable",{patterns:[{urlPattern:origin+"/product-api/*/briefs/history",requestStage:"Response"}]});
  await click("brief-history");
  for (let i=0; i<250 && !held; i++) await delay(100);
  check(held,"pause");
  await page("library");
  await select("revision-picker",second);
  await click("analyze-version");
  await wait(el("brief-status")+'.dataset.state==="empty"',"empty");
  await send("Fetch.continueRequest",{requestId:held});
  await delay(500);
  await send("Fetch.disable");
  check(await dom(el("revision-picker")+".value")===second && (await text("selected")).includes(zh?"修订 2":"Version 2") &&
    !await dom(task("report")) && !await dom(task("region-answer")) && !(await text("brief-history-list")),"late");
  await frame(6);
  await logout();
  await login("other@example.com");
  check(await dom(el("project-picker")+".options.length===1") &&
    !/History test|sales\.|岭南|西北/.test(await text("dataset-panel")) && !await dom(task("report")),"leak");
  await logout();
  await login("owner@example.com");
  await choose(true);
  await frame(7);
  check((await input.next()).value==="revoked","revoke");
  await click("brief-history");
  await wait('!document.getElementById("brief-history") && !document.getElementById("report").dataset.task',"denied");
  check(!(await text("proof")) && !(await text("amounts")) && !await dom(task("region-answer")),"revoked");
  await frame(8);
};
