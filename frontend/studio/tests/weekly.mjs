import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {weeklyExamples,weeklyTemplate,weeklyForm,weeklyReport,weeklyRows,weeklyRequest,weeklyError,weeklyExport,mountWeekly} from "../weekly.js";
import {label,pricingField} from "../table-labels.js";
import {report} from "../tables.js";
import {focusDescription} from "../report-reading.js";
import {exportRows} from "../collections.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const headers="RecordID,Date,Product,Quantity,SalesAmount,RefundAmount,NetVariableCost,Currency,Deadline".split(",");
const scope=()=>({
  ticket:"ephemeral-ticket",until:Math.floor(Date.now()/1000)+60,revision:"123456abcdef",
  start:"2026-01-05",end:"2026-01-18",currency:"AUD",products:2,rows:28,sheet:"Demo <sheet>",
  sample:["1","2026-01-05","<A>","20","200.00","100.00","120.00","AUD","2026-01-21T09:00"]
});
const options=({ticket,until})=>({ticket,until,confirmed:true,basis:"gross",zone:"UTC",asOf:"2026-01-19T09:00"});
function result(){
  const s=scope(),before={days:7,units:100,sales:"1200.00",refund:"0.00",cost:"840.00",contribution:"360.00"};
  const current={days:7,units:140,sales:"1400.00",refund:"700.00",cost:"840.00",contribution:"-140.00"};
  return {...s,...options(s),receipt:"report-receipt",rule:"weekly-v4",status:"findings",
    findings:[{product:"<A>",kind:"risk",impact:"140.00",urgency:"soon",deadline:"2026-01-21T09:00"}],totalFindings:1,
    items:[{product:"<A>",rank:2,weeks:[before,current],delta:"-500.00",deadline:"2026-01-21T09:00"},
      {product:"C",rank:1,weeks:[before,{...current,units:150,cost:null,contribution:null}],delta:null,deadline:null}],
    gaps:[{product:"C",reasons:["cost1","deadline"],missingRows:[18]}],excluded:[2]};
}

test("Synthetic practice template has a unique product-day grain and no hidden answers",()=>{
  const [head,...data]=weeklyTemplate().trimEnd().split("\r\n").map(row=>row.split(","));
  assert.deepEqual(head,headers);
  assert.equal(data.length,14);
  assert.equal(new Set(data.map(row=>row[0])).size,14);
  assert.deepEqual(data.map(row=>row[1]),Array.from({length:14},(_,i)=>"2026-01-"+String(i+5).padStart(2,"0")));
  assert.ok(data.every(row=>row.length===head.length&&row[2]==="Demo"));
});

for(const lang of ["zh-CN","en"]){
  const cn=lang==="zh-CN";
  test("Requires explicit confirmation and renders escaped source values · "+lang,()=>{
    document.documentElement.lang=lang;
    const html=weeklyForm(scope());
    for(const field of ["Basis","Zone","AsOf","Confirm"])assert.match(html,new RegExp('id="weekly'+field+'"[^>]*required'));
    assert.equal(html.match(/<option value="">/g)?.length,2);
    assert.doesNotMatch(html,/<A>|<sheet>| checked| selected|ephemeral-ticket/);
    assert.match(html,/&lt;A&gt;/);
    assert.match(html,/min="2026-01-19T00:00"/);
    assert.match(html,/2026-01-05 – 2026-01-11.*2026-01-12 – 2026-01-18/);
    assert.match(html,cn?/确认并检查/:/Confirm and check/);
  });

  test("A missing cost keeps units and rank. Insufficient and clear states are distinct · "+lang,()=>{
    document.documentElement.lang=lang;
    const s=result(),html=weeklyReport(s);
    assert.doesNotMatch(html,/<A>|<sheet>|ephemeral-ticket/);
    assert.match(html,/&lt;A&gt;/);
    assert.match(html,/AUD 140\.00/);
    assert.match(html,/− RefundAmount − NetVariableCost/);
    assert.match(html,/data-weekly-evidence="0"/);
    assert.match(html,/data-weekly-evidence="1"/);
    assert.match(html,/<td>1<\/td><td>100<\/td><td>150<\/td><td>360.00<\/td><td>—<\/td><td>—<\/td>/);
    assert.match(html,cn?/本周缺成本/:/Current cost missing/);
    assert.match(html,cn?/核对原行 18/:/Check source rows 18/);
    assert.match(html,cn?/暂缓/:/Defer affected decisions/);
    const none={...s,findings:[],totalFindings:0,status:"insufficient",basis:"net"};
    assert.match(weeklyReport(none),cn?/证据不足/:/Insufficient evidence/);
    assert.doesNotMatch(weeklyReport(none),/− RefundAmount/);
    const clear=weeklyReport({...none,status:"clear",gaps:[]});
    assert.match(clear,cn?/未发现符合条件/:/No matching risks/);
    assert.match(clear,cn?/基准/:/baseline/);
    const dates=weeklyReport({...none,gaps:[{product:"C",reasons:["days1"],missingDates:["2026-01-14"]}]});
    assert.match(dates,cn?/缺少日期 2026-01-14/:/Missing dates 2026-01-14/);
  });

  test("Direct evidence filters by product, retaining source numbers, values and exact decimals · "+lang,()=>{
    document.documentElement.lang=lang;
    const s=result();
    s.headers=headers;
    s.records=[{row:4,product:"C",values:["OTHER-ID"],week:1,contribution:null},
      {row:27,product:"<A>",values:["<img>",...s.sample.slice(1)],week:1,contribution:"-20.00"}];
    const html=weeklyRows(s,"<A>");
    assert.match(html,/<td>27<\/td>/);
    assert.match(html,/&lt;img&gt;/);
    assert.match(html,/<td>-20\.00<\/td>/);
    assert.doesNotMatch(html,/OTHER-ID|<img>|<A>|ephemeral-ticket/);
    const copy=JSON.parse(weeklyExport(s));
    assert.deepEqual(copy.records,s.records);
    assert.deepEqual(copy.items,s.items);
    assert.equal(copy.receipt,s.receipt);
    assert.equal(copy.ticket,undefined);
  });

  test("Errors explain recovery without disclosing server details · "+lang,()=>{
    document.documentElement.lang=lang;
    const messages=["format","limit","schema","duplicate","grain","date","money","boolean","currency","deadline","confirm","expired","changed","busy","resource"]
      .map(code=>weeklyError({code:"weekly_"+code}));
    assert.equal(new Set(messages).size,15);
    assert.ok(messages.every(m=>m.length>12&&cn===/\p{Script=Han}/u.test(m)));
    assert.doesNotMatch(weeklyError({code:"sensitive-error"}),/sensitive/);
    assert.match(label("refund_basis"),cn?/每周分析.*结算日/:/Weekly analysis.*settlement date/);
    for(const code of ["basis","changed"])assert.match(label(code),/重新上传|[Uu]pload the source again/);
    for(const [cell,field] of [["G9","NetVariableCost"],["D2","Quantity"],["E123","SalesAmount"],["F2001","RefundAmount"]]){
      const message=weeklyError({code:"weekly_date_measure:"+cell});
      assert.ok(message.includes(cell)&&message.includes(field));
      assert.match(message,cn?/日期.*核对.*数值/:/date.*Verify.*number/);
    }
    assert.match(weeklyError({code:"weekly_date_measure:G5"},"followup"),cn?/第三周.*G5/:/Week three.*G5/);
    for(const bad of ["B9","G2002","G9<script>","D0"]){
      assert.equal(weeklyError({code:"weekly_date_measure:"+bad}),weeklyError({code:"weekly_unknown"}));
    }
    assert.match(weeklyError({code:"weekly_boolean"}),cn?/TRUE\/FALSE.*留空.*0/:/TRUE\/FALSE.*blank.*zero/);
    assert.match(label("charge_basis"),/TotalCost/);
    assert.match(pricingField("expense_pending_8"),cn?/附加费用/:/Extra charge/);
    assert.match(label("order_fee_basis"),/OrderFee.*TotalCost/);
    assert.match(label("order_grain"),/TotalCost/);
    assert.match(pricingField("expense_order_pending"),cn?/确认/:/confirm/);
    assert.match(pricingField("expense_unallocated"),cn?/分摊/:/allocation/);
    for(const code of ["cost_basis","order_fee_basis","order_grain","record_grain","basis","incomplete_cost","refund_basis","live_groups","duplicate"]){
      const message=label(code);
      assert.notEqual(message,label("unlisted"));
      assert.equal(/\p{Script=Han}/u.test(message),cn);
    }
  });

  test("Unconfirmed fees never appear as counted charges in reports · "+lang,()=>{
    document.documentElement.lang=lang;
    for(const issue of ["order_fee_basis","order_grain"]){
      const r={topic:"business",revision:"rev1",issues:{[issue]:2},currency:"¤",rows:2,links:0,
        sources:[{index:0,start:2,end:3,rows:2,encoding:"xlsx",fields:{list:3}}],
        ranking_limits:[["Verify order fees.","请核对订单费用。"]],
        panels:[{by:"item",metric:"units",groups:2,value:"15",rows:[["A","10",1,null,null],["B","5",1,null,null]]}]};
      for(const compact of [true,false]){
        const html=report(r,compact);
        assert.match(html,cn?/暂不计算成本和利润/:/profit are withheld/);
        assert.doesNotMatch(html,/各计一次|counted once|small price test|小范围对照试价/);
      }
      assert.equal(exportRows(r)[1][4],r.ranking_limits[0][+cn]);
    }
  });

  test("Constrained business reports withhold the price trial and propagate scope to exported rows · "+lang,()=>{
    document.documentElement.lang=lang;
    const limits=[["Retained rows only <A>","仅比较保留行 <A>"]];
    const r={topic:"business",revision:"rev1",sources:[],issues:{},currency:"AUD",links:0,rows:3,ranking_limits:limits,
      focus:{by:"item",metric:"units",order:"high"},
      panels:[{by:"item",metric:"units",groups:1,value:"10",rows:[["A","10",2,null,null]]}]};
    assert.doesNotMatch(focusDescription(r),/Highest|最高/);
    assert.doesNotMatch(report(r),/Highest|最高/);
    assert.match(pricingField("refund_5"),cn?/未计入/:/excluded/);
    const costs=["expense_material","expense_unit","expense_line","expense_order"].map(pricingField);
    assert.equal(new Set(costs).size,4);
    assert.ok(costs.every(Boolean));
    for(const compact of [true,false]){
      const html=report(r,compact).split('id="sourceEvidence"')[0];
      assert.match(html,cn?/暂缓投入/:/Defer investment/);
      assert.doesNotMatch(html,/小范围对照试价|small price test|<A>/);
    }
    assert.equal(exportRows(r)[1][4],limits[0][+cn]);
  });
}

test("Every inspect, check and evidence read posts the same file with the required scope only",async()=>{
  const s=scope(),opts=options(s),file=new File(["demo"],"private-data.CSV");
  const calls=[];
  const request=async(path,init)=>{
    calls.push(path);
    assert.equal(init.method,"POST");
    assert.equal(init.redirect,"error");
    assert.equal(init.body,file);
    assert.equal(init.headers["Content-Type"],"application/octet-stream");
    const expected=[{},opts,{...opts,receipt:"verify"}][calls.length-1];
    assert.deepEqual(JSON.parse(init.headers["X-Weekly"]),expected);
    return {...s,...opts,receipt:"verify"};
  };
  const signal=new AbortController().signal;
  await weeklyRequest(request,file,"inspect",{},signal);
  await weeklyRequest(request,file,"check",opts,signal);
  await weeklyRequest(request,file,"evidence",{...opts,receipt:"verify"},signal);
  assert.deepEqual(calls,["/weekly/csv/inspect","/weekly/csv/check","/weekly/csv/evidence"]);
});

test("No requests for expired scopes, skipped confirmations or oversized files. Stale evidence cannot be used.",async()=>{
  const s=scope(),opts=options(s),file=new File(["demo"],"demo.xlsx");
  const unexpected=async()=>assert.fail("Must stop locally");
  const c=new AbortController();
  await assert.rejects(weeklyRequest(unexpected,file,"check",{...opts,confirmed:false},c.signal),{code:"weekly_confirm"});
  await assert.rejects(weeklyRequest(unexpected,file,"check",{...opts,until:1},c.signal),{code:"weekly_expired"});
  await assert.rejects(weeklyRequest(unexpected,{name:"a.csv",size:2*1024*1024+1},"inspect",{},c.signal),{code:"weekly_limit"});
  for(const change of [{receipt:"other"},{ticket:"other"},{zone:"Australia/Melbourne"},{basis:"net"}]){
    const fake=async()=>({...s,...opts,receipt:"old",...change});
    await assert.rejects(weeklyRequest(fake,file,"evidence",{...opts,receipt:"old"},c.signal),{code:"weekly_changed"});
  }
  const aborted=async()=>{c.abort();return s;};
  await assert.rejects(weeklyRequest(aborted,file,"inspect",{},c.signal),{name:"AbortError"});
});

test("Only the optional rehearsal marker supplies two byte-exact CSV inputs",async()=>{
  for(const content of ["","abc","!.!","YQ==.","YQ==.YQ==.YQ==","a".repeat(32769)+".YQ=="]){
    assert.equal(weeklyExamples({content}),null);
  }
  assert.equal(weeklyExamples(null),null);
  const data=["one\r\n","two\r\n"];
  const examples=weeklyExamples({content:data.map(x=>btoa(x)).join(".")});
  assert.deepEqual(examples.map(f=>f.name),["two-weeks.csv","third-week.csv"]);
  assert.deepEqual(await Promise.all(examples.map(f=>f.text())),data);
});

test("Closing while a rehearsal is loading leaves the sample button usable and clears stale results",async()=>{
  globalThis.window=new EventTarget();
  const elements=new Map(),button={disabled:false};
  document.createElement=()=>button;
  document.querySelector=()=>({content:"YQ==.Yg=="});
  const node=key=>{
    if(!elements.has(key))elements.set(key,{isConnected:true,insertAdjacentHTML(){},before(){},
      replaceChildren(){this.innerHTML="";},querySelector:node,querySelectorAll:()=>[button],remove(){}});
    return elements.get(key);
  };
  const check=node("#weekly"),calls=[];
  const controller=mountWeekly(node("box"),(_,init)=>new Promise(resolve=>calls.push({init,resolve})),()=>true);
  check.open=true;
  button.onclick();
  assert.equal(calls.length,1);
  assert.equal(button.disabled,true);
  check.open=false;check.ontoggle();
  assert.equal(calls[0].init.signal.aborted,true);
  assert.equal(button.disabled,false);
  check.open=true;button.onclick();
  assert.equal(calls.length,2);
  calls[0].resolve(scope());
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(node("#weeklyView").innerHTML,"");
  assert.equal(button.disabled,true);
  controller.dispose();
  calls[1].resolve(scope());
});

test("Project disposal aborts a pending read and discards the report and file selection",async()=>{
  globalThis.window=new EventTarget();
  const elements=new Map(),removed=[];
  const node=key=>{
    if(!elements.has(key))elements.set(key,{isConnected:true,insertAdjacentHTML(){},replaceChildren(){this.innerHTML="";},
      querySelector:node,querySelectorAll:()=>[],remove(){removed.push(key);}});
    return elements.get(key);
  };
  const check=node("#weekly");
  let signal,finish;
  const controller=mountWeekly(node("box"),(_,init)=>{
    signal=init.signal;
    return new Promise(resolve=>{finish=resolve;});
  },()=>true);
  check.open=true;
  node("#weeklyFile").files=[new File(["demo"],"product.csv")];
  node("#weeklyFile").onchange();
  assert.equal(signal.aborted,false);
  controller.dispose();
  assert.equal(signal.aborted,true);
  finish(scope());
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(node("#weeklyView").innerHTML,"");
  assert.equal(node("#weeklyFile").value,"");
  assert.deepEqual(removed,["#weekly","#analysisModes"]);
});

function modeFixture(t,lang="en",failure,enterprise=false){
  globalThis.window=new EventTarget();
  document.documentElement.lang=lang;
  document.querySelector=key=>enterprise&&key==='meta[name="enterprise-demo"]'?{content:"synthetic"}:null;
  const calls=[],nodes=new Map();
  let markup="",expire;
  const node=id=>{
    if(!nodes.has(id))nodes.set(id,{
      isConnected:true,open:false,hidden:false,innerHTML:"",
      insertAdjacentHTML(position,html){assert.equal(position,"beforebegin");markup=html;},
      querySelector:node,querySelectorAll:()=>[],focus(){this.focused=true;},
      replaceChildren(){this.innerHTML="";},remove(){this.isConnected=false;}
    });
    return nodes.get(id);
  };
  t.mock.method(globalThis,"setTimeout",cb=>{expire=cb;return 1;});
  const controller=mountWeekly(node("box"),async(path,init)=>{
    calls.push(path);
    if(failure)throw {code:failure};
    assert.equal(init.body.name,"sales.csv");
    return scope();
  },()=>true);
  t.after(()=>controller.dispose());
  const select=async()=>{
    node("#weeklyFile").files=[new File(["synthetic"],"sales.csv")];
    node("#weeklyFile").onchange();
    assert.equal(node("#modeAnalyze").disabled,true);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(node("#modeAnalyze").disabled,false);
  };
  return {node,calls,markup,select,expire:()=>expire()};
}

for(const lang of ["zh-CN","en"]){
  test("Two separate modes keep the weekly scope until cleared, with no implicit call · "+lang,async t=>{
    const {node,calls,markup,select}=modeFixture(t,lang);
    assert.match(markup,lang==="zh-CN"?/自由分析.*每周分析/s:/Analyze data.*Weekly analysis/s);
    assert.doesNotMatch(markup,/id="wkJournal"/);
    assert.equal(node("#modeAnalyze").ariaPressed,"true");
    node("#modeWeekly").onclick();
    assert.equal(node("#modeWeekly").ariaPressed,"true");
    assert.equal(node("#weekly").open,true);
    assert.deepEqual(calls,[]);
    await select();
    const form=node("#weeklyView").innerHTML;
    assert.match(form,/id="weeklyScope"/);
    assert.match(form,/class="wkPeriod"/);
    node("#modeAnalyze").onclick();
    assert.equal(node("#weekly").hidden,true);
    assert.equal(node("#weekly").open,true);
    node("#weeklyFile").onchange();
    node("#modeWeekly").onclick();
    assert.equal(node("#weekly").hidden,false);
    assert.equal(node("#weeklyView").innerHTML,form);
    node("#weeklyClear").onclick();
    assert.equal(node("#weeklyView").innerHTML,"");
    assert.equal(node("#weeklyFile").focused,true);
    assert.deepEqual(calls,["/weekly/csv/inspect"]);
  });
}

test("A hidden weekly scope still expires and cannot be revived by toggling",async t=>{
  const {node,select,calls,expire}=modeFixture(t);
  node("#modeWeekly").onclick();
  await select();
  node("#modeAnalyze").onclick();
  expire();
  assert.equal(node("#weekly").hidden,true);
  node("#modeWeekly").onclick();
  assert.equal(node("#weeklyView").innerHTML,"");
  assert.match(node("#weeklyAlert").textContent,/expir/i);
  assert.equal(calls.length,1);
  window.dispatchEvent(new Event("pagehide"));
  assert.equal(node("#weekly").open,false);
  assert.equal(node("#modeAnalyze").ariaPressed,"true");
});

test("An incompatible spreadsheet opens the file guide without forwarding it to general analysis",async t=>{
  const {node,select,calls}=modeFixture(t,"zh-CN","weekly_schema");
  node("#modeWeekly").onclick();
  await select();
  assert.equal(node(".wkHelp details").open,true);
  assert.match(node("#weeklyAlert").textContent,/九个表头/);
  assert.equal(node("#weeklyView").innerHTML,"");
  assert.deepEqual(calls,["/weekly/csv/inspect"]);
});

for(const lang of ["en","zh-CN"])test("Weekly landing has one main flow and keeps detailed formats optional · "+lang,t=>{
  const {node,markup,calls}=modeFixture(t,lang,null,true);
  const hero=markup.slice(markup.indexOf('class="wkDiagnostics"'),markup.indexOf('class="wkSupport"'));
  assert.doesNotMatch(hero,/MiB|基准|PostgreSQL|100 products|小表|示例演练|周一计划/);
  assert.equal(hero.match(/type="file"/g).length,1);
  assert.match(hero,lang==="en"?/View sample report/:/查看示例报告/);
  assert.match(hero,lang==="en"?/Choose what to analyze/:/选择分析范围/);
  assert.match(markup,/<details id="wkGuide">[\s\S]*id="wkLimits"[\s\S]*id="wkDaily"[\s\S]*<\/details>/);
  assert.equal(markup.match(/<dt>/g).length,4);
  node("#modeWeekly").onclick();
  const guide=node("#wkGuide"),compare=node("#wkCompare");
  compare.scrollIntoView=()=>{};
  guide.open=true;
  node("#wkDaily").onclick();
  assert.equal(guide.open,false);
  assert.equal(compare.open,true);
  assert.deepEqual(calls,[]);
});

for(const lang of ["en","zh-CN"])test("Weekly diagnosis and optional comparison share one mode with no auto-run · "+lang,t=>{
  const {node,markup,calls}=modeFixture(t,lang,null,true);
  const ids=[...markup.matchAll(/ id="([^"]+)"/g)].map(m=>m[1]);
  assert.equal(new Set(ids).size,ids.length);
  assert.ok(ids.indexOf("wkCheck")<ids.indexOf("wkCompare"));
  for(const id of ["modeAnalyze","modeWeekly","wkSettings","wkUpload","wkCheck","wkExample","wkCompare","weeklyFile","wkReminder"])assert.ok(ids.includes(id));
  assert.match(markup,/Analysis settings|分析设置/);
  assert.doesNotMatch(markup,/经营诊断与口径|labLaunch/);
  node("#modeWeekly").onclick();
  assert.equal(node("#modeWeekly").ariaPressed,"true");
  assert.deepEqual(calls,[]);
});
