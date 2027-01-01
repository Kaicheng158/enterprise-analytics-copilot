import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {journalView,journalRequest,mountJournal,rollingReport} from "../weekly-journal.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const scope={rule:"weekly-v4",zone:"Asia/Shanghai",currency:"CNY",basis:"gross"};
const product='<A & "sku">';
const week={days:7,units:101,sales:"100.00",cost:"210.00",refund:"0.00",contribution:"-110.00"};
const items=[{product,weeks:[week,week]}];
const example=()=>{
  const baseline={...scope,start:"2026-02-23",end:"2026-03-08",asOf:"2026-03-09T10:00",
    revision:"base1",findings:[{product,kind:"risk",urgency:"soon"}],items};
  const report={nextStart:"2026-03-09",nextEnd:"2026-03-15",nextAsOf:"2026-03-16T10:00",revision:"version1",
    items:[{product,weeks:[week,{...week,cost:null,contribution:null}],delta:null}],
    nextGaps:[{product,date:"2026-03-12",column:"G",row:5,field:"NetVariableCost",reason:"missing_cost"}]};
  const record={product,choice:"accept",owner:"<owner>",reason:"<reason>",target:"0.00",plan:"",
    action:"<action>",date:"2026-03-09",proof:"<proof>",factors:"<factors>",reviewOn:"2026-03-16",
    recordedAt:1773216000,status:"insufficient",met:null,delta:null};
  return {version:"a".repeat(32),expires:Math.floor(Date.now()/1000)+86400,baseline,records:[record],reports:[report]};
};

for(const lang of ["en","zh-CN"]){
  const cn=lang==="zh-CN";
  test("Saved weekly journal separates permissions, decisions and missing locations · "+lang,()=>{
    document.documentElement.lang=lang;
    const html=journalView(example());
    assert.equal((html.match(/type="checkbox" required/g)||[]).length,4);
    assert.doesNotMatch(html,/checked|<owner>|<action>|<proof>|<reason>|<factors>|<A &|NaN/);
    assert.match(html,/&lt;A &amp; &quot;sku&quot;&gt;/);
    for(const id of ["wjRecord","wjNext","wjForget","wjErase","wjExample"])assert.ok(html.includes('id="'+id+'"'));
    assert.match(html,/G5/);
    assert.match(html,cn?/缺少净变动成本/:/Missing net variable cost/);
    assert.match(html,cn?/证据不足/:/Missing evidence/);
    assert.doesNotMatch(html,/Target reached|达到目标|Below target|未达目标/);
    assert.match(html,cn?/不能证明/:/does not prove/);
  });
  test("Revision and self-reported history remain reviewable · "+lang,()=>{
    document.documentElement.lang=lang;
    const state=example();
    state.records.push({...state.records[0],afterReport:true,status:"observed",delta:"733.00"});
    state.records[0].status="superseded";
    state.reports.push({...state.reports[0],items:[{product,weeks:[week,{...week,contribution:"623.00"}],
       delta:"733.00"}],revision:"version2",nextGaps:[]});
    const html=journalView(state);
    for(const value of ["version1","version2","733.00","623.00","G5"])assert.ok(html.includes(value));
    assert.match(html,cn?/已修订/:/Revised/);
    assert.match(html,cn?/历史决策/:/Earlier decisions/);
    assert.match(html,cn?/结果出具后补录/:/Recorded after results/);
    assert.doesNotMatch(html,/Target reached|达到目标|Below target|未达目标/);
  });
}

test("Summary reuse and review issue distinct POSTs with no redirect, cache or private query",async()=>{
  const signal=new AbortController().signal,state=example(),requests=[];
  const request=async(path,init)=>{
    requests.push(path);
    assert.equal(init.method,"POST");assert.equal(init.cache,"no-store");assert.equal(init.redirect,"error");
    assert.equal(init.signal,signal);
    if(path.endsWith("/load"))assert.deepEqual(JSON.parse(init.body),{});
    if(path.endsWith("/save/xlsx")){
      assert.equal(init.headers["X-Retain"],"summary-28d");
      assert.equal(JSON.parse(init.headers["X-Weekly"]).receipt,"report");
      assert.equal(init.body.name,"source.XLSX");
    }
    if(path.endsWith("/next/csv")){
      assert.equal(init.headers["X-Retain"],undefined);
      assert.equal(JSON.parse(init.headers["X-Weekly"]).version,state.version);
      assert.equal(init.body.name,"next.csv");
    }
    return state;
  };
  await journalRequest(request,"load",{},signal);
  await journalRequest(request,"save",{until:state.expires,confirmed:true,receipt:"report"},signal,new File(["a"],"source.XLSX"));
  await journalRequest(request,"next",{...scope,version:state.version,confirmed:true},signal,new File(["b"],"next.csv"));
  assert.deepEqual(requests,["/weekly-journal/load","/weekly-journal/save/xlsx","/weekly-journal/next/csv"]);
});

test("Unchecked consents, invalid format, oversized files and expired authorizations never write",async()=>{
  const signal=new AbortController().signal,request=async()=>assert.fail("unexpected request");
  for(const op of ["save","next","record","forget-actions","erase"]){
    await assert.rejects(journalRequest(request,op,{},signal,new File(["a"],"data.csv")),{code:"weekly_confirm"});
  }
  const opts={confirmed:true,until:1};
  await assert.rejects(journalRequest(request,"save",opts,signal,new File(["a"],"bad.txt")),{code:"weekly_format"});
  await assert.rejects(journalRequest(request,"save",opts,signal,new File(["a"],"a.csv")),{code:"weekly_expired"});
  await assert.rejects(journalRequest(request,"next",opts,signal,{name:"a.csv",size:2*1024*1024+1}),{code:"weekly_limit"});
  await assert.rejects(journalRequest(async()=>({...example(),expires:1}),"load",{},signal),{code:"weekly_expired"});
});

test("No fetch on open, no retained form on close, one outstanding request and no stale render",async()=>{
  const nodes=new Map(),calls=[];
  const node=id=>{
    if(!nodes.has(id))nodes.set(id,{querySelector:node,querySelectorAll:()=>[],focus(){}});
    return nodes.get(id);
  };
  const root=node("#wkJournal");
  const journal=mountJournal(root,(path,init)=>new Promise(resolve=>calls.push({path,init,resolve})),()=>true,()=>"failed");
  journal.reset();root.open=true;root.ontoggle();
  assert.equal(calls.length,0);
  const first=node("#wjLoad").onclick();
  node("#wjLoad").onclick();
  assert.equal(calls.length,1);
  assert.equal(journal.busy(),true);
  root.open=false;root.ontoggle();
  assert.equal(calls[0].init.signal.aborted,true);
  assert.equal(journal.busy(),false);
  calls[0].resolve(example());await first;
  assert.doesNotMatch(root.innerHTML,/owner|wjRecord|wjNext/);
  root.open=true;
  const second=node("#wjLoad").onclick();
  calls[1].resolve({version:"b",expires:Math.floor(Date.now()/1000)+30,baseline:null,
    incompatible:true,records:[],reports:[]});
  await second;
  assert.match(root.innerHTML,/wjErase/);
  assert.doesNotMatch(root.innerHTML,/wjRecord|wjNext/);
  journal.reset();
});

for(const lang of ["en","zh-CN"]){
  test("Late self-reports show the measured change but never a target verdict · "+lang,()=>{
    document.documentElement.lang=lang;
    const state=example(),cn=lang==="zh-CN";
    state.records[0]={...state.records[0],status:"observed",late:true,delta:"733.00",met:null};
    const html=journalView(state);
    assert.match(html,cn?/期后补录，不判断达标/:/Retroactive entry · no target verdict/);
    assert.match(html,cn?/第三周结束前/:/before both the end of week three/);
    assert.match(html,/733.00 CNY/);
    assert.doesNotMatch(html,/Target reached|达到目标|Below target|未达目标/);
    assert.doesNotMatch(journalView({...state,records:[{...state.records[0],met:true}]}),/Target reached|达到目标/);
  });
}

function panel(){
  const nodes=new Map(),calls=[];
  const node=id=>{
    if(!nodes.has(id))nodes.set(id,{querySelector:node,querySelectorAll:()=>[],focus(){},
      closest:node,reportValidity:()=>true});
    return nodes.get(id);
  };
  const root=node("#wkJournal"),state=example(),form=node("#wjRecord");
  state.baseline.findings.push({product:"second",kind:"risk",urgency:"soon"});
  state.reports.push({...state.reports[0],revision:"version2"});
  const fields=form.elements=Object.fromEntries(["product","choice","owner","reason","plan","target",
    "action","date","proof","factors","consent"].map(k=>[k,node(k)]));
  fields.product.value=product;
  const next=node("#wjNext").elements={confirmed:{checked:true},nextAsOf:{value:"2026-03-16T10:00"},
    file:{files:[new File(["a"],"next.csv")]}};
  node("#wjErase").elements={confirmed:{checked:true}};
  const request=async(path,init)=>{
    calls.push(path);
    if(path.endsWith("/erase"))return {version:"",expires:0,baseline:null,reports:[],records:[]};
    if(path.includes("/next/"))return {...state,matchedRevision:1};
    return state;
  };
  const journal=mountJournal(root,request,()=>true,()=>"failed");
  journal.reset();root.open=true;
  const submit=async id=>{
    node(id).onsubmit({preventDefault(){}});
    await new Promise(resolve=>setImmediate(resolve));
  };
  return {journal,root,calls,fields,next,node,submit};
}

test("A draft blocks reload, switch, compare and collapse. Explicit discard restores saved values.",async t=>{
  const {journal,root,calls,fields,next,node,submit}=panel();
  t.after(()=>journal.reset());
  await node("#wjLoad").onclick();
  assert.equal(fields.proof.value,"<proof>");
  fields.proof.value="pending";
  await node("#wjLoad").onclick();
  await submit("#wjNext");
  assert.equal(next.confirmed.checked,false);
  fields.product.value="second";fields.product.onchange();
  assert.equal(fields.product.value,product);
  assert.equal(fields.proof.value,"pending");
  root.open=false;root.ontoggle();
  assert.equal(root.open,true);
  assert.match(node("#wjDraft").textContent,/Save your decision/);
  assert.deepEqual(calls,["/weekly-journal/load"]);
  node("#wjDiscard").onclick();
  assert.equal(fields.proof.value,"<proof>");
  assert.equal(fields.consent.checked,false);
  assert.equal(journal.guard(),false);
  fields.product.value="second";fields.product.onchange();
  assert.equal(fields.product.value,"second");
  assert.equal(fields.proof.value,"");
});

test("A decision draft never blocks confirmed withdrawal",async t=>{
  const {journal,calls,fields,node,submit}=panel();
  t.after(()=>journal.reset());
  await node("#wjLoad").onclick();
  fields.owner.value="draft";
  assert.equal(journal.guard(),true);
  await submit("#wjErase");
  assert.deepEqual(calls,["/weekly-journal/load","/weekly-journal/erase"]);
  assert.equal(journal.guard(),undefined);
});

test("Reimporting a superseded version explains why the current report did not change",async t=>{
  const {journal,calls,node,submit}=panel();
  t.after(()=>journal.reset());
  await node("#wjLoad").onclick();
  await submit("#wjNext");
  assert.deepEqual(calls,["/weekly-journal/load","/weekly-journal/next/csv"]);
  assert.match(node("#wjMessage").textContent,/earlier revision 1.*not applied.*Revision 2 is still current/);
});

function rollingData(tx){
  const week={week:"2026-01-05",through:"2026-01-11",days:7,items:4500,qty:12345,net:9876543,contribution:789};
  const w2={...week,week:"2026-01-12",through:"2026-01-18",net:300,contribution:-100};
  const w3={...week,week:"2026-01-19",through:"2026-01-25",net:400,contribution:null};
  const baseline={...scope,rule:"rolling-v1",zone:"UTC",transactions:tx,metric:tx?"net":"contribution",
    start:week.week,end:w2.through,asOf:"2026-01-19T00:00",revision:"old",items:[{product,weeks:[null,w2]}],
    findings:[{product,kind:"watch"}],weeks:[week,w2],comparable:true,gaps:[],gapCount:0};
  const report={nextStart:w3.week,nextEnd:w3.through,week:w3,revision:"third1",comparable:false,reasons:["coverage","products"],
    items:[{product,weeks:[w2,w3],delta:"never expose"}],gaps:[["products","<G5>","missing"]],gapCount:1};
  return {...example(),baseline,reports:[report]};
}

for(const lang of ["en","zh-CN"]){
  test("Transactions preserve observed net amounts while withholding profit and ineligible changes · "+lang,()=>{
    document.documentElement.lang=lang;
    const data=rollingData(true),r=data.reports[0];
    r.gaps.push(["products","","transaction_cost"]);r.gapCount++;
    const html=journalView(data);
    assert.match(html,/98,765.43/);
    assert.match(html,/Net amount|净交易额/);assert.match(html,/Not comparable|暂不可比/);
    assert.match(html,/No verified costs|缺少已核实成本/);
    assert.doesNotMatch(html,/never expose|7\.89|-1\.00|Contribution|贡献额|<G5>|<A &|undefined|NaN|id="wjNext"/);
    assert.match(html,/&lt;G5&gt;/);
    for(const id of ["wjRecord","wjProject","wjForget","wjErase"])assert.ok(html.includes('id="'+id+'"'));
  });
  test("Daily contribution retains zeroes, unavailable amounts, actual deltas and previous versions · "+lang,()=>{
    document.documentElement.lang=lang;
    const data=rollingData(false),r=data.reports[0],last={...r.week,contribution:0};
    const before=rollingReport(data.baseline,r);
    assert.match(before,/—/);assert.doesNotMatch(before,/never expose/);
    data.reports.push({...r,revision:"third2",comparable:true,reasons:[],week:last,
      items:[{product,weeks:[data.baseline.weeks[1],last],delta:"1.00"}],gaps:[],gapCount:0});
    const html=journalView(data);
    for(const text of ["third1","third2","7.89","-1.00",">0.00<",">1.00<","&lt;G5&gt;"])assert.ok(html.includes(text));
    assert.match(html,/Previous review|历史复盘/);
    assert.match(html,/does not prove|不能证明/);
    assert.doesNotMatch(html,/never expose/);
  });
}

test("Saved review reopens the all-product sensitivity check without any raw attachment",()=>{
  document.documentElement.lang="zh-CN";
  const data=rollingData(true),r=data.reports[0];
  data.baseline.currency="XXX";
  r.investigation={rule:"signed-net-review-v1",net:[300,400],delta:100,growth:"33.33",drivers:[],
    reasons:["coverage","products"],reversalCount:1,reversals:50,focusTies:1,
    focus:{sku:"<B>",net:[0,-50],delta:-50,refunds:[0,50],present:[false,true]},
    adjusted:{net:[300,450],delta:150,growth:"50.00",days:[7,6]}};
  const html=journalView(data);
  for(const text of ["原表未注明币种","&lt;B&gt;","33.33%","50.00%","暂不可比"])assert.ok(html.includes(text),text);
  assert.doesNotMatch(html,/<B>|never expose|undefined|NaN/);
  assert.ok(html.indexOf("最新复盘")<html.indexOf('id="wjRecord"'));
});
test("Reopening from a project dialog rechecks access and cannot discard decision edits",async t=>{
  const {journal,root,calls,fields}=panel();
  t.after(()=>journal.reset());
  root.scrollIntoView=()=>{};
  assert.equal(journal.accept(example(),"Saved."),true);
  await journal.reveal();
  assert.deepEqual(calls,["/weekly-journal/load"]);
  fields.reason.value="local draft";
  assert.equal(journal.accept(example(),"Saved."),false);
  await journal.reveal();
  assert.equal(fields.reason.value,"local draft");
  assert.deepEqual(calls,["/weekly-journal/load"]);
});
