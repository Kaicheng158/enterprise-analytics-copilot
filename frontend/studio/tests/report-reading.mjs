import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {briefText,followupIdeas,hasBrief,readable,reading,reportMenu,review} from "../report-reading.js";
import {report} from "../tables.js";
import {exportRows} from "../collections.js";
import {resultsFile} from "../workbench.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const raw="9007199254740993.987650001";
const sample=()=>({
  topic:"comparison",planning:{provider:"deepseek"},currency:"USD",rows:4,links:2,
  revision:"rev-one",issues:{cached:3,volume_gap:1,price_gap:0},
  sources:[{index:1,start:4,end:8,rows:4,encoding:"xlsx",fields:{list:1,item:0}}],
  panels:[{metric:"units",by:"item",groups:2,value:null,
    rows:[["Coat",raw,3,raw,null],["Cap","5.0",1,"5.0",null]]}],
  insights:[
    ["Highest units · Coat ("+raw+").","按销量衡量，Coat 最高，为 "+raw+"。"],
    ["Units measure observed demand. Check buyer counts.","销量不能代表购买人数。"],
    ["Comparing sales, Coat leads Cap.","对比销售额，Coat 领先 Cap。"],
    ["These are associations. Check periods.","差异只说明关联。"],
    ["For units, test Coat first. For profit, check Cap.","优先销量看 Coat，优先利润看 Cap。"]
  ]
});
const ordered=(text,...terms)=>{
  let previous=-1;
  for(const term of terms){
    const i=text.indexOf(term,previous+1);
    assert.ok(i>previous,"Missing or out of order "+term);
    previous=i;
  }
};

for(const lang of ["en","zh-CN"])test("Long investigations keep risks up front and all arithmetic one click away · "+lang,()=>{
  document.documentElement.lang=lang;
  const zh=lang==="zh-CN";
  const r=sample();
  r.turn="q1";r.until=2000;
  r.focus={by:"item",metric:"net",order:"high",followup:true,can_pair:true};
  r.insights=[
    ["Highest net · Birch","净额最高 · Birch"],
    ["Previous ranking by units.","上轮按销量。"],
    ["Transaction check · <A> 120 − 40 = 80","交易核对 · <A> 120 − 40 = 80"],
    ["Decision check · B at 90.00","决策对照 · B 90.00"],
    ["Risk check · <C> represents 92.78%","风险核对 · <C> 占 92.78%"],
    ["Trade-off · D sold 4.00 more units","目标冲突 · D 多售 4.00"],
    ["Risk check · Unverified costs","风险核对 · 成本待核"],
    ["Next check · Verify invoices.","先核对原单。"]
  ];
  const before=structuredClone(r);
  const {summary}=reading(r);
  const [lead,extra]=summary.split('<details class="reportArithmetic">');
  assert.ok(extra);
  assert.match(lead,zh?/上轮按销量/:/Previous ranking/);
  assert.ok(lead.includes("92.78%")&&lead.includes("4.00")&&lead.includes(zh?"成本待核":"Unverified costs"));
  assert.doesNotMatch(lead,/120 − 40|90\.00|<C>/);
  ordered(extra,"<summary>",zh?"查看计算过程":"View calculations","2","&lt;A&gt; 120 − 40 = 80","90.00","</details>");
  assert.equal(summary.split("92.78%").length,2);
  assert.equal(summary.split(zh?">风险核对<":">Risk check<").length,2);
  assert.ok(followupIdeas(r).includes(zh?"只看上轮前两名，改按销量比较":"Compare the previous top two by units"));
  assert.deepEqual(r,before);
  const text=briefText({reply:r,turns:[["q1","Question"]]},"q1",0);
  for(const row of r.insights)assert.ok(text.includes(row[+zh]));
  r.focus.can_undo=true;
  const ideas=followupIdeas(r);
  assert.ok(ideas.includes(zh?"撤销上次排除":"Undo the last exclusion"));
  assert.doesNotMatch(ideas.join(" "),/Birch|<A>|<C>/);
});

test("Presentation rounds after exact integer comparison and preserves tiny nonzero values",()=>{
  assert.equal(readable(raw),"≈9,007,199,254,740,993.99");
  assert.equal(readable("999.999999"),"≈1,000");
  assert.equal(readable("0.00001"),"0.00001");
  assert.equal(readable("-0.0000001"),"-0.0000001");
  assert.equal(readable("1234567.87654321987"),"≈1,234,567.88");
  assert.equal(readable("-0.0000654321"),"≈-0.000065");
  assert.equal(readable("11000.25000"),"11,000.25");
  assert.equal(readable("0012312345"),"0012312345");
  assert.equal(readable(null),"—");
});

for(const lang of ["en","zh-CN"]){
  const zh=lang==="zh-CN";
  test("Independent checks stay visible before the chart and in the brief · "+lang,()=>{
    document.documentElement.lang=lang;
    const r=sample();
    delete r.planning;
    r.turn="q1";r.until=2000;
    r.focus={local:true,metric:"units",by:"item",order:"high",followup:false};
    const checks=[
      ["No positive unit totals to check.","没有正销量商品可供筛查。"],
      ["Price · Check <Item>.","价格关系 · 请检查 <商品>。"],
      ["Seasonality · Verify dates.","季节性 · 请核对日期。"]
    ];
    r.insights.splice(1,0,...checks);
    const [front]=report(r,true).split('<section id="sourceEvidence" hidden>');
    ordered(front,zh?"行动建议":"Next step",r.insights.at(-1)[+zh],"reportFindings",
      zh?"亏损筛查":"Loss check",checks[0][+zh],zh?"价格关系":"Price",zh?"&lt;商品&gt;":"&lt;Item&gt;",
      zh?"季节性":"Seasonality",zh?"请核对日期。":"Verify dates.","workbenchHighlights");
    assert.doesNotMatch(front,/<Item>|<商品>|reportGap/);
    const text=briefText({reply:r,turns:[["q1","Question"]]},"q1",0);
    ordered(text,zh?"补充调查":"Additional findings",...checks.map(pair=>pair[+zh]),zh?"关键对比":"Key comparisons");
  });
  test("Local insights retain evidence, decision, scope and source in both views and the text export · "+lang,()=>{
    document.documentElement.lang=lang;
    const r=sample();
    delete r.planning;
    r.turn="q1";r.until=2000;
    r.focus={local:true,metric:"units",by:"item",order:"high",followup:true,scope:["Only <West>","仅限 <西区>"]};
    const local=zh?"本机分析":"Local analysis";
    const [front,details]=report(r,true).split('<section id="sourceEvidence" hidden>');
    ordered(front,local,zh?"追问结果":"Follow-up",zh?"&lt;西区&gt;":"&lt;West&gt;",
      zh?"核心结论":"Key finding",zh?"行动建议":"Next step",r.insights[4][+zh],"workbenchHighlights");
    ordered(details,r.insights[2][+zh],r.insights[3][+zh],raw);
    assert.ok(hasBrief(r));
    const text=briefText({reply:r,turns:[["q1","Question"]]},"q1",0);
    assert.ok(text.includes(local));
    for(const pair of r.insights)assert.ok(text.includes(pair[+zh]));
    assert.ok(report(r).includes(local));
    assert.doesNotMatch(front+details+report(r),/DeepSeek|<West>|<西区>/);
    assert.doesNotMatch(text,/DeepSeek/);
    assert.equal(hasBrief({...r,focus:{...r.focus,local:false}}),false);
    assert.throws(()=>briefText({reply:r,turns:[["q1","Question"]]},"q1",2000000));
  });
  test("Results precede the chart, details preserve exact values and assumptions · "+lang,()=>{
    document.documentElement.lang=lang;
    const r=sample(),copy=structuredClone(r);
    const html=report(r,true),marker='<section id="sourceEvidence" hidden>';
    const [front,evidence]=html.split(marker);
    assert.ok(evidence);
    ordered(front,zh?"核心结论":"Key finding","Coat",'title="'+raw+'"',"≈9,007,199,254,740,993.99",
      zh?"行动建议":"Next step",r.insights[4][+zh],'id="workbenchHighlights"');
    assert.doesNotMatch(front,/rawProvider|rawInsights|<table|rev-one/);
    assert.doesNotMatch(front,zh?/Key finding|Next step|关键对比/:/核心结论|行动建议|Key comparisons/);
    ordered(evidence,"DeepSeek","rev-one",zh?"关键对比":"Key comparisons",r.insights[2][+zh],
      r.insights[1][+zh],r.insights[3][+zh],zh?"检查与假设":"Checks and assumptions",
      zh?"使用推算利润前请确认":"Validate before relying on profit",
      '<details class="reportSources">',"list [2]",'<details class="reportMeasures">',">"+raw+"<");
    assert.equal(html.split(r.insights[4][+zh]).length,2);
    assert.match(review(r),zh?/公式缓存值 × 3.*数量差异 × 1.*成本和折扣/:/Saved formula results × 3.*Quantity discrepancies × 1.*cost and discount/);
    assert.doesNotMatch(review(r),/金额差异|Price discrepancies/);
    assert.equal(review({sources:[],issues:{cached:0}}),"");
    assert.deepEqual(r,copy);
    const legacy=report(r);
    assert.ok(legacy.includes(r.insights[2][+zh])&&legacy.includes(raw));
    assert.doesNotMatch(legacy,/sourceEvidence|workbenchHighlights/);
  });

  test("Ties and insufficient evidence keep their qualifications in the first view · "+lang,()=>{
    document.documentElement.lang=lang;
    const r=sample();
    const tie=["Highest units · A, B (5 each, tied).","A、B 并列第一，各 5。"];
    const warning=["No verified contrasting measure explains the gap.","现有可比指标无法解释差距。"];
    for(const advice of [
      ["There is no unique leader. Use a second criterion.","出现并列，请另选标准。"],
      ["This ranking alone is insufficient for an investment decision.","单项排名不足以支持投入决策。"],
      ["No positive profit was verified. Defer expansion.","尚未核实利润为正，建议暂缓扩张。"],
      ["Shortlist A on units alone. Verify profit.","若只看销量可选 A，需先核实利润。"]
    ]){
      const {summary,detail}=reading({...r,insights:[tie,warning,advice]});
      assert.ok(summary.includes(tie[+zh])&&summary.includes(advice[+zh]));
      assert.ok(summary.includes(warning[+zh])&&!detail.includes(warning[+zh]));
      assert.match(summary,/reportDecision/);
    }
    const uncertain=reading({...r,insights:[tie,warning]});
    assert.ok(uncertain.summary.includes(warning[+zh]));
    assert.doesNotMatch(uncertain.summary,/reportDecision/);
    assert.deepEqual(reading({...r,planning:{provider:"local"}}),{summary:"",detail:""});
  });

  test("Unfinished steps keep clarification controls outside folded figures and evidence · "+lang,()=>{
    document.documentElement.lang=lang;
    const completed=sample();
    const brief={topic:"brief",rows:4,source_rows:9,revision:"rev-b",sections:[
      {text:"Inspect margins",missing:[],report:completed},
      {text:"Scope <img>",missing:["scope"],ask:{slot:"region",choices:["A&B","<script>"]}},
      {text:"Verify",missing:["dependency"]}
    ]};
    const html=report(brief,true);
    ordered(html,'class="reportSteps"',zh?"2 项有证据缺口":"2 with evidence gaps",
      'data-objective="1"','<details class="stepData">',raw,"</details>",
      'data-objective="2"',"Scope &lt;img&gt;",'data-gap="scope"','data-resolve="2"',
      "A&amp;B","&lt;script&gt;",'data-gap="dependency"','id="workbenchHighlights"',
      'id="sourceEvidence" hidden',"list [2]");
    assert.doesNotMatch(html,/<script>|<img>/);
    assert.doesNotMatch(review(brief),/ × /);
    assert.equal(exportRows(brief)[1][0],"#1");
    const onlyGaps={...brief,sections:brief.sections.slice(1)};
    assert.deepEqual(exportRows(onlyGaps),[]);
    assert.match(report(onlyGaps,true),/data-resolve="1"/);
  });

  test("Export menu distinguishes this result from the saved slide deck · "+lang,()=>{
    document.documentElement.lang=lang;
    ordered(reportMenu(true),zh?"导出报告":"Export report",zh?"当前报告":"This report",
      'data-format="csv"','data-format="tsv"','data-format="json"',
      zh?"当前文件的全部已保存报告":"All saved reports for this file","data-slides");
    assert.doesNotMatch(reportMenu(false),/data-format=/);
    assert.match(reportMenu(false),/data-slides/);
  });
}

test("Conditional scopes, source fields and untrusted labels are escaped across both views",()=>{
  const r=sample();
  r.scope={op:"exclude",group:"<West>",rows:2,orders:2};
  r.revision="<bad>";
  r.panels[0].rows[0][0]="<img src=x>";
  r.sources[0].fields["<i>"]=2;
  r.insights=[["Highest <img src=x>",""],["Comparing <svg>",""],["For <script>",""],["Unknown <b>",""]];
  const html=report(r,true);
  assert.doesNotMatch(html,/<(?:img|script|svg|bad|i>|West|b>)/);
  ordered(html,"&lt;img src=x&gt;","&lt;script&gt;","Unknown &lt;b&gt;",
    "Excluded · &lt;West&gt; · 2 rows · 2 orders","workbenchHighlights","sourceEvidence",
    "&lt;bad&gt;","&lt;svg&gt;","&lt;i&gt; [3]");
  r.scope.op="only";
  assert.match(report(r,true),/Included only · &lt;West&gt;/);
  r.insights=[["Highest units · Item-12345678",""]];
  r.panels[0].rows[0]=["Item-12345678","12345678",3,"12345678",null];
  assert.match(reading(r).summary,/Item-12345678/);
});

test("Report CSV and TSV protect labels, while JSON keeps exact decimals, bases and condition changes",async()=>{
  const r=sample();
  r.scope={op:"exclude",group:"West",rows:2};
  r.context={base:["2024-01"],target:["2025-01"]};
  r.panels=[{...r.panels[0],rate:true,change:true,rows:[
    ["=1+2",raw,1,"0.10000001","9007199254740995"],["Note","-1.50",1,"12","10.5"]]}];
  const rows=exportRows(r);
  assert.deepEqual(rows[1].slice(7),["=1+2",raw,"1","Δ","0.10000001","9007199254740995"]);
  assert.equal(rows[1][4],"Excluded West · 2024-01 → 2025-01");
  for(const fmt of ["csv","tsv"]){
    const out=resultsFile(rows,fmt);
    assert.equal(out.type,fmt==="csv"?"text/csv;charset=utf-8":"text/tab-separated-values;charset=utf-8");
    const sep=fmt==="csv"?",":"\t";
    const text=await out.text();
    assert.ok(text.includes('"\'=1+2"'+sep+'"'+raw+'"'));
    assert.ok(text.includes('"Note"'+sep+'"-1.50"'));
  }
  const json=resultsFile(rows,"json");
  assert.equal(json.type,"application/json");
  assert.deepEqual(JSON.parse(await json.text()),{headers:rows[0],rows:rows.slice(1)});
  assert.throws(()=>resultsFile(rows,"html"),/Unsupported format/);
});

for(const lang of ["en","zh-CN"]){
  test("A scoped follow-up describes the active measure in the report and exported data · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    const r={...sample(),focus:{by:"item",metric:"units",order:"low",followup:true,scope:["<West>","<西部>"]}};
    const html=report(r,true);
    const scope=zh?"&lt;西部&gt;":"&lt;West&gt;";
    assert.ok(html.includes(scope));
    assert.doesNotMatch(html,/Full dataset|全部已导入数据|<West>|<西部>/);
    ordered(html,zh?"追问结果":"Follow-up",zh?"最低":"Lowest",scope,zh?"核心结论":"Key finding",scope);
    for(const row of exportRows(r).slice(1))assert.equal(row[4],r.focus.scope[+zh]);
  });
}

for(const lang of ["en","zh-CN"]){
  test("A why follow-up highlights one comparison and its limit, retaining the full evidence · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    const r={...sample(),focus:{by:"item",metric:"units",order:"high",followup:true,scope:null}};
    assert.doesNotMatch(reading(r).summary,/reportContrast/);
    r.insights=r.insights.slice(0,-1);
    const {summary,detail}=reading(r);
    ordered(summary,zh?"核心结论":"Key finding",zh?"关键差异":"Observed difference",
      r.insights[2][+zh],zh?"不能确定原因":"cannot establish a cause");
    assert.ok(detail.includes(r.insights[2][+zh])&&detail.includes(r.insights[3][+zh]));
    r.focus.followup=false;
    assert.doesNotMatch(reading(r).summary,/reportContrast/);
  });
}

for(const lang of ["en","zh-CN"])test("A changed ranking and its risk stay visible with an actionable cost check · "+lang,()=>{
  globalThis.document={documentElement:{lang}};
  const r=sample(),zh=lang==="zh-CN";
  r.focus={metric:"net",by:"item",order:"high",followup:true};
  r.panels[0].metric="net";
  r.insights=[
    ["Highest net amount · <A>","净额最高 · <A>"],
    ["Previous ranking by units, now by net amount.","上轮按销量，本轮按净额。"],
    ["Transaction check · <A> 120 − 40 = 80","交易核对 · <A> 120 − 40 = 80"],
    ["Risk check · <risk>","风险核对 · <风险>"],
    ["Check costs and reversals for <A> before expanding.","请先核对 <A> 的成本和冲销记录。"]
  ];
  const {summary}=reading(r);
  ordered(summary,zh?"行动建议":"Next step",zh?"成本和冲销":"Check costs and reversals",
    zh?"排名变化":"Ranking change",zh?"上轮按销量":"Previous ranking by units",
    zh?"交易核对":"Transaction check","120 − 40 = 80",zh?"风险核对":"Risk check");
  assert.doesNotMatch(summary,/<A>|<risk>|<风险>/);
});

test("Forecast advice retains scope and limitations in text and row exports",()=>{
  const r={...sample(),topic:"forecast",turn:"signed",guidance:"forecast-method-v1",context:{metric:"gross"},
    guide_scope:["Only West","仅限西部"],insights:[["No two-year winner.","未验证两年期表现。"]],panels:[],until:150};
  delete r.planning;
  const snapshot={reply:r,turns:[["signed","Best method?"],["another","private question"]]};
  assert.ok(hasBrief(r));
  assert.match(briefText(snapshot,r.turn,100),/Only West.*No two-year winner.*No model call/s);
  assert.doesNotMatch(briefText(snapshot,r.turn,100),/private question/);
  assert.throws(()=>briefText(snapshot,r.turn,151000));
  assert.doesNotMatch(reportMenu(false,true,r),/saveCSV/);
  assert.match(reportMenu(false,true,r),/saveBrief/);
  r.panels=[{by:"method",metric:"mae_gross",groups:4,
    rows:["last","week","mean7","weekday8"].map(k=>[k,"10.00",84])}];
  assert.ok(exportRows(r).slice(1).every(row=>row[4]==="Only West"));
});
