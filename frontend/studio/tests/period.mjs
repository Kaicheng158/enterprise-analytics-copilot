import test from "node:test";
import assert from "node:assert/strict";
import {periodPanel} from "../views.js";
globalThis.document={documentElement:{lang:"en"}};
const months=["2023-11","2023-12"];
const f={r:-1,kind:"trend",topic:"counter"};
const review={months, revision:"rev",task:"t",region:-1,status:"short",hits:[]};
const source={months,regions:[],id:"rev",task:"t",reviews:{"-1":review}};

test("reject stale results even when periods line up",()=>{
  for(const part of [{task:"other"},{revision:"peer"},{region:1},{months:["2022-01"]}]){
    assert.throws(()=>periodPanel({...source,reviews:{"-1":{...review,...part}}},f));
  }
  assert.equal(periodPanel(source,{...f,kind:"versions"}),"");
  assert.match(periodPanel(source,f),/insufficient/);
});

test("all hits and counterexamples stay visible without trusting HTML",()=>{
  const range=Array.from({length:14},(_,i)=>String(i));
  const data={...source,months:range,regions:["<West>","East"],currency:"USD",totals:range,
    reviews:{"-1":{...review,months:range,status:"candidate",cutoff:"200",
      hits:[{index:1,delta:"200",echo:[13]},{index:2,delta:"-201",echo:[],parts:["-211","10"]}]}}};
  const str=periodPanel(data,f);
  assert.equal(str.match(/<li>/g).length,2);
  assert.match(str,/Similar movement/);
  assert.match(str,/&lt;West&gt;/);
  assert.ok(!str.includes("<West>"));
  document.documentElement.lang="zh-CN";
  assert.match(periodPanel(data,f),/相似变化/);
});
