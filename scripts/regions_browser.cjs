// Real Workspace journey, including refresh and a delayed child read after a file switch.
const path = require("node:path");
module.exports = async function regional({send,dom,wait,delay,folder,origin,pwd,file,question,listen,missing}) {
  let unsafe = false, pause = false, held = null;
  listen(event => {
    if (event.method === "Network.requestWillBeSent") {
      const url = new URL(event.params.request.url);
      if (url.origin !== origin || url.pathname.startsWith("/workspace-api/")) unsafe = true;
    }
    if (event.method === "Runtime.exceptionThrown") unsafe = true;
    if (event.method !== "Fetch.requestPaused") return;
    const {requestId,request,responseStatusCode} = event.params;
    if (pause && request.method === "GET" && responseStatusCode === 200 &&
        /\/regions\/[0-9a-f-]+$/.test(request.url)) {
      pause = false;
      held = requestId;
    } else send("Fetch.continueRequest",{requestId}).catch(() => {unsafe=true;});
  });
  await send("Network.enable");
  await send("Runtime.enable");
  await send("Fetch.enable",{patterns:[{urlPattern:origin+"/product-api/*",requestStage:"Response"}]});
  if (file.endsWith(".xlsx")) await send("Emulation.setDeviceMetricsOverride",
    {width:390,height:844,deviceScaleFactor:1,mobile:true});
  const by = id => 'document.getElementById("'+id+'")';
  const active = id => '!!'+by(id)+'?.offsetWidth && !'+by(id)+'.disabled';
  async function click(id) {
    await wait(active(id),id.replaceAll("-","_"));
    await dom(by(id)+".click()");
  }
  async function select(filename) {
    const {root}=await send("DOM.getDocument");
    const {nodeId}=await send("DOM.querySelector",{nodeId:root.nodeId,selector:"#dataset-file"});
    await send("DOM.setFileInputFiles",{files:[path.join(folder,filename)],nodeId});
  }
  await send("Page.navigate",{url:origin+"/#login"});
  await wait(active("demo-password"),"login");
  await dom(by("demo-email")+'.value="owner@example.com";'+by("demo-password")+
            '.value='+JSON.stringify(pwd)+';document.querySelector(".auth-pane .wide").click()');
  await click("open-datasets");
  await click("create-project");
  await wait(active("dataset-file"),"project");
  await select(file);
  if (missing) await dom('(()=>{const e=document.getElementById("dataset-schema");'+
    'e.value=JSON.stringify(JSON.parse(e.value).slice(1));e.dispatchEvent(new Event("input"))})()');
  await click("upload-dataset");
  await wait(active("question"),"ready");
  await dom(by("question")+'.value="销售额环比"');
  await click("submit-brief");
  await wait(active("region-question"),"parent");
  await dom(by("region-question")+".value="+JSON.stringify(question));
  await click("region-submit");
  const done = '!!document.getElementById("region-table")?.offsetWidth';
  const snapshot = () => dom(`(()=>{
    const el=id=>document.getElementById(id), text=id=>el(id).innerText;
    return {parent:el("report").dataset.task, revision:el("revision-picker").value,
      parentProof:el("proof").textContent,
      totals:Array.from(el("amounts").rows,r=>[r.cells[0].innerText,r.cells[1].innerText]),
      delta:document.querySelector('[data-field="delta"]').innerText, currency:text("currency"),
      status:text("region-status"), task:el("region-answer").dataset.task,
      ...(el("region-table") ? {
        finding:text("region-finding"), equation:text("region-equation"), limit:text("region-limit"),
        headers:Array.from(el("region-table").tHead.rows[0].cells,c=>c.innerText),
        rows:Array.from(el("region-table").tBodies[0].rows,r=>Array.from(r.cells,c=>c.innerText)),
        proof:el("region-proof").textContent
      } : {}), fits:document.documentElement.scrollWidth<=innerWidth+1};
  })()`);
  await wait(missing ? by("region-status")+'.innerText.includes("没有地区列")' : done,"child");
  const result = await snapshot();
  if (!missing) {
    const before = await dom("performance.timeOrigin");
    await send("Page.reload",{ignoreCache:true});
    await wait("performance.timeOrigin!=="+before+" && "+done,"refresh");
    result.reopened = JSON.stringify(result) === JSON.stringify(await snapshot());
    pause = true;
    await click("reopen");
    for (let i=0;i<300 && !held;i++) await delay(100);
    if (!held) throw Error("not_held");
    await select("other."+file.split(".").pop());
    await send("Fetch.continueRequest",{requestId:held});
    await delay(400);
    result.cleared = await dom('!document.getElementById("regions") && document.getElementById("report").hidden && !document.getElementById("revision-picker").value');
  }
  if (unsafe) throw Error("unsafe");
  console.log(JSON.stringify(result));
};
