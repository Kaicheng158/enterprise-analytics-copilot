import test from "node:test";
import assert from "node:assert/strict";
import {pairReport,heading} from "../reconciliation.js";
globalThis.document={documentElement:{lang:"en"}};

test("trace, file escaping and exact cents on the reconciliation page",()=>{
  const item={cents:"9100000000000001",day:"2024-05-01",line:3};
  const doc={kind:"reconcile"};
  const source={name:"<img>",filename:"a.csv",version:2,period:"2024-05",currency:"EUR",receipts:["1","2"]};
  const report=pairReport({sources:[source,source],reconciliation:{
    counts:{},parts:{equal:"0",changed:"0",orders:"0",settlements:"0"},
    due:item.cents,paid:"0",delta:"-"+item.cents,rows:[{key:"A",due:item,paid:null,delta:"-"+item.cents,status:"orders"}]
  }});
  assert.ok(report.includes(heading(doc))&&report.includes("91,000,000,000,000.01"));
  assert.ok(!report.includes("<img>")&&report.includes("row 3")&&report.includes("—"));
});
