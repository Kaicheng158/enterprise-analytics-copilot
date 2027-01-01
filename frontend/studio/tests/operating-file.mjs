import assert from "node:assert/strict";
import test from "node:test";
import {projectSettings,saveError,matchForm,ruleDelta,rollingAction,rollingForm,weeklyWindow,writeRolling} from "../operating-file.js";

for(const lang of ["en","zh-CN"]){
  test("Check ambiguous fields and require explicit sales basis and coverage · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const sheet={kind:"products",title:"<Daily>",labels:["<name>","Product"],columns:{sku:[0,1]},
      uncertain:["sku"],missing:[],through:"2026-01-18",currency:"AUD"};
    const form=matchForm({options:[sheet]});
    assert.ok(form.includes("&lt;Daily&gt;")&&form.includes("&lt;name&gt;")&&!form.includes("<name>"));
    assert.match(form,/<details open>/);
    assert.match(form,/data-key="sku" required[^>]*>\s*<option value="">/);
    assert.match(form,/name="basis" required>\s*<option value="">/);
    assert.match(form,/required type="checkbox" name="confirmed"/);
    assert.match(form,/value="2026-01-18"/);
    const ambiguous=matchForm({options:[sheet,{...sheet,title:"Other"}]});
    assert.doesNotMatch(ambiguous,/type="checkbox" checked/);
    const incomplete=matchForm({options:[{...sheet,missing:["qty"]}]});
    assert.match(incomplete,/role="alert"/);
    assert.doesNotMatch(incomplete,/type="submit"/);
    assert.ok(incomplete.includes(lang==="zh-CN"?"发货数量":"Shipped units"));
  });
}


test("Rule comparison keeps the product-week key and never converts an unknown to zero",()=>{
  const data={products:[{week:"W1",sku:"A",contribution:100},{week:"W2",sku:"A",contribution:null}],
    stock:[{id:"L1",state:"stale"}],customers:[]};
  const next={products:[{week:"W2",sku:"A",contribution:0},{week:"W1",sku:"A",contribution:100}],
    stock:[{id:"L1",state:"new"}],customers:[]};
  assert.deepEqual(ruleDelta(data,next),[
    ["products","W2 · A","contribution",null,0],["stock","L1","state","stale","new"]]);
  assert.deepEqual(ruleDelta(data,data),[]);
});

import {weeklyTotals} from "../operating-file.js";
for(const lang of ["en","zh-CN"]){
  test("Weekly totals separate net sales, contribution, and unavailable weeks · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const stats={included:539233,rows:550000,excluded:10767,normalizedPrices:52,
      weeks:[{week:"2026-01-05",through:"2026-01-11",days:7,items:5000,qty:1234567,net:20000,contribution:-1000},
        {week:"2026-01-12",through:"2026-01-18",days:0,items:0,qty:null,net:null,contribution:null}]};
    const html=weeklyTotals(stats);
    for(const str of ["539,233","550,000","10,767","1,234,567","200.00","-10.00","—","52"])assert.ok(html.includes(str));
    assert.equal(weeklyTotals({weeks:[]}),"");
    const tx=weeklyTotals({...stats,transactions:true});
    assert.ok(!tx.includes("-10.00"));
    assert.ok(tx.includes(lang==="zh-CN"?"净交易额":"Net amount"));
    const sheet={kind:"products",transactions:true,title:"Ledger",columns:{price:[0],qty:[1]},
      missing:[],labels:["Unit price","Quantity"],uncertain:[]};
    const form=matchForm({options:[sheet]});
    for(const mode of ["single","recent","pair"])assert.ok(form.includes('value="'+mode+'"'));
    assert.ok(form.includes(lang==="zh-CN"?"带符号数量":"Signed units"));
  });
}

const emptyJournal={baseline:null,version:"",records:[],reports:[]};
const saved={...emptyJournal,baseline:{rule:"rolling-v1",currency:"AUD",basis:"net",transactions:true,end:"2026-01-18"},
  version:"initial",expires:Math.floor(Date.now()/1000)+5000};
const options={chosen:{products:{sheet:0,mapping:{sku:0,price:1,day:2,qty:3}}},
  confirmed:true,through:"2026-01-18",period:"recent",basis:"net",currency:"AUD",cycle:30,age:60};
const third={...options,period:"single",through:"2026-01-25"};

for(const lang of ["en","zh-CN"])test("Historical replay holds out seven days with two independent opt-ins · "+lang,()=>{
  globalThis.document={documentElement:{lang}};
  const chart={kind:"products",title:"Sales",labels:["UnitPrice"],columns:{price:[0]},transactions:true,
    uncertain:[],missing:[],from:"2026-01-05",through:"2026-01-25"};
  const info={options:[chart]};
  assert.match(matchForm(info,emptyJournal),/id="opHistory"/);
  assert.doesNotMatch(matchForm(info,saved),/id="opHistory"/);
  assert.doesNotMatch(matchForm(info),/id="opHistory"/);
  assert.doesNotMatch(matchForm({options:[{...chart,through:"2026-01-24"}]},emptyJournal),/id="opHistory"/);
  assert.deepEqual(weeklyWindow(chart.through,"history"),{
    start:chart.from,through:"2026-01-18",period:"recent",review:{start:"2026-01-19",through:chart.through,period:"single"}});
  assert.deepEqual(weeklyWindow("2024-03-06","single"),{start:"2024-02-29",through:"2024-03-06",period:"single",review:null});
  const save=rollingForm("save",options.through),review=rollingForm("next",third.through);
  assert.match(save,/id="opConsent"/);assert.match(save,/id="opSave" disabled/);
  assert.match(review,/id="opReviewConsent"/);assert.match(review,/id="opReview" disabled/);
  assert.match(save,/2026-01-05 – 2026-01-18/);assert.match(review,/2026-01-19 – 2026-01-25/);
  assert.doesNotMatch(save+review,/ checked/);
  assert.match(save,/28/);assert.match(save,/清理|cleared/);assert.match(review,/清理|clear/);
});

test("Only a new baseline or an exact adjacent continuation can be persisted",()=>{
  assert.equal(rollingAction(emptyJournal,options,true),"save");
  assert.equal(rollingAction(saved,third,true),"next");
  assert.equal(rollingAction(saved,options,true),null);
  assert.equal(rollingAction({...saved,incompatible:true},third,true),null);
  assert.equal(rollingAction({...saved,baseline:{...saved.baseline,rule:"weekly-v4"}},third,true),null);
  assert.equal(rollingAction(saved,third,false),null);
  for(const change of [{confirmed:false},{basis:"gross"},{currency:"USD"},{through:"2026-01-26"},{period:"pair"},{chosen:{}}])
    assert.equal(rollingAction(saved,{...third,...change},true),null);
});

test("Save and recheck reuse a ticket, consent and version only. No file or result roundtrip.",async()=>{
  const calls=[],signal=new AbortController().signal;
  const request=async(path,init)=>{
    const next=path.endsWith("/next");
    calls.push(path);
    assert.equal(init.method,"POST");assert.equal(init.cache,"no-store");assert.equal(init.redirect,"error");
    assert.equal(init.signal,signal);
    assert.deepEqual(JSON.parse(init.body),{ticket:"match",choices:next?third:options,consent:true,version:next?"initial":""});
    return next?{...saved,version:"reviewed",reports:[{revision:"w3"}]}:saved;
  };
  const write=(s,choices,op,consent=true)=>writeRolling(request,"source","match",s,choices,true,op,consent,signal);
  for(const [s,choices,op] of [[emptyJournal,options,"save"],[saved,third,"next"]])
    await assert.rejects(write(s,choices,op,false),{code:"weekly_changed"});
  await assert.rejects(write({...saved,expires:1},third,"next"),{code:"weekly_changed"});
  await assert.rejects(write(saved,third,"save"),{code:"weekly_changed"});
  assert.deepEqual(calls,[]);
  assert.equal(await write(emptyJournal,options,"save"),saved);
  assert.equal((await write(saved,third,"next")).version,"reviewed");
  assert.deepEqual(calls,["/source/operating/save","/source/operating/next"]);
});

test("A hard stop in a later window gives the exact reference and a recovery path",()=>{
  globalThis.document={documentElement:{lang:"zh-CN"}};
  assert.match(saveError({code:"operating_issue",cell:"G5",reason:"date_measure"}),/G5.*日期.*上传/);
  assert.doesNotMatch(saveError({code:"operating_issue",cell:"private",reason:"money"}),/private/);
});

for(const lang of ["en","zh-CN"])test("Date order is visible before transaction replay · "+lang,()=>{
  globalThis.document={documentElement:{lang}};
  const sales={kind:"products",title:"Sales",labels:["InvoiceDate"],columns:{day:[0]},transactions:true,
    uncertain:[],missing:[],from:"2026-01-05",through:"2026-01-25"};
  for(const [dateOrder,en,zh] of [["mdy","month/day/year","月/日/年"],["dmy","day/month/year","日/月/年"]]){
    const html=matchForm({options:[{...sales,dateOrder}]},emptyJournal);
    assert.ok(html.includes(lang==="zh-CN"?zh:en));
    assert.match(html,/id="opHistory"/);
  }
  const blocked=matchForm({options:[{...sales,dateOrder:"unresolved",from:null,through:null}]},emptyJournal);
  assert.match(blocked,/YYYY-MM-DD/);
  assert.doesNotMatch(blocked,/id="opHistory"/);
});

for(const lang of ["en","zh-CN"]){
  test("Project defaults are optional and secondary controls start folded · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const html=projectSettings();
    assert.equal(html.match(/<details/g).length,2);
    assert.doesNotMatch(html,/<details[^>]* open/);
    assert.match(html,/select id="opCurrency" name="currency" aria-describedby="opCurrencyHint">\s*<option value="">/);
    assert.match(html,/name="basis" id="opRefunds" aria-describedby="opRefundHint">\s*<option value="">/);
    for(const code of ["CNY","AUD","USD","other"])assert.ok(html.includes('value="'+code+'"'));
    assert.match(html,/name="currencyCode"[^>]+required hidden disabled/);
    assert.match(html,/id="opRefundHint">[^<]*100[^<]*20[^<]*80/);
    assert.match(html,/<details class="opThresholds">[\s\S]*name="age"[^>]+min="14" max="180" value="60"[\s\S]*name="cycle"[^>]+min="7" max="120" value="30"/);
    assert.match(html,/id="opRulesTab" aria-pressed="true" aria-controls="opDefaults"/);
    assert.match(html,/id="opWeeklyTab" aria-pressed="false" aria-controls="opWeeklyPane"/);
    assert.match(html,/id="opWeeklyPane" hidden><\/div>\s*<form id="opDefaults">/);
    assert.doesNotMatch(html,/data-target=|wmMailSettings|wmToggle|销售额已扣退款吗|Are refunds deducted/);
    assert.match(html,lang==="en"?/Sales basis/:/销售额口径/);
    assert.match(html,lang==="en"?/Risk flags/:/风险提示/);
    assert.match(html,lang==="en"?/no shipments in 14 days/:/14 天没有出库/);
    assert.match(html,lang==="en"?/does not confirm churn/:/不代表已流失/);
    assert.match(html,/class="opHelpRules"[\s\S]*28/);
  });
  test("Per-run currency stays required with the same code picker · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const option={kind:"products",title:"Sales",labels:["UnitPrice"],columns:{price:[0]},
      transactions:true,uncertain:[],missing:[],from:"2026-03-01",through:"2026-03-31"};
    const html=matchForm({options:[option]});
    assert.match(html,/select id="opCurrency" name="currency" required>/);
    assert.match(html,/value="other"/);
    assert.match(html,/name="basis" required>/);
    assert.match(html,/required type="checkbox" name="confirmed"/);
    assert.doesNotMatch(html,/name="currency"[^>]*placeholder="AUD"/);
  });
}
