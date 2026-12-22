// L1 observes the real app and pauses a response only after the server has sent it.
module.exports = async function journey({send,dom,wait,delay,origin,pwd,retention,listen}) {
  const {pid,revision,second,parent,child,hashes,fmt} = retention;
  const zh = fmt === "xlsx";
  const check = (ok,stage) => { if (!ok) throw Error(stage); };
  let writes = 0;
  const historyURL=origin+"/product-api/v2/projects/"+pid+"/datasets/"+revision+"/briefs/history";
  let unsafe = false, held = null;
  let lastResponse=0, failures=0, matches=0;
  const start=Date.now();
  listen(({method,params}) => {
    if (method === "Network.responseReceived") {
      lastResponse=params.response.status;
      if(lastResponse>=400)failures++;
    }
    if (method === "Runtime.exceptionThrown") unsafe = true;
    if (method === "Fetch.requestPaused") {
      if (params.request.url===historyURL && params.request.method==="GET"
          && params.responseStatusCode===200 && !held) {
        held=params.requestId;
        matches++;
      }
      else send("Fetch.continueRequest",{requestId:params.requestId}).catch(()=>{unsafe=true;});
    }
    if (method === "Network.requestWillBeSent") {
      const url = new URL(params.request.url);
      if (url.pathname.endsWith("/retention/"+revision) && params.request.method==="POST" && url.origin===origin) {
        writes++;
        return;
      }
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
    try {
      await wait(active(id+"-page"),id);
    } catch (error) {
      const state=await dom('({requested:location.hash==='+q("#"+id)+
        ',cleared:!!document.querySelector("#access-stopped"),masked:document.documentElement.inert,'+
        'hidden:document.hidden,routePresent:!!'+el(id+"-page")+'})').catch(()=>null);
      console.error(JSON.stringify({stage:"route",elapsed:Date.now()-start,writes,matches,
        failures,lastResponse,unsafe,state}));
      throw error;
    }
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
  const inState = state=>'document.querySelector("#retention [data-state='+state+']")';
  const action = name=>'document.querySelector("#retention [data-action='+name+']")';
  const press = async name => {
    await wait("!!"+action(name),"action_"+name);
    await dom(action(name)+".click()");
  };
  async function reload(state) {
    const start = await dom("performance.timeOrigin");
    await send("Page.reload",{ignoreCache:true});
    await wait("performance.timeOrigin!=="+start+" && !!"+inState(state),"refresh");
    await wait(active("revision-picker"),"versions");
    check(!await dom("Array.from("+el("revision-picker")+".options).some(o=>o.value==="+q(revision)+")"),"old_option");
  }
  async function empty() {
    check(!await dom(task("report")) && !await dom(task("region-answer")) &&
      !await dom('document.querySelectorAll("#brief-history,#region-history,.verified-bars,#region-proof").length') &&
      !await text("preview-result") && !await text("proof") && !await text("amounts") &&
      !await dom("JSON.stringify(sessionStorage).includes("+q(revision)+")"),"residue");
  }
  async function redacted(id,version) {
    const preview=await text("preview-result");
    check(await dom(el("preview-result")+".firstElementChild.dataset.revision")===id &&
      preview.includes("sales."+fmt) && preview.includes((zh?"修订 ":"Version ")+version) &&
      preview.includes("•••") && !/岭南|西北|湾区|南岸|北城/.test(preview),"preview");
  }
  await send("Page.navigate",{url:origin+"/#login"});
  await login("owner@example.com");
  await select("project-picker",pid);
  await select("revision-picker",revision);
  await click("analyze-version");
  await wait(task("region-answer")+"==="+q(child),"child");
  check(await dom(task("report"))===parent,"parent");
  const proof=await text("region-proof");
  check([revision,parent,child,...hashes].every(x=>proof.includes(x)) &&
    (await text("region-equation")).startsWith("-715.00 = "),"receipts");
  await click("view-chart");
  await wait(active("regional-chart"),"chart");
  await page("library");
  check((await text("retention")).includes(revision), "version");
  await redacted(revision,1);
  await frame(1);
  await press("delete");
  const message=await text("retention");
  check((zh?["不可恢复","配额","审计","备份","确认删除"]:["cannot be undone","quota","Audit","backups","Confirm deletion"])
    .every(x=>message.includes(x)),"scope");
  await click("retention-cancel");
  await page("analysis");
  check(await dom(task("region-answer"))===child && writes===0,"cancel");
  await frame(2);
  await send("Fetch.enable",{patterns:[{urlPattern:historyURL,requestStage:"Response"}]});
  await click("brief-history");
  for (let i=0; i<250 && !held; i++) await delay(100);
  check(held && matches===1 && !writes,"pause");
  await page("library");
  await press("expire");
  await click("retention-confirm");
  await wait("!!"+inState("expired"),"expiry");
  await empty();
  await frame(3);
  await send("Fetch.continueRequest",{requestId:held});
  await delay(600);
  await send("Fetch.disable");
  await empty();
  await frame(4);
  await reload("expired");
  check((await text("retention")).includes(zh?"已过期":"Expired") && writes===1,"expired");
  await empty();
  await frame(5);
  await press("delete");
  await click("retention-confirm");
  await wait("!!"+inState("deleting"),"deleting");
  await reload("deleting");
  check((await text("retention")).includes(zh?"待清理":"Cleanup pending") && writes===2,"pending");
  await frame(6);
  await press("retry");
  await wait("!!"+inState("deleted"),"deleted");
  await reload("deleted");
  check((await text("retention")).includes(zh?"配额已释放":"Quota released") && writes===3,"deleted");
  await empty();
  await frame(7);
  await select("revision-picker",second);
  await wait(active("analyze-version"),"sibling");
  await redacted(second,2);
  await logout();
  await login("other@example.com");
  check(await dom(el("project-picker")+".options.length===1") &&
    !/sales\.|岭南|西北|南岸/.test(await text("dataset-panel")) &&
    !(await text("dataset-panel")).includes(revision) && writes===3,"account");
  await frame(8);
};
