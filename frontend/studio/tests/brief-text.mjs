import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {briefText,hasBrief,reportMenu} from "../report-reading.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});

function history(){
  const exact="12045.987654321";
  return {turns:[["other","Not the requested question"],["key-7","Which product?"]],
    reply:{topic:"comparison",turn:"key-7",until:1000,rows:42,currency:"USD",revision:"internal-revision",
      planning:{provider:"deepseek",session:"sensitive-data"},issues:{cached:4,volume_gap:0},
      focus:{by:"item",metric:"sales",order:"high",scope:["2026 only","仅限 2026 年"]},
      sources:[{name:"private.xlsx",fields:{list:0}}],
      panels:[{metric:"sales",by:"item",rows:[["A",exact,42,exact,null]]}],
      insights:[
        ["Highest sales for A at "+exact+".","A 的销售额最高，为 "+exact+"。"],
        ["Comparing profit, B leads.","对比利润，B 领先。"],
        ["These are associations. Verify the periods.","差异只说明关联，请核对时期。"],
        ["For sales, test A first.","以销售额为目标，先试 A。"],
        ["Check coverage.","请核对覆盖范围。"]
      ]}};
}

for(const lang of ["en","zh-CN"]){
  test("Summary matches one turn with its scope, decision, proof and caveats in "+lang,()=>{
    document.documentElement.lang=lang;
    const data=history(),saved=structuredClone(data);
    const s=briefText(data,"key-7",999999);
    const sections=lang==="en"?
      ["Analysis summary","Which product?","Item · Sales · Highest · 2026 only","42 rows · USD",
        "Key finding","12045.987654321","Next step","test A first","Key comparisons","B leads.",
        "Checks and limitations","associations","Check coverage","formulas never executed","(4)","per unit","Calculated locally"]:
      ["分析摘要","Which product?","商品 · 销售额 · 最高 · 仅限 2026 年","42 行 · USD",
        "核心结论","12045.987654321","行动建议","先试 A","关键对比","B 领先",
        "检查与限制","只说明关联","覆盖范围","未运行公式","(4)","按件计算","本机计算"];
    let i=-1;
    for(const term of sections){
      const next=s.indexOf(term,i+1);
      assert.ok(next>i,term);
      i=next;
    }
    assert.doesNotMatch(s,/Not the requested|other|key-7|internal-revision|sensitive-data|private\.xlsx|\(0\)/);
    assert.deepEqual(data,saved);
  });
}

test("Only uniquely matched unexpired DeepSeek comparisons can produce a summary",()=>{
  const {turns,reply}=history();
  for(const fields of [{until:1},{turn:"other"},{topic:"brief"},{planning:{provider:"offline"}},
    {panels:[]},{insights:[]},{until:null},{until:undefined}]){
    assert.throws(()=>briefText({turns,reply:{...reply,...fields}},"key-7",1000),/Unavailable/);
  }
  for(const candidates of [null,[],[turns[0]],[...turns,turns[1]]]){
    assert.throws(()=>briefText({turns:candidates,reply},"key-7",1000),/Unavailable/);
  }
  assert.throws(()=>briefText({turns,reply},"",1000),/Unavailable/);
});

test("No placeholder advice or missing checks, existing result formats remain available",()=>{
  const snapshot=history();
  const r=snapshot.reply;
  r.insights=r.insights.slice(0,1);
  r.sources=[];r.issues={};r.currency="¤";
  const txt=briefText(snapshot,"key-7",3000);
  assert.match(txt,/Currency unspecified/);
  assert.doesNotMatch(txt,/Next step|Key comparisons|Checks and limitations/);
  for(const id of ["saveBrief","saveCSV","saveTSV","saveJSON","data-slides"]){
    assert.ok(reportMenu(true,hasBrief(r)).includes(id));
  }
  assert.doesNotMatch(reportMenu(true,false),/saveBrief/);
  assert.doesNotMatch(reportMenu(false,true),/saveBrief|saveCSV/);
});

for(const lang of ["en","zh-CN"]){
  test("Transaction, decision and risk checks appear once in the findings before caveats · "+lang,()=>{
    document.documentElement.lang=lang;
    const data=history();
    data.reply.insights.push(["Transaction check · Test 1","交易核对 · 样例一"],
      ["Decision check · Test 2","决策对照 · 样例二"],["Risk check · Test 3","风险核对 · 样例三"]);
    const txt=briefText(data,"key-7",999999);
    const before=txt.indexOf(lang==="en"?"Additional findings":"补充调查");
    const after=txt.indexOf(lang==="en"?"Checks and limitations":"检查与限制");
    assert.ok(before>=0&&after>before);
    for(const label of lang==="en"?["Transaction check","Decision check","Risk check"]:["交易核对","决策对照","风险核对"]){
      assert.equal(txt.split(label).length,2);
      assert.ok(txt.indexOf(label)>before&&txt.indexOf(label)<after);
    }
  });
}
