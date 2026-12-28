import assert from "node:assert/strict";
import test from "node:test";
import {matchForm,ruleDelta} from "../operating-file.js";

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
