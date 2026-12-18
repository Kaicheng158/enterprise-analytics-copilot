// V1 observes real DOM, keyboard actions, requests and the H1 task identities.
module.exports = async function journey({send,dom,wait,delay,input,origin,pwd,views,listen}) {
  const {pid,fmt,cases:[a,b,c]} = views;
  const zh = fmt==="xlsx", q=JSON.stringify;
  const el = key => 'document.getElementById('+q(key)+')';
  const task = key => el(key)+'?.dataset.task';
  const active = key => '!!'+el(key)+'?.offsetWidth && !'+el(key)+'.disabled';
  const visible = key => el(key)+".checkVisibility({contentVisibilityAuto:true})";
  const text = key => dom(el(key)+'.textContent');
  const assert = (ok,name) => { if (!ok) throw Error(name); };
  let unsafe=false, held=null, regionRequests=0;
  const reads=[];
  listen(({method,params})=>{
    if (method==="Runtime.exceptionThrown") {
      const d=params.exceptionDetails;
      console.error("script_error",d.lineNumber,d.columnNumber);
      unsafe=true;
    }
    if (method==="Network.requestWillBeSent") {
      const url=new URL(params.request.url);
      if (url.origin!==origin || (url.pathname.startsWith("/product-api/") && params.request.method!=="GET"))
        unsafe=true;
      if (url.pathname.includes("/briefs/")) reads.push(url.pathname);
      if (url.pathname.includes("/regions")) regionRequests++;
    }
    if (method==="Fetch.requestPaused") {
      if (!held && params.responseStatusCode===200) held=params.requestId;
      else send("Fetch.continueRequest",{requestId:params.requestId}).catch(()=>{unsafe=true;});
    }
  });
  await send("Network.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});

  async function frame(step) {
    assert(!unsafe && await dom("document.documentElement.scrollWidth<=innerWidth+1"),"surface");
    console.error("verified",step);
    console.log(JSON.stringify({step}));
  }
  async function click(id) {
    await wait(active(id),"control_"+id.replaceAll("-","_"));
    await dom(el(id)+".click()");
  }
  async function page(name) {
    await dom("location.hash="+q(name));
    await wait(active(name+"-page"),"page");
  }
  async function select(id,value) {
    await wait(active(id),id.replaceAll("-","_"));
    await dom('(()=>{const e='+el(id)+';e.value='+q(value)+';e.dispatchEvent(new Event("change"))})()');
  }
  const idle = el("result-views")+'.getAttribute("aria-busy")==="false"';
  async function key(selector,space=false) {
    await dom(selector+".focus()");
    assert(await dom("document.activeElement==="+selector),"focus");
    for (const type of ["keyDown","keyUp"]) await send("Input.dispatchKeyEvent",{
      type, key:space?" ":"Enter",code:space?"Space":"Enter",windowsVirtualKeyCode:space?32:13,
      ...(type==="keyDown" ? {text:space?" ":"\r"} : {})
    });
  }
  async function mode(name,expected=name) {
    console.error("keyboard",name);
    const parent=await dom(task("report")), child=await dom(task("region-answer"));
    const start=reads.length;
    await key(el("view-"+name),name==="chart");
    await wait(idle+" && "+el("report")+".dataset.mode==="+q(expected),"format");
    const paths=reads.slice(start);
    assert(paths.length===(child?2:1) && paths[0].endsWith("/briefs/"+parent) &&
      (!child || paths[1]===paths[0]+"/regions/"+child),"exact_reads");
    assert(await dom(el("view-"+expected)+'.getAttribute("aria-pressed")==="true"'),"selected");
  }
  async function choose(item) {
    await select("revision-picker",item.revision);
    await click("analyze-version");
    await wait(task("report")+"==="+q(item.latest)+" && "+active("region-question"),"latest");
    if (item!==a) await wait(task("region-answer")+"==="+q(item.child),"child");
  }
  const linesFor=(e,i)=>e.rows.map(row=>row[4+i]).sort((x,y)=>x-y).join(zh?"、":", ");
  async function checkData(item) {
    const e=item.expected;
    assert(await dom(task("report")+"==="+q(item.parent)+" && "+task("region-answer")+"==="+q(item.child)),"pair");
    const proof=await text("region-proof");
    assert([item.parent,item.child,item.revision,...item.hashes].every(s=>proof.includes(s)),"receipts");
    const monthly=await text("proof");
    assert([item.parent,item.revision,...item.parent_hashes].every(s=>monthly.includes(s)),"monthly_receipts");
    const cells=await dom('Array.from(document.querySelectorAll("#amounts tr"),r=>Array.from(r.cells,c=>c.textContent))');
    assert(q(cells)===q(e.months.map((m,i)=>[m,e.amounts[i],linesFor(e,i)])) &&
      (await text("formula")).includes(e.delta+" USD") && (await text("source")).includes("sales."+fmt),"values");
    const direction = item===a ? (zh?"下降":"decreased") : (zh?"上升":"increased");
    assert((await text("finding")).includes(direction) && (await text("region-limit")).includes(zh?"不能推断因果":"do not establish cause"),"direction");
    const rows=await dom('Array.from(document.querySelectorAll("#region-table tbody tr"),r=>Array.from(r.cells,c=>c.textContent))');
    assert(q(rows)===q(e.rows.map(([n,x,y,d,i,j])=>[n,x,y,d,i+" / "+j])),"all_rows");
  }
  async function chart(item) {
    await mode("chart");
    await checkData(item);
    const e=item.expected;
    const points=await dom('Array.from(document.querySelectorAll(".verified-bars li"),li=>[li.firstChild.textContent,li.querySelector("strong").textContent,li.lastChild.textContent,li.querySelector(".scale span").className,li.offsetWidth])');
    assert(points.length===e.rows.length+2,"point_count");
    for (const [i,[name,amount,source,sign,width]] of points.entries()) {
      const row=e.rows[i-2], value=i<2?e.amounts[i]:row[3];
      const reference=i<2 ? (zh?"来源行 ":"Source rows ")+linesFor(e,i)
        : row[1]+" → "+row[2]+(zh?" · 来源行 ":" · Rows ")+row[4]+" / "+row[5];
      assert(width && name===(i<2?e.months[i]:row[0]) && amount===value+" USD" &&
        source===reference && sign===(value.startsWith("-")?"loss":"gain"),"points");
    }
  }
  await send("Page.navigate",{url:origin+"/#login"});
  await wait(active("demo-password"),"login");
  await dom(el("demo-email")+'.value="owner@example.com";'+el("demo-password")+".value="+q(pwd)+
    ';document.querySelector(".auth-pane .wide").click()');
  await wait(active("open-datasets"),"overview");
  await page("settings");
  await select("settings-locale",zh?"zh-CN":"en");
  await page("library");
  await select("project-picker",pid);
  await choose(a);
  const n=regionRequests;
  console.error("parent_ready");
  await mode("short");
  assert(n===regionRequests && !await dom(task("region-answer")) &&
    (await text("view-short"))===(zh?"简答":"Short answer"),"parent_only");
  await frame(1);

  await click("brief-history");
  await click("brief-history-1");
  await wait(task("report")+"==="+q(a.parent),"parent");
  await click("region-history");
  await click("region-history-0");
  await wait(task("region-answer")+"==="+q(a.child),"reopen");
  await checkData(a);
  await frame(2);
  await mode("short");
  assert(await dom('document.querySelector("#result-views [role=group]").getAttribute("aria-label")')===
    (zh?"结果格式":"Result format"),"group_name");
  for (const id of ["amounts","region-table"]) {
    assert(await dom("!"+visible(id)+" && !"+el(id)+".closest('details').open"),"compact");
  }
  for (const id of ["proof","region-proof"]) {
    await key(el(id)+'.parentElement.querySelector("summary")');
    await wait(idle+" && "+active(id)+" && "+visible(id)+" && "+el(id)+".parentElement.open","evidence");
    assert(await dom(visible(id==="proof"?"amounts":"region-table")),"expanded");
  }
  await checkData(a);
  await frame(3);
  await chart(a);
  await mode("report");
  assert(await dom(visible("amounts")+" && "+visible("region-table")),"tables");
  await checkData(a);
  await frame(4);

  await send("Fetch.enable",{patterns:[{urlPattern:origin+"/product-api/*/briefs/"+a.parent,requestStage:"Response"}]});
  await click("view-chart");
  for (let i=0; i<250 && !held; i++) await delay(100);
  assert(held,"late");
  await page("library");
  await choose(b);
  await send("Fetch.continueRequest",{requestId:held});
  await delay(500);
  await send("Fetch.disable");
  await checkData(b);
  assert(!await dom('!!document.querySelector(".verified-bars")') && !(await text("report")).includes(a.parent),"stale");
  await frame(5);
  await chart(b);
  await frame(6);
  await page("library");
  await choose(c);
  await mode("chart","report");
  await checkData(c);
  assert((await text("view-status")).includes(zh?"超过 32":"More than 32") &&
    !await dom('!!document.querySelector(".verified-bars")') && await dom(visible("region-table")),"fallback");
  await mode("short");
  await checkData(c);
  await frame(7);

  assert((await input.next()).value==="restricted","grant");
  await click("view-report");
  await wait("!"+task("report")+" && !"+task("region-answer"),"restricted");
  assert(!(await text("proof")) && !(await text("amounts")),"regional_leak");
  await page("library");
  await choose(a);
  console.log(JSON.stringify({ready:"revoke"}));
  assert((await input.next()).value==="revoked","project");
  await click("view-chart");
  await wait("!"+task("report")+" && !"+task("region-answer"),"revoke");
  assert(!(await text("proof")) && !(await text("amounts")) && !await dom('!!document.querySelector(".verified-bars")'),"leak");
  await frame(8);
};
