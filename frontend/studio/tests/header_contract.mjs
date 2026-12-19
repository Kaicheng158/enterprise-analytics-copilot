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
