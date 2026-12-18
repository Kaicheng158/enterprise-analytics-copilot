import test from "node:test";
import assert from "node:assert/strict";
import {chart,describe,evidence,money,conversation,pinIndex,report} from "../views.js";

globalThis.document={documentElement:{lang:"en"}};
const s={months:["2024-12","2025-01","2025-02"],regions:["West","East"],currency:"USD",
  totals:["0","50","10"],values:[["0","0"],["25","25"],["-15","25"]],version:1,
  filename:"<unsafe>",lines:[[2,3],[4,5],[6,7]],receipts:[]};
const f={m:2,r:-1,kind:"trend"};
const data={sources:[s],doc:{cursor:0,logs:[{q:"<input>",focus:f}],pins:[{index:0,focus:f}]}};

test("minor units remain exact beyond Number and negative signs are preserved",()=>{
  assert.equal(money("9007199254740993"),"90,071,992,547,409.93");
  assert.match(describe([s],f)[0],/-0.40 \(-80.00%\)/);
  assert.match(describe([s],{...f,m:1})[0],/N\/A/);
});
test("rank retains ties and a negative contribution is not a cause",()=>{
  assert.match(describe([s],{...f,m:1,kind:"rank"})[0],/West, East/);
  const d=describe([s],{...f,kind:"regions"});
  assert.match(d[0],/West -0.40/);
  assert.match(d[1],/do not establish cause/);
});
test("revision direction is independent of entry point",()=>{
  const newer={...s,version:3,totals:["0","50","2"]};
  const compare={...f,kind:"versions"};
  assert.deepEqual(describe([newer,s],compare),describe([s,newer],compare));
  assert.match(describe([newer,s],compare)[0],/V1 USD 0.10 → V3 0.02 \(-0.08\)/);
});
test("questions and filenames remain inert",()=>{
  assert.ok(!conversation(data).includes("<input>"));
  assert.match(evidence(data),/&lt;unsafe&gt;/);
  assert.ok(!report(data).includes("<input>"));
});
test("pinned focus differs from other positions in the same turn",()=>{
  assert.equal(pinIndex(data.doc,0,f),0);
  assert.equal(pinIndex(data.doc,0,{...f,r:0}),-1);
});
test("heat cells and long series retain all coordinates",()=>{
  assert.equal(chart([s],{...f,kind:"heat"}).match(/data-action="cell"/g).length,6);
  for(const n of [24,32,33,48,200]){
    const months=Array.from({length:n},(_,i)=>String(i));
    const source={...s,months,totals:months,values:months.map(x=>[x]),regions:["A"]};
    const svg=chart([source],f);
    assert.equal(svg.match(/role="button"/g).length,n);
    assert.ok(!svg.includes("NaN"));
  }
});
