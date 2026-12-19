import test from "node:test";
import assert from "node:assert/strict";
import {uploadFailure} from "../upload-failure.js";

for(const [lang,choose,expected] of [
  ["en",en=>en,["Upload failed","validation","storage check","unknown","limit","quota"]],
  ["zh",(_,zh)=>zh,["上传未完成","校验","入库","未确认","限制","配额"]]
]){
  test("Bounded upload recovery messages "+lang,()=>{
    [{status:422},{code:"product_validation_unavailable"},
      {code:"product_persistence_parse_unavailable"},{status:503},{status:413},{status:429}]
      .forEach((error,i)=>{
        const message=uploadFailure({message:"private",...error},true,choose);
        assert.ok(message.includes(expected[i]));
        assert.ok(!message.includes("private"));
      });
  });
}
