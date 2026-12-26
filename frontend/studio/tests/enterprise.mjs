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
