import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {chartCount,exportRows,mountCollection,mountVisuals} from "../collections.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const panel={metric:"units",by:"item",groups:2,value:"4.00",
  rows:[["Pack","3.00",3,"3.00",null],["Tote","1.00",1,"1.00",null]]};
const reply=(...panels)=>({currency:"USD",rows:4,panels});
const brief={topic:"brief",sections:[
  {report:null,missing:["scope"]},
  {report:reply(panel),extra:{report:reply({...panel,metric:"sales",series:"item",label:"Pack"})}}
]};

// Keep the DOM adapter local. No global browser state, account or provider is needed.
function host(){
  const nodes=new Map();
  return {
    innerHTML:"",
    querySelector(key){
      if(!nodes.has(key))nodes.set(key,host());
      return nodes.get(key);
    },
    get lastElementChild(){return this.querySelector("last")},
    addEventListener(evt,fn){this[evt]=fn;},
    replaceChildren(){this.innerHTML="";}
  };
}
function visual(p){
  const el=host();
  mountVisuals(el,reply(p));
  return el.querySelector(".cvBody").innerHTML;
}

test("Report index covers objectives and investigations without inventing missing charts",()=>{
  assert.equal(chartCount(brief),2);
  assert.equal(chartCount(null),0);
  assert.equal(chartCount({sections:[{report:null}]}),0);
  assert.deepEqual(exportRows({sections:[{report:null}]}),[]);
  const rows=exportRows(brief);
  assert.equal(rows.length,5);
  assert(rows.every(row=>row.length===rows[0].length&&row.every(v=>typeof v==="string")));
  assert.deepEqual(rows[1],["#2","Units","count","Item","","","","Pack","3.00","3","","3.00",""]);
  assert.deepEqual(rows[3].slice(0,7),["#2 · Follow-up check","Sales","USD","Item","","Item","Pack"]);
  document.documentElement.lang="zh-CN";
  const el=host();
  mountVisuals(el,brief,1);
  assert.match(el.innerHTML,/选择图表/);
  assert.match(el.querySelector(".cvBody").innerHTML,/主动查证 · 商品 · 销售额/);
});

test("Preserve nulls, rate basis, source precision and version context in exports",()=>{
  const r={context:{months:["2026-01","2026-02"]},scope:{op:"exclude",group:"West"},
    ...reply({...panel,metric:"sales",by:"group",rate:true,change:"down",value:null,
      rows:[["North",null,0,null,null],["East","-10.0500",3,"100.00","89.95"]]})};
  const rows=exportRows(r);
  assert.equal(rows[1][8],"");
  assert.equal(rows[1][4],"Excluded West · 2026-01 – 2026-02");
  assert.equal(rows[2][2],"%");
  assert.deepEqual(rows[2].slice(8),["-10.0500","3","Δ","100.00","89.95"]);
  assert.equal(chartCount(r),1);
  assert.equal(chartCount(reply({...panel,rows:[["North",null,0,null,null]]})),0);
});

test("Shares require exact nonnegative partition sums and a complete additive measure",()=>{
  assert.match(visual(panel),/75%<\/b>/);
  for(const patch of [{groups:30},{metric:"score"},{metric:"people"},{metric:"return_pct"},
    {change:"up"},{rate:true},{value:"3.99"},{value:null},{rows:[panel.rows[0],["x",null,0,null,null]]},
    {value:"2.00",rows:[panel.rows[0],["x","-1.00",1,"-1.00",null]]},
    {value:"0",rows:[["a","0"],["b","0"]]}]){
    assert.doesNotMatch(visual({...panel,...patch}),/stroke-dasharray|NaN|Infinity/);
  }
  assert.match(visual({...panel,rows:[["A","4.000"],["B","4.00"]]}),/2 tied groups/);
  assert.match(visual({...panel,rows:[["A","9007199254740992.111"],["B","9007199254740992.112"]]}),/<b title="B">B<\/b>/);
  assert.match(visual({...panel,rows:[["A","2"],["B","-2"]]}),/left:0%;width:50%/);
  assert.match(visual({...panel,by:"month"}),/Last available/);
});

test("Stored questions, source text, series and labels are inert; search keeps the right revision",()=>{
  const attack='<img src=x onerror="bad()">';
  const p={...panel,series:"item",label:attack,rows:[[attack,"3.00"],panel.rows[1]]};
  assert.doesNotMatch(visual(p),/<img/);
  assert.match(visual(p),/&lt;img/);
  const entries=[{q:attack,source:"one",reply:reply(p)},{q:"Second",source:"TWO",reply:null}];
  const el=host();
  el.querySelector(".cvShelf").querySelector("#reportQuery").value="";
  let picked;
  mountCollection(el,"reports",entries,entry=>{picked=entry;});
  const root=el.querySelector(".cvShelf"),list=root.lastElementChild,search=root.querySelector("#reportQuery");
  assert.doesNotMatch(list.innerHTML,/<img/);
  assert.match(list.innerHTML,/&lt;img/);
  search.value="  twO ";
  search.input();
  assert.doesNotMatch(list.innerHTML,/data-cv-entry="0"/);
  assert.match(list.innerHTML,/data-cv-entry="1"/);
  list.click({target:{closest:()=>({dataset:{cvEntry:"1"}})}});
  assert.equal(picked,entries[1]);
});
