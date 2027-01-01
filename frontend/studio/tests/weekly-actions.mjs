import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {monitorOverview,mountMonitor} from "../weekly-monitor.js";
import {mountWeekly} from "../weekly.js";

beforeEach(()=>{
  globalThis.window=new EventTarget();
  globalThis.document={documentElement:{lang:"en"},hidden:false,querySelector:()=>null};
});

const finding={kind:"risk",product:"<Tote>",contribution:"-210.00",units:140,impact:"210.00"};
const totals={contribution:"609.00",sales:"4270.00",units:231};
const report={at:1768784400,start:"2026-01-05",end:"2026-01-18",currency:"AUD",rule:"weekly-v4",
  findings:[finding],prior:totals,current:totals};
const state=()=>({enabled:true,status:"active",reports:[report],mode:"postgres",alerts:true,zone:"UTC",
  nextAt:Date.now()/1000+300,expires:Date.now()/1000+900000,messages:[],version:"a".repeat(32)});
const item={product:finding.product,end:report.end,reviewEnd:"2026-01-25",baseline:finding,
  status:"pending",execution:null,currency:"AUD"};

for(const lang of ["en","zh-CN"]){
  test("Only the latest verified finding is actionable · "+lang,()=>{
    document.documentElement.lang=lang;
    const active=monitorOverview({...state(),reports:[report,report]});
    assert.equal(active.match(/id="wmTrack0"/g).length,1);
    assert.match(active,/2026-01-26/);
    assert.match(monitorOverview({...state(),weekday:5,reports:[report]}),/2026-01-31/);
    assert.match(monitorOverview({...state(),weekday:5,actions:[item]}),/2026-01-25/);
    for(const patch of [{enabled:false,status:"paused"},{lastIssue:"stale"},{nextAt:null}]){
      assert.doesNotMatch(monitorOverview({...state(),...patch}),/wmTrack/);
    }
    const html=monitorOverview({...state(),actions:[item]});
    assert.doesNotMatch(html,/<Tote>|wmTrack/);
    assert.match(html,/&lt;Tote&gt;/);
    assert.match(html,/wmExecute0/);
    assert.match(html,/wmForget0/);
  });

  test("No causal claim, no attribution to unreported execution, no stale delta · "+lang,()=>{
    document.documentElement.lang=lang;
    const observed={...item,status:"observed",observed:{units:10,contribution:"100.01"},delta:"310.01"};
    const html=monitorOverview({...state(),actions:[observed]});
    assert.match(html,/310\.01/);
    assert.match(html,lang==="en"?/no execution recorded/:/尚未登记执行/);
    assert.match(html,lang==="en"?/do not establish cause/:/不能证明行动效果/);
    for(const status of ["changed","insufficient","missed"]){
      assert.doesNotMatch(monitorOverview({...state(),actions:[{...observed,status}]}),/310\.01/);
    }
  });
}

test("Action requests carry only the signed schedule version, finding key and explicit option",async t=>{
  const fields=new Map(),calls=[];
  const get=id=>{
    if(!fields.has(id))fields.set(id,{querySelectorAll:()=>[],setAttribute(){},focus(){},replaceChildren(){}});
    return fields.get(id);
  };
  const root={isConnected:true,querySelector:id=>get(id.slice(3)),closest:()=>false,scrollIntoView(){},replaceChildren(){}};
  const latest=state();
  const tracked={...latest,actions:[item],version:"b".repeat(32)};
  const done={...tracked,actions:[{...item,execution:{at:report.at,factor:"returns"}}],version:"c".repeat(32)};
  const replies=[latest,tracked,done,latest];
  const monitor=mountMonitor(root,async(path,init)=>{
    calls.push([path,JSON.parse(init.body)]);
    return replies.shift();
  },()=>true,()=>{});
  t.after(()=>monitor.dispose());
  await monitor.refresh();
  monitor.open();
  await get("Track0").onclick();
  get("Factor0").value="returns";
  await get("Execute0").onclick();
  await get("Forget0").onclick();
  const key={end:report.end,product:finding.product,confirmed:true};
  assert.deepEqual(calls.slice(1),[
    ["/weekly-monitor/track",{...key,version:latest.version}],
    ["/weekly-monitor/execute",{...key,version:tracked.version,factor:"returns"}],
    ["/weekly-monitor/forget",{...key,version:done.version}]
  ]);
});

test("Current file handoff inspects once and preserves an earlier hidden weekly check",async t=>{
  const elements=new Map(),calls=[];
  function node(key){
    if(!elements.has(key))elements.set(key,{isConnected:true,innerHTML:"",open:false,querySelector:node,
      querySelectorAll:()=>[],insertAdjacentHTML(){},replaceChildren(){this.innerHTML="";},focus(){},remove(){}});
    return elements.get(key);
  }
  const file=new File(["demo"],"demo.csv");
  const check=mountWeekly(node("box"),async(path,init)=>{
    calls.push([path,init.body]);
    return {ticket:"temporary",until:Date.now()/1000+600,revision:"123456abcdef",start:"2026-01-05",
      end:"2026-01-18",currency:"AUD",products:1,rows:14,sheet:"Example",sample:["x"]};
  },()=>true);
  t.after(()=>check.dispose());
  assert.equal(check.openFile(file),true);
  await new Promise(resolve=>setImmediate(resolve));
  const first=node("#weeklyView").innerHTML;
  assert.match(first,/weeklyScope/);
  node("#modeAnalyze").onclick();
  assert.equal(check.openFile(new File(["other"],"other.csv")),false);
  assert.equal(node("#weeklyView").innerHTML,first);
  assert.equal(node("#weekly").hidden,false);
  assert.deepEqual(calls,[["/weekly/csv/inspect",file]]);
  assert.match(node("#weeklyAlert").textContent,/Save any edits/);
});
