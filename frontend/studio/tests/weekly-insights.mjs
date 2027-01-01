import assert from "node:assert/strict";
import test from "node:test";
import {transactionInsights} from "../weekly-insights.js";
import {rollingReport} from "../weekly-journal.js";
import {resultHTML} from "../enterprise.js";
import {esc} from "../views.js";

const focus={sku:"<SKU>",refunds:[250,0],net:[-250,0],delta:250,present:[true,false],refundRows:[3],rows:[3]};
const driver={sku:"B",refunds:[0,125],net:[1000,1125],delta:125,present:[true,true],rows:[2,4,5]};
const current={rule:"signed-net-review-v1",net:[750,1125],delta:375,growth:"50.00",
  reasons:["coverage","products"],reversals:375,reversalCount:2,focusTies:1,focus,
  adjusted:{net:[1000,1125],delta:125,growth:"12.50",days:[1,1]},drivers:[focus,driver]};
const weeks=[{week:"2026-01-05",through:"2026-01-11",days:1,net:750},
  {week:"2026-01-12",through:"2026-01-18",days:1,net:1125}];
const data={transactions:true,weeks,investigation:current};
const source={sheet:"<sheet>",columns:["StockCode","Quantity"],rows:[
  [2,"B",10],[3,"<SKU>",-2],[4,"B",10],[5,"B",-1],[6,"irrelevant",123456]]};
const table=(_,rows)=>rows.map(row=>esc(row.join("/"))).join(" ");
for(const lang of ["en","zh-CN"]){
  test("Full population vs exclusion, change bars and matched source samples · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const html=transactionInsights(data,source,table,true);
    assert.match(html,/\+50\.00%[\s\S]*\+12\.50%[\s\S]*66\.67%/);
    assert.match(html,/7\.50 → 11\.25/);
    assert.match(html,/10\.00 → 11\.25/);
    assert.match(html,/Missing dates|日期不完整/);
    assert.match(html,/Product coverage changed|两周商品范围不同/);
    assert.match(html,/No records|无记录/);
    assert.match(html,/does not prove zero sales|不代表该周销量为零/);
    assert.match(html,/causation|因果/);
    assert.match(html,/opGoReview/);
    assert.doesNotMatch(html,/<SKU>|<sheet>|irrelevant/);
    const proof=html.split('class="opFollowUp"')[1].split("</details>")[0];
    assert.match(proof,/&lt;sheet&gt;/);
    assert.match(proof,/3\/&lt;SKU&gt;\/-2/);
    assert.doesNotMatch(proof,/B\/10/);
    assert.equal(html.match(/class="opMover"/g).length,2);
  });
  test("Saved investigation has no row controls and does not mix reporting windows · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const base={...data,items:[],findings:[],reasons:["coverage"],currency:"AUD"};
    const html=rollingReport(base);
    assert.match(html,/\+50\.00%/);assert.doesNotMatch(html,/opProof|opGoReview/);
    const review={...base,week:weeks[1],nextStart:weeks[1].week,nextEnd:weeks[1].through};
    assert.doesNotMatch(rollingReport(base,review),/opInsight/);
    assert.equal(transactionInsights({...data,investigation:null}),"");
    assert.equal(transactionInsights({...data,transactions:false}),"");
    assert.equal(transactionInsights({...data,weeks:[weeks[0]]}),"");
  });
  test("Negative bases, empty exclusions, tied and missing rows stay explicit · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const s={...current,net:[-20,5],delta:25,growth:null,drivers:[],adjusted:null,
      focusTies:2,reversals:500,focus:{...focus,net:[-20,5],delta:25,refundRows:[999]}};
    const html=transactionInsights({...data,weeks:weeks.map((w,i)=>({...w,net:s.net[i]})),investigation:s},source,table);
    assert.match(html,/\+0\.25/);
    assert.match(html,/No valid rate|无法计算变化率/);
    assert.match(html,/No records left|没有记录/);
    assert.match(html,/tied|并列/);
    assert.doesNotMatch(html,/Infinity|NaN|opProof|opGoReview/);
    assert.equal(html.match(/%/g).length,1); // share only
    const plain=transactionInsights({...data,investigation:{...current,focus:null,reversals:0,adjusted:null,drivers:[]}});
    assert.doesNotMatch(plain,/opFollowUp|opMover|Excluding|剔除/);
  });
  test("A nonleader exposure cannot be dismissed by an empty bestseller list · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const report={state:"incomplete",missing:["products","stock"],summary:{products:data},findings:[],
      stock:[],products:[],invoices:[],customers:[],total:0};
    const html=resultHTML(report,[],false,{chosen:{products:true,stock:true}});
    assert.match(html,/Inventory|库存/);
    assert.match(html,/Profit cannot be inferred|不能推断成本或利润/);
    assert.doesNotMatch(html,/No flags|无异常|商品贡献额|Product contribution/);
  });
  test("A reversal of direction uses a complete-product exclusion, never a zero imputation · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const item={...focus,refunds:[500,0],net:[-500,0],delta:500};
    const s={...current,reversals:500,focus:item,drivers:[item],
      adjusted:{net:[1250,1125],delta:-125,growth:"-10.00",days:[1,1]}};
    const html=transactionInsights({...data,investigation:s});
    assert.match(html,/\+50\.00%[\s\S]*-10\.00%[\s\S]*100\.00%/);
    assert.match(html,/reverses the direction|变化方向反转/);
    assert.match(html,/Missing dates after exclusion|剔除后有日期缺少记录/);
    assert.doesNotMatch(html,/opProof|opGoReview/);
    const stale={...s,rule:"signed-net-review-v0"};
    assert.equal(transactionInsights({...data,investigation:stale}),"");
  });
}
