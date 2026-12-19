import test from "node:test";
import assert from "node:assert/strict";
import {mapping} from "../mapping.js";

const fields=[{name:"值"},{name:"month",role:"date"},{name:"地区",role:"region"}];
test("currency is required and type follows the edited role without reordering",()=>{
  const roles=["revenue","date","region"];
  assert.equal(mapping(fields,roles,""),null);
  const columns=mapping(fields,roles,"CNY");
  assert.deepEqual(columns.map(c=>c.name),fields.map(c=>c.name));
  assert.deepEqual(columns.map(c=>c.kind),["money","date","text"]);
  assert.equal(columns[0].unit,"CNY");
});
test("reject duplicate roles, contradictory units and repurposed region",()=>{
  assert.equal(mapping(fields,["region","date","region"],"USD"),null);
  assert.equal(mapping(fields,["order_id","date","paid"],"USD"),null);
  assert.equal(mapping([{unit:"CNY"},{}],["revenue","date"],"USD"),null);
  assert.equal(mapping([{},{}],["date",""],"CNY"),null);
});
