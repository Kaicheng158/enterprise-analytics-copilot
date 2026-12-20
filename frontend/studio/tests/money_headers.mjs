import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {mapping} from "../mapping.js";

const rows=JSON.parse(readFileSync(new URL("../../../tests/money_headers.json", import.meta.url)));
assert.equal(rows.length,80);
const extra=JSON.parse(readFileSync(new URL("../../../tests/money_combinations.json", import.meta.url)));
assert.equal(extra.length,12);
const aliases=JSON.parse(readFileSync(new URL("../../../tests/paragraph_currency.json", import.meta.url)));
assert.equal(aliases.length,8);
rows.push(...extra,...aliases);
for (const [index,[name,role,unit,expected]] of rows.entries()) {
  test("F2 monetary basis "+index,()=>{
    const roles=role==="revenue"?["date",role]:["order_id","date",role];
    const fields=roles.map(r=>({name:r===role?name:r}));
    const mapped=mapping(fields,roles,unit);
    assert.equal(!!mapped,expected);
    if(expected)assert.deepEqual(mapped.at(-1),{name,kind:"money",role,unit,required:true});
  });
}
