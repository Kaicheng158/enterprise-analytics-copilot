import test from "node:test";
import assert from "node:assert/strict";
import {importFailure,label} from "../table-labels.js";

for(const lang of ["en","zh-CN"]){
  test("Excel date detected in a numeric column points to a safe source cell · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const bad={reason:"date_measure",sheet:2,cell:"AA9"};
    const text=importFailure(bad);
    assert.match(text,/2 .*AA9/);
    assert.match(text,lang==="en"?/Excel date or time.*upload/:/Excel 日期或时间.*重新上传/);
    for(const invalid of [{cell:"<b>value</b>"},{sheet:0},{sheet:"2"},{cell:"BM1"},{cell:"G0"}])
      assert.equal(importFailure({...bad,...invalid}),label("date_measure"));
    assert.equal(importFailure({...bad,reason:"number"}),label("number"));
  });
}
