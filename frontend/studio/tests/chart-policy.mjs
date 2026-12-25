import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {geometry,recommend} from "../chart-policy.js";
import {chartCount,exportRows,mountVisuals} from "../collections.js";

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
