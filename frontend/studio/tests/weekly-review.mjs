import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {bindReview,decision,recordAction,outcome,requestNext,reviewPanel,totals,shift} from "../weekly-review.js";
import {weeklyReport,weeklyError} from "../weekly.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"zh-CN"}};});
const week=(units,contribution,days=7)=>({units,contribution,days});
const prior=week(30,"100.00"),baseline=week(100,"-350.50"),current=week(95,"280.00");
const finding={product:"<sku>",kind:"risk",impact:"350.50",urgency:"later",deadline:"2026-03-15T12:00"};
const report=()=>({
  ticket:"temporary",receipt:"original",revision:"a1",rule:"weekly-v4",currency:"CNY",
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

const missing = (s,patch={})=>({...result(s),
  nextStart:"2026-01-19",nextEnd:"2026-01-25",nextAsOf:"2026-01-26T00:00",currency:"AUD",zone:"UTC",
  items:[{product:"A",baseline:week(100,"-100.00"),current:{...week(7,null),cost:null}}],
  nextGaps:[{product:"A",date:"2026-01-22",row:5,column:"G",field:"NetVariableCost",reason:"missing_cost"}],
  ...patch});
const january=()=>({...report(),currency:"AUD",zone:"UTC",end:"2026-01-18",start:"2026-01-05",asOf:"2026-01-19T00:00",
  findings:[{...finding,product:"A"}],items:[{product:"A",weeks:[prior,week(100,"-100.00")],rank:1}]});

for(const lang of ["zh-CN","en"]){
  test("Week three locates every missing field and distinguishes the baseline · "+lang,()=>{
    document.documentElement.lang=lang;
    const cn=lang==="zh-CN",s=january(),data=missing(s);
    data.nextGaps.push({product:"A",date:"2026-01-22",row:5,column:"F",field:"RefundAmount",reason:"missing_refund"});
    const html=outcome(data,new Map(),"Unknown");
    for(const value of ["2026-01-22","G5","F5","NetVariableCost","RefundAmount","A"]){
      assert.ok(html.includes(value),value);
    }
    assert.match(html,cn?/缺少净变动成本/:/Missing net variable cost/);
    assert.match(html,cn?/缺少已结算退款/:/Missing settled refund/);
    assert.doesNotMatch(html,/达到目标|Target reached/);
    const earlier=missing(s,{items:[{product:"A",baseline:week(100,null),current:week(7,"623.00")}],nextGaps:[]});
    assert.match(outcome(earlier,new Map(),"Unknown"),cn?/基期证据不足/:/Missing baseline evidence/);
  });
}

test("Correction locations must belong to the approved products, period, missing measures and sales basis",async()=>{
  const s=january(),data=missing(s),gap=data.nextGaps[0],file=new File(["input"],"s.csv");
  const run=(nextGaps,scope=s)=>requestNext(async()=>({...data,nextGaps,basis:scope.basis}),
    file,file,scope,data.nextAsOf,new AbortController().signal);
  assert.deepEqual((await run([gap])).nextGaps,[gap]);
  for(const patch of [{row:1},{row:2.1},{row:2002},{field:"SalesAmount"},{reason:"other"},
    {date:"2026-01-26"},{date:"2026-01-18"},{product:"B"},{column:"F"}]){
    await assert.rejects(run([{...gap,...patch}]),stops("changed"));
  }
  for(const bad of [null,[],[gap,gap],[null],undefined])await assert.rejects(run(bad),stops("changed"));
  const refund={...gap,column:"F",field:"RefundAmount",reason:"missing_refund"};
  await assert.rejects(run([refund],{...s,basis:"net"}),stops("changed"));
});

test("A corrected week keeps the first result and the original decision, execution, time and factors",()=>{
  const s=january(),data=missing(s),calls=[];
  const submit=el=>el.onsubmit({preventDefault(){}});
  const formNode=()=>({reportValidity:()=>true});
  const choice={...formNode(),elements:{choice:{},plan:{}},values:form};
  const execution={...formNode(),values:{...action,date:"2026-01-20"}};
  let editable=choice,proofReads=0,entryText="",corrector="";
  const entry={
    set innerHTML(value){entryText=value;editable=value.includes('name="action"')?execution:null;},
    querySelector:selector=>selector==="form"?editable:{focus(){}}
  };
  const firstConsent={checked:true},initial={...formNode(),elements:{factors:{value:"Traffic unknown"}}};
  const output={focus(){},scrollIntoView(){},querySelector:()=>({insertAdjacentHTML(_,html){
    corrector=html;
    Object.assign(nodes,{wkCorrection:formNode(),correctedFile:{files:["revised"]},nextConfirm:{checked:false},wkRepeat:{}});
  }})};
  const nodes={entry0:entry,nextForm:initial,nextConfirm:firstConsent,nextFile:{files:["first"]},
    nextAsOf:{value:data.nextAsOf},wkNext:{remove(){}},wkReview:{querySelectorAll:()=>[]},wkOutcome:output};
  const reportNode={querySelector:selector=>nodes[selector.slice(1)]};
  const corrected=missing(s,{nextRevision:"b2",followupReceipt:"second",nextGaps:[],
    items:[{product:"A",baseline:week(100,"-100.00"),current:week(7,"623.00")}]});
  const previous=globalThis.FormData;
  globalThis.FormData=class{constructor(node){return Object.entries(node.values);}};
  try{
    bindReview(reportNode,s,done=>{proofReads++;done();},(file,time,done)=>{
      calls.push([file,time]);
      done(calls.length<3?data:corrected);
    },err=>{throw err;});
    submit(choice);submit(execution);
    const locked=entryText;
    assert.match(locked,/demo-001/);
    submit(initial);
    const original=output.innerHTML;
    assert.match(original,/G5/);
    assert.match(corrector,/correctedFile/);
    assert.match(corrector,/nextConfirm/);
    assert.doesNotMatch(corrector,/nextAsOf|name="factors"|checked/);
    // Only a fresh opt-in can submit a new file. Old decision controls stay locked.
    submit(choice);submit(execution);submit(initial);submit(nodes.wkCorrection);
    nodes.nextConfirm.checked=true;
    nodes.wkCorrection.oninput({target:nodes.correctedFile});
    submit(nodes.wkCorrection);
    assert.equal(calls.length,1);
    nodes.correctedFile.files=["same"];
    nodes.nextConfirm.checked=true;
    submit(nodes.wkCorrection);
    assert.match(nodes.wkRepeat.textContent,/已复盘/);
    assert.equal(output.innerHTML,original);
    assert.equal(nodes.nextConfirm.checked,false);
    nodes.correctedFile.files=["revised"];
    initial.elements.factors.value="Changed";
    nodes.nextAsOf.value="2026-01-28T00:00";
    nodes.nextConfirm.checked=true;
    submit(nodes.wkCorrection);
    assert.equal(nodes.nextConfirm.checked,false);
    assert.deepEqual(calls,[["first",data.nextAsOf],["same",data.nextAsOf],["revised",data.nextAsOf]]);
    assert.equal(proofReads,2);
    assert.equal(entryText,locked);
    const latest=output.innerHTML.split("<details>")[0];
    assert.match(latest,/623\.00/);
    assert.match(latest,/达到目标/);
    assert.match(latest,/Traffic unknown/);
    assert.doesNotMatch(latest,/Changed|G5|缺少|证据不足/);
    assert.ok(output.innerHTML.includes(original));
    assert.match(output.innerHTML,/先前结果.*b1/);
    assert.doesNotMatch(output.innerHTML,/temporary|demo-001|private-|followupReceipt/);
  }finally{globalThis.FormData=previous;}
});
