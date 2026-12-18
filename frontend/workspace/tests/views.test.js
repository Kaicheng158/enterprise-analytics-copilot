import test from "node:test";
import assert from "node:assert/strict";
import {bars, chartLimit, matches} from "../../product-upload/views.js";

test("exact labels, common scale and zero baseline for positive, negative and flat sales",()=>{
  const values = ["-20.00","10.00","0.00","-0.00"];
  const points = bars(values);
  assert.deepEqual(points.map(p=>p.value),values);
  assert.deepEqual(points.map(p=>p.width),[50,25,0,0]);
  assert.deepEqual(points.map(p=>p.negative),[true,false,false,false]);
  assert.ok(points.every(p=>p.origin===50));
  assert.deepEqual(bars(["0.00","0.00"]).map(p=>p.width),[0,0]);
  assert.deepEqual(bars(["47.00","47.00"]).map(p=>p.width),[100,100]);
  assert.deepEqual(bars(["0.00","47.00"]).map(p=>p.width),[0,100]);
});

test("display precision survives beyond safe integer cents",()=>{
  const amounts=["9007199254740992.01","9007199254740992.02"];
  assert.deepEqual(bars(amounts).map(p=>p.value),amounts);
  for (const bad of ["NaN","0.1","1e4","<svg>"]) assert.throws(()=>bars([bad]));
});

test("a complete series or an explicit reason, never a truncated chart",()=>{
  for (const count of [2,24,32]) assert.equal(chartLimit(count,true),null);
  for (const count of [33,48,100]) assert.equal(chartLimit(count,true),"capacity");
  assert.equal(chartLimit(2,false),"unsupported");
});

test("equal totals alone do not authorize switching",()=>{
  const original={task_id:"child",status:"completed",report:{amounts:["1.00","1.00"],
    currency:"EUR",revision_id:"v1",parent_id:"first",normalized:"digest",
    receipts:["one","two"],parent_receipts:["three","four"],source_rows:[[2],[3]]}};
  assert.equal(matches(original,structuredClone(original)),true);
  assert.equal(matches(original,{...original,task_id:"other"}),false);
  for (const delta of [{currency:"USD"},{revision_id:"v2"},{normalized:"other"},
    {parent_id:"latest"},{receipts:["one"]},{parent_receipts:["four","three"]},
    {amounts:["1.00","1.01"]},{source_rows:[[3],[2]]}]) {
    assert.equal(matches(original,{...original,report:{...original.report,...delta}}),false);
  }
});
