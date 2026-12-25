import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {decision,recordAction,outcome,requestNext,reviewPanel,totals,shift} from "../weekly-review.js";
import {weeklyReport,weeklyError} from "../weekly.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"zh-CN"}};});
const week=(units,contribution,days=7)=>({units,contribution,days});
const prior=week(30,"100.00"),baseline=week(100,"-350.50"),current=week(95,"280.00");
const finding={product:"<sku>",kind:"risk",impact:"350.50",urgency:"later",deadline:"2026-03-15T12:00"};
const report=()=>({
  ticket:"temporary",receipt:"original",revision:"a1",rule:"weekly-v3",currency:"CNY",
  start:"2026-02-23",end:"2026-03-08",asOf:"2026-03-09T10:00",zone:"Asia/Shanghai",basis:"gross",
  until:Math.floor(Date.now()/1000)+600,items:[{product:finding.product,weeks:[prior,baseline],rank:1}],
  gaps:[],excluded:[],rows:14,products:1,findings:[finding],totalFindings:1,status:"findings"
});
const date="2026-03-16T10:00";
const result=s=>({...s,nextAsOf:date,nextRows:7,nextStart:"2026-03-09",nextEnd:"2026-03-15",
  nextRevision:"b1",followupReceipt:"followup",items:[{product:finding.product,baseline,current}]});
const form={choice:"modify",plan:"Change quantity",owner:"Alias",reason:"Returns",target:"200"};
const action={date:"2026-03-10",proof:"demo-001",action:"Tested"};
const stops=code=>e=>e.code==="weekly_"+code;
const group=(a,b)=>({weeks:[a,b]});

test("Totals use integer cents beyond Number precision and round only the displayed growth",()=>{
  const sample=[group(week(1,"900719925474099.01"),week(2,"900719925474099.02")),group(week(2,"0.01"),week(2,"0.02"))];
  assert.deepEqual(totals(sample,"contribution"),{prior:"900719925474099.02",current:"900719925474099.04",delta:"0.02",percent:"0.00%"});
  assert.deepEqual(totals(sample,"units"),{prior:"3",current:"4",delta:"1",percent:"33.33%"});
  assert.equal(totals([group(week(1,"1050.00"),week(2,"489.50"))],"contribution").percent,"−53.38%");
});
test("Zero, negative and missing bases never yield a growth rate or a partial total",()=>{
  for(const value of ["-1.20","0.00",null])assert.equal(totals([group(week(0,value),current)],"contribution").percent,null);
  const items=[group(prior,current),group(prior,week(8,null))];
  assert.equal(totals(items,"contribution").current,null);
  assert.equal(totals(items,"units").current,"103");
  assert.equal(totals([group(prior,week(8,"1.00",6))],"units").current,null);
});
test("Incomplete coverage and late decisions withhold the review form",()=>{
  const s=report();
  assert.match(reviewPanel(s),/nextFile/);
  assert.doesNotMatch(reviewPanel({...s,asOf:"2026-03-16T00:00"}),/nextFile/);
  assert.doesNotMatch(reviewPanel({...s,items:[group(week(8,"1.00",6),baseline)]}),/nextFile/);
  assert.equal(shift("2026-12-28",7),"2027-01-04");
});
test("Intent and execution are distinct, plans require an owner and reasons",()=>{
  const s=report();
  for(const choice of ["accept","modify","reject","defer"]){
    const d=decision(s,finding,{...form,choice});
    assert.equal(d.executed,false);
    assert.equal(d.baseline,"-350.50");
    assert.equal(d.period,"2026-03-09 – 2026-03-15");
    if(["reject","defer"].includes(choice))assert.throws(()=>recordAction(s,d,action),stops("execution"));
    else assert.equal(recordAction(s,d,action).executed,true);
  }
  for(const bad of [{owner:" "},{plan:""},{choice:"bad"},{reason:""},{target:"1.001"},{target:"Infinity"}])
    assert.throws(()=>decision(s,finding,{...form,...bad}),stops("decision"));
});
test("No backdating, repeated actions, missing references or cross-report attribution",()=>{
  const s=report(),d=decision(s,finding,form);
  for(const bad of [{date:"2026-03-08"},{date:"2026-03-16"},{date:""},{proof:" "},{action:""}])
    assert.throws(()=>recordAction(s,d,{...action,...bad}),stops("execution"));
  assert.throws(()=>recordAction(s,recordAction(s,d,action),action),stops("execution"));
  assert.throws(()=>recordAction({...s,receipt:"other"},d,action),stops("execution"));
});
for(const lang of ["zh-CN","en"]){
  test("Review differentiates non-execution and unknown amounts, escapes notes · "+lang,()=>{
    document.documentElement.lang=lang;
    const cn=lang==="zh-CN",s=report(),d=decision(s,finding,form),executed=recordAction(s,d,action);
    const render=(entry,data=result(s))=>outcome(data,new Map([[finding.product,entry]]),"<promo>");
    const html=render(executed);
    assert.match(html,/630\.50/);
    assert.match(html,cn?/达到目标/:/Target reached/);
    assert.match(html,cn?/不能证明/:/cannot establish/);
    assert.match(html,/&lt;promo&gt;/);
    assert.doesNotMatch(html+weeklyReport(s),/<promo>|<sku>|temporary/);
    assert.doesNotMatch(render(d),/Target reached|达到目标/);
    assert.match(render(executed,{...result(s),items:[{product:finding.product,baseline,current:week(10,null)}]}),
      cn?/证据不足/:/Missing evidence/);
    assert.match(weeklyError({code:"weekly_period"}),cn?/紧接着/:/next seven/);
  });
}

test("Third-week request carries only two files and the sealed scope",async()=>{
  const s={...report(),owner:"private-owner",action:"private-action"};
  const file=new File(["prior"],"a.csv"),next=new File(["new"],"b.xlsx");
  const res=await requestNext(async(path,options)=>{
    assert.equal(path,"/weekly/csv/followup");
    assert.equal(await options.body.text(),"priornew");
    assert.doesNotMatch(JSON.stringify(options.headers),/private-|\.csv|\.xlsx/);
    const data=JSON.parse(options.headers["X-Weekly"]);
    assert.deepEqual([data.nextFormat,data.split,data.receipt,data.nextAsOf,data.nextConfirmed],["xlsx",5,s.receipt,date,true]);
    return result(s);
  },file,next,s,date,new AbortController().signal);
  assert.equal(res.nextRevision,"b1");
});
test("Mixed scopes, expired data, stale responses and aborted reads are rejected",async()=>{
  const s=report(),file=new File(["weeks"],"a.csv");
  const run=(patch,input=s,signal=new AbortController().signal)=>requestNext(async()=>({...result(s),...patch}),file,file,input,date,signal);
  for(const patch of [{currency:"USD"},{nextRows:8},{receipt:"old"},{followupReceipt:null},{nextStart:s.start},
    {items:[{product:finding.product,baseline:prior,current}]}])
    await assert.rejects(run(patch),stops("changed"));
  await assert.rejects(run({},{...s,until:1}),stops("expired"));
  const controller=new AbortController();
  controller.abort();
  await assert.rejects(run({},s,controller.signal),{name:"AbortError"});
});
