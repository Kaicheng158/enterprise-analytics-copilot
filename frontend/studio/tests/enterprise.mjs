import test from "node:test";
import assert from "node:assert/strict";
import {mountLab,resultHTML} from "../enterprise.js";

const report={state:"review",missing:[],findings:[["loss","<b>SKU</b>",2000,"2026-03-09"]],
  customers:[],invoices:[],stock:[],products:[{week:"2026-03-09",sku:"<X>",qty:100,sales:20000,cost:12000,refunds:10000,contribution:-2000}]};
test("No enterprise controls outside the synthetic rehearsal",()=>{
  globalThis.document={documentElement:{lang:"en"}};
  assert.equal(mountLab({},null,null),undefined);
});
for(const lang of ["en","zh-CN"])test("Show negative contribution and missing evidence safely · "+lang,()=>{
  globalThis.document={documentElement:{lang}};
  const html=resultHTML(report,[["products","2026-03-09","contribution",8000,-2000]]);
  assert.ok(html.includes("$80.00")&&html.includes("-$20.00")&&html.includes("&lt;X&gt;"));
  assert.ok(!html.includes("<b>SKU</b>"));
  const incomplete=resultHTML({...report,state:"incomplete",findings:[],missing:["customers"]},[]);
  assert.match(incomplete,/role="alert"/);assert.doesNotMatch(incomplete,/No flags|无异常/);
});

for(const lang of ["en","zh-CN"])test("Transaction diagnostics show reversals, preview bounds and no inferred profit · "+lang,()=>{
  globalThis.document={documentElement:{lang}};
  const html=resultHTML({...report,summary:{products:{groups:2150,transactions:true},customers:{groups:3300,rows:7234}},
    findings:[["reversal","<Trial>",1150,"2026-03-09"]],
    products:[{week:"2026-03-09",sku:"<Trial>",qty:81,sales:10000,refunds:1150,net:8850,rows:[7,9],rowCount:1244}],
    customers:[{customer:"<Trial>",last:"2026-03-15",days:3,state:"current",rows:[15]}]
  },[],false,{chosen:{products:true,customers:true},basis:"net"});
  assert.match(html,/1 \/ 2150/);assert.match(html,/1 \/ 3300/);
  assert.match(html,/7, 9 \/ 1244/);assert.match(html,/88\.50/);
  assert.match(html,/Positive sales|正向销售额/);assert.match(html,/Reversals|冲销额/);
  assert.match(html,/Profit cannot be inferred|不能推断成本或利润/);
  assert.doesNotMatch(html,/<Trial>|Net sales|净销售额|商品贡献额|Product contribution/);
});
