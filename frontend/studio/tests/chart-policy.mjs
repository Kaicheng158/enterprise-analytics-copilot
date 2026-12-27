import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {geometry,recommend,rankingScope} from "../chart-policy.js";
import {chartCount,exportRows,mountVisuals} from "../collections.js";
import {report} from "../tables.js";
import {briefText} from "../report-reading.js";
import {label} from "../table-labels.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const panel=(rows,opts={})=>({by:"item",metric:"sales",groups:rows.length,value:"10",
  rows:rows.map(([key,x])=>[key,x,1,x,null]),...opts});
const basic=panel([["A","4"],["B","6.000"]]);

function markup(p,q){
  const plot={addEventListener(){}};
  const body={querySelector(){return plot}};
  mountVisuals({querySelector:k=>k===".cvBody"?body:null},{panels:[p]},0,q);
  return body.innerHTML;
}

test("Intent chooses a valid initial type consistently with the displayed control",()=>{
  for(const q of ["看各商品的销售额构成","Share of sales by product","Show a breakdown","环形图"]){
    const chart=recommend(basic,q);
    assert.equal(chart.kind,"share");
    assert.deepEqual(chart.choices,["bars","share"]);
    const html=markup(basic,q);
    assert.match(html,/data-chart-kind="share"/);
    assert.match(html,/value="share" selected/);
    assert.match(html,/class="cvShare"/);
  }
  for(const q of ["Top share","哪个商品占比最高？","Compare the products",""]){
    assert.equal(recommend(basic,q).kind,"bars");
  }
});

test("Do not imply composition for incomplete, ambiguous or derived measures",()=>{
  for(const options of [{groups:4},{metric:"margin_pct"},{metric:"people"},{value:"10.00001"},
    {rate:true},{change:"down"},{value:null},{rows:[["A","6"],["A","4"]]},
    {rows:[["∅","4"],["B","6"]]},{rows:[["A","6"],["B","4",1,"8","2"]]},
    {rows:[["A",null],["B","10"]]},{rows:[["A","-1"],["B","11"]]}]){
    const chart=recommend({...basic,...options},"构成");
    assert.equal(chart.share,false);
    assert.deepEqual(chart.choices,["bars"]);
  }
  for(const n of [6,7]){
    const p=panel(Array.from({length:n},(_,i)=>[String(i),"1"]),{value:String(n)});
    assert.equal(recommend(p,"share").kind,n===6?"share":"bars");
  }
  for(const small of ["0.0099","0"]){
    const p=panel([["A",small],["B",small==="0"?"10":"9.9901"]]);
    assert.deepEqual(recommend(p,"占比").choices,["bars"]);
  }
});

test("Rank exact values stably, retain row identity and leave exports unchanged",()=>{
  const a="9007199254740993.0000000002",b="9007199254740993.0000000001";
  const p=panel([["A",b],["B",a],["C",a+"0"],["D",null],["E","-1"]]);
  const reply={panels:[p]},before=structuredClone(reply);
  const high=recommend(p);
  assert.equal(high.signed,true);
  assert.deepEqual(high.points.map(x=>x.i),[1,2,0,4,3]);
  for(const c of [recommend(p,"","low"),recommend({...p,change:"down"}),recommend({...p,metric:"mae_sales"})]){
    assert.deepEqual(c.points.map(x=>x.i),[4,0,1,2,3]);
  }
  const html=markup(p,"Rank all");
  assert.match(html,/2 tied groups/);
  assert.ok(html.indexOf('data-cv-row="1"')<html.indexOf('data-cv-row="0"'));
  assert.deepEqual(exportRows(reply).slice(1).map(r=>r[8]),[b,a,a+"0","","-1"]);
  assert.deepEqual(reply,before);
});

for(const lang of ["en","zh-CN"]){
  test("A large ranked report carries its actual population and all ties into the UI and exports · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    const rows=Array.from({length:10},(_,i)=>["P"+i,"4.00"]);
    const p=panel(rows,{groups:4000,value:"4100.00",ranking:{total:4000,shown:10,ties:38,order:"high"}});
    const r={topic:"comparison",planning:{provider:"deepseek"},rows:510000,turn:"a",until:100,
      focus:{by:"item",metric:"sales",order:"high"},panels:[p],issues:{},sources:[],links:0,currency:"AUD",
      ranking_limits:[["Rankings cover retained rows only.","仅在保留行内排名。"]],
      insights:[["Rankings cover retained rows only. 38 products tie.","仅在保留行内排名。38 款商品并列。"]]};
    const before=structuredClone(r);
    const expected=zh?/全部 4000 款商品.*展示前 10 款.*38 款并列最高/:/all 4000 products.*Showing top 10.*38 tied for highest/;
    const html=markup(p,"Share of sales");
    assert.match(html,expected);
    assert.match(html,zh?/展示并列的 38 款中的 10 款/:/Showing 10 of 38 tied products/);
    assert.doesNotMatch(html,/cvShare|stroke-dasharray|10 tied groups|10 组并列|NaN|Infinity/);
    assert.equal(recommend(p,"Share").total,410000n);
    assert.match(rankingScope(p,6),zh?/展示前 6 款/:/Showing top 6/);
    const [summary,details]=report(r,true).split('<section id="sourceEvidence" hidden>');
    for(const view of [summary,details,report(r),briefText({reply:r,turns:[["a","Review"]]},"a",0)]){
      assert.match(view,expected);
      assert.doesNotMatch(view,/Top 10 including ties|前十含并列|Full dataset|全部已导入数据/);
    }
    const data=exportRows(r);
    assert.equal(data.length,11);
    for(const row of data.slice(1)){
      assert.match(row[4],expected);
      assert.match(row[4],zh?/仅在保留行内排名/:/retained rows only/);
    }
    assert.deepEqual(r,before);
    assert.doesNotMatch(label("live_groups"),/200/);
    assert.match(label("incomplete_cost"),zh?/销售金额.*成本/:/sales amounts.*costs/);
  });

  test("Bottom ten uses each panel's own direction with no invented high winner · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    const p=panel(Array.from({length:10},(_,i)=>["P"+i,String(i)]),
      {groups:201,value:"2200",ranking:{total:201,shown:10,ties:1,order:"low"}});
    const html=markup(p,"");
    assert.match(html,zh?/展示后 10 款/:/Showing bottom 10/);
    assert.match(html,/<b title="P0">P0<\/b>/);
    assert.doesNotMatch(html,/tied|并列|Highest shown|所示最高值/);
    const detail=report({panels:[p],topic:"item",issues:{},sources:[],currency:"AUD",rows:201});
    assert.match(detail,zh?/展示后 10 款/:/Showing bottom 10/);
    assert.doesNotMatch(detail,/Highest|最高/);
    assert.equal(rankingScope({...p,ranking:{...p.ranking,ties:"<script>"}}),"");
    assert.equal(rankingScope({...p,groups:200}),"");
  });

  test("Unranked values remain missing and a partial business view cannot propose a pilot · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    const rank={total:500,shown:10,ties:0,order:"high"};
    const p=panel(Array.from({length:10},(_,i)=>["P"+i,null]),{groups:500,value:null,ranking:rank});
    assert.match(rankingScope(p),zh?/0 款有数值/:/0 with values/);
    p.rows[0][1]="0";p.ranking.ties=1;
    assert.match(rankingScope(p),zh?/1 款有数值/:/1 with values/);
    assert.doesNotMatch(rankingScope(p),/Showing top|展示前/);
    const other=panel(Array.from({length:10},(_,i)=>["P"+(9-i),"5"]),
      {metric:"units",groups:500,value:"520",ranking:{...rank,ties:15}});
    const html=report({panels:[p,other],topic:"business",issues:{},sources:[],currency:"AUD",rows:500});
    assert.match(html,zh?/15 款并列最高/:/15 tied for highest/);
    assert.doesNotMatch(html,/Check the trade-off|复核取舍|small price test|小范围对照试价|→ P9/);
  });
}

test("Missing values and calendar gaps start new segments at elapsed positions",()=>{
  const p=panel([["2026-06","3"],["2026-02","0"],["2026-01","-1"],
    ["2026-03",null],["2026-04","1"]],{by:"month"});
  const chart=recommend(p,"Share");
  assert.equal(chart.kind,"line");
  assert.equal(chart.gaps,true);
  const {zero,coordinates}=geometry(chart);
  assert.equal(zero,75);
  assert.deepEqual(coordinates.map(c=>[c.point.i,c.move,c.left,c.top]),
    [[2,true,0,100],[1,false,20,75],[4,true,60,50],[0,true,100,0]]);
  assert.match(markup(p,""),/M0 100 L20 75 M60 50 M100 0/);
});

test("Calendar order crosses years, constant series stay level, and long series are complete",()=>{
  for(const [by,start,end] of [["quarter","2025 Q4","2026 Q1"],["year","2025","2026"],["future","2025-12","2026-01"]]){
    const chart=recommend(panel([[end,"0.0"],[start,"0"]],{by}));
    assert.equal(chart.kind,"line");
    assert.equal(chart.gaps,false);
    assert.deepEqual(geometry(chart).coordinates.map(c=>[c.point.name,c.top]),[[start,50],[end,50]]);
  }
  const p=panel(Array.from({length:48},(_,i)=>[String(1970+i),String(i)]),{by:"year"});
  const html=markup(p,"");
  assert.equal(html.match(/class="cvDot"/g).length,48);
  assert.match(html,/2017 · 47/);
  assert.doesNotMatch(html,/NaN|Infinity/);
});

test("Incomplete or invalid times do not become trends, singleton and missing data stay distinct",()=>{
  for(const options of [{groups:3},{rows:[["2025-13","4"],["2025-01","6"]]},
    {rows:[["2025-01","4"],["2025-01","6"]]},{rows:[["2025-01",null],["2025-02","6"]]}]){
    const p=panel([["2025-01","4"],["2025-02","6"]],{by:"month",...options});
    assert.deepEqual(recommend(p,"trend").choices,["bars"]);
  }
  const p=panel([["<img src=1>","0"]]);
  assert.equal(recommend(p).kind,"value");
  assert.doesNotMatch(markup(p,""),/<img/);
  assert.equal(chartCount({panels:[panel([["A",null]])]}),0);
});
