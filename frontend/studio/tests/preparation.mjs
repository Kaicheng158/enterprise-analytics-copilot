import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {hintIndex,overlap,picker,qualitySummary,review,scopeWarning} from "../preparation.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const candidate=(kind,fields=[])=>({kind,fields,family:"lines"});
const choices={
  sheets:["Instructions","Orders <script>","Costs & Pricing","Trade", "Totals"],
  suggestions:[candidate("reference"),candidate("recommended",["order"]),candidate("ambiguous",["list"]),
    candidate("ambiguous",["client"]),candidate("reference")]
};
const profile={
  stage:"ready",quality:{
    total:8,duplicates:2,missingRows:3,fields:{client:3},incomplete:1,blanks:1,trimmed:3,
    idGaps:{client:2,order:0},duplicateGaps:{client:1,order:0}
  },
  selected:["Orders <b>"],excluded:["incomplete","duplicates"],rows:5
};

test("only supported candidates are checked and sheet names are text",()=>{
  for(const lang of ["en","zh-CN"]){
    document.documentElement.lang=lang;
    const html=picker(choices);
    assert.doesNotMatch(html,/<script>|id="sheetPicker" open/);
    assert.match(html,/Orders &lt;script&gt;/);
    assert.match(html,/value="1" checked/);
    assert.equal(html.match(/ checked/g).length,1);
    const manual=picker({sheets:["A","B"]});
    assert.match(manual,/id="sheetPicker" open/);
    assert.doesNotMatch(manual,/ checked/);
  }
});
test("overlapping measures require a single selection",()=>{
  const s={suggestions:["amount","list","lines","audience","storage","storage"].map(family=>({family}))};
  assert(overlap(s,[0,1]));
  assert(overlap(s,[1,2]));
  assert(overlap(s,[4,5]));
  assert(!overlap(s,[1,3]));
  assert(!overlap({sheets:["Legacy"]},[0]));
});
test("ambiguous sheets receive a hint only when a name or unique field matches",()=>{
  assert.equal(hintIndex(choices,"Compare profit"),2);
  assert.equal(hintIndex(choices,"客户分布"),3);
  assert.equal(hintIndex(choices,"Show Trade"),3);
  assert.equal(hintIndex(choices,"total"),-1);
  assert.equal(hintIndex(choices,"Costs & Pricing vs Trade"),-1);
  assert.equal(hintIndex(choices,"Instructions"),-1);
});
test("exclusions start unchecked and check details never contain raw markup",()=>{
  const html=review(profile);
  assert.match(html,/id="excludeIncomplete"/);
  assert.match(html,/id="removeCopies"/);
  assert.doesNotMatch(html,/\schecked[ >]/);
  const summary=qualitySummary(profile,k=>k,true);
  assert.match(summary,/Rows excluded by choice<\/dt><dd>3/);
  assert.match(summary,/Orders &lt;b&gt;/);
  assert.doesNotMatch(summary,/<b>/);
  assert.equal(qualitySummary({},k=>k),"");
});
test("missing identifiers matter to customer and basket counts, not sales totals",()=>{
  assert.equal(scopeWarning(profile,"Gross sales trend"),"");
  assert.match(scopeWarning(profile,"Average order value"),/1 of 5 rows/);
  assert.match(scopeWarning({...profile,rows:7,excluded:["incomplete"]},"customers"),/2 of 7 rows/);
  document.documentElement.lang="zh-CN";
  assert.match(scopeWarning(profile,"分析复购率"),/5 行中有 1 行缺少客户编号/);
  assert.equal(scopeWarning(profile,"按月统计销售额"),"");
  assert.equal(scopeWarning({},"AOV"),"");
});

test("Only finished imports have a cleaned-row summary for the preview action",()=>{
  for(const lang of ["en","zh-CN"]){
    document.documentElement.lang=lang;
    const html=qualitySummary(profile,k=>k);
    assert.match(html,/<dt class="usedRows">[^<]+<\/dt><dd>5<\/dd>/);
    assert.doesNotMatch(qualitySummary({...profile,stage:"review"},k=>k),/usedRows/);
  }
});
