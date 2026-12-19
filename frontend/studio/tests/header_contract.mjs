import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {mapping} from "../mapping.js";

const cases=JSON.parse(readFileSync(new URL("../../../tests/header_contract.json", import.meta.url)));
for(const [i,[name,role,unit,allowed]] of cases.entries()){
  test("F2 mapping "+(i+1),()=>{
    const sales=role==="revenue";
    const fields=sales?[{name:"date"},{name}]:[{name:"order_id"},{name:"date"},{name}];
    const roles=sales?["date",role]:["order_id","date",role];
    assert.equal(Boolean(mapping(fields,roles,unit)),allowed);
  });
}
test("F2 unsupported code positions and compound due label",()=>{
  const due=(name,unit)=>mapping([{name:"order_id"},{name:"date"},{name}],["order_id","date","due"],unit);
  for(const name of ["PLN Amount Due","Due USD/PLN","Invoice_CZK"])assert.equal(due(name,"USD"),null);
  assert.ok(due("应结算金额（人民币）","CNY"));
});
