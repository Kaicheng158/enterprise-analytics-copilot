import assert from "node:assert/strict";
import test from "node:test";
import {briefText,focusDescription,followupIdeas,reading} from "../report-reading.js";
import {exportRows} from "../collections.js";
import {recommend} from "../chart-policy.js";
import {report as renderReport} from "../tables.js";

for(const lang of ["en","zh-CN"]){
  test("Reconciled changes retain signed inputs, basis and safe next questions · "+lang,()=>{
    globalThis.document={documentElement:{lang}};
    const zh=lang==="zh-CN";
    const scope="2026-01-05 – 2026-01-11 → 2026-01-12 – 2026-01-18";
    const report={topic:"comparison",rows:28,turn:"a",until:100,issues:{},currency:"AUD",
      focus:{local:true,by:"item",metric:"sales",order:"low",pulse:"fortnight",scope:[scope,scope],can_exclude:true},
      panels:[{by:"item",change:"down",metric:"sales",groups:2,value:"-595.00",
        rows:[["<A>","-875.00",14,"1400.00","525.00"],["B","280.00",14,"1400.00","1680.00"]]}],
      insights:[["Sales fell. <A> (-875.00).","销售额下降，<A>（-875.00）。"],
        ["Next check · Verify stock.","先核实缺货。"],["Sales bridge · <A>","量价拆解 · <A>"]]};
    assert.ok(focusDescription(report).includes(scope));
    const html=reading(report).summary;
    assert.ok(html.includes(zh?"行动建议":"Next step"));
    assert.ok(html.includes(zh?"量价拆解":"Sales bridge"));
    assert.ok(html.includes("&lt;A&gt;")&&!html.includes("<A>"));
    const brief=briefText({reply:report,turns:[["a","Review"]]},"a",0);
    assert.ok(brief.includes(scope)&&brief.includes(zh?"先核实缺货":"Verify stock"));
    const rows=exportRows(report);
    assert.ok(rows[1].includes(scope));
    assert.deepEqual(rows[1].slice(-3),["Δ","1400.00","525.00"]);
    assert.equal(recommend(report.panels[0]).kind,"bars");
    assert.ok(followupIdeas(report).includes(zh?"排除它":"Exclude it"));
    const remote={...report,focus:{...report.focus,local:false},sources:[],links:0,
      planning:{provider:"deepseek",specialist:false}};
    const [front]=renderReport(remote,true).split('<section id="sourceEvidence" hidden>');
    assert.match(front,zh?/DeepSeek 规划 · 本机计算/:/Planned by DeepSeek · Calculated locally/);
    assert.ok(front.includes(scope)&&front.indexOf("DeepSeek")<front.indexOf("reportReading"));
    assert.doesNotMatch(front,/No model call|未调用模型/);
    report.focus.can_exclude=false;
    assert.ok(!followupIdeas(report).includes(zh?"排除它":"Exclude it"));
    report.focus.pulse="gap";
    assert.deepEqual(followupIdeas(report),[]);
  });
}
