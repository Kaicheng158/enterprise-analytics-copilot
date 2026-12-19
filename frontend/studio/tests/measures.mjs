import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {mapping} from "../mapping.js";

const cases=JSON.parse(readFileSync(new URL("../../../tests/measure_cases.json",import.meta.url)));
for(const [name,role,ok] of cases){
  test("V0 amount binding "+name,()=>{
    const fields=[{name:"Date"},{name}], roles=["date",role];
    if(role!=="revenue"){
      fields.unshift({name:"order_id"});
      roles.unshift("order_id");
    }
    assert.equal(Boolean(mapping(fields,roles,"USD")),ok);
  });
}
