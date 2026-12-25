import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {navigation,studioLinks,settingsPage,preferences} from "../shell.js";
import {projectMemory,csvText,historyEntries} from "../workbench.js";
import {chartCount} from "../collections.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const actions=html=>Array.from(html.matchAll(/data-action="([^"]+)"/g),m=>m[1]);
const active=html=>Array.from(html.matchAll(/data-action="([^"]+)"[^>]*aria-current="page"/g),m=>m[1]);

for(const lang of ["en","zh-CN"]){
  test("Three destinations, no empty children, project-local disclosure · "+lang,()=>{
    document.documentElement.lang=lang;
    const user={display_name:"<Name>"};
    for(const page of ["landing","projects","studio"]){
      const view=page==="studio"?"analyze":"";
      const html=navigation(page,user,"peach",{view});
      assert.deepEqual(actions(html),["menu","menu","landing","landing","projects","analysis","settings"]);
      assert.deepEqual(active(html),[view?"analysis":page]);
      assert.doesNotMatch(html,/projectNav|studioViews|<Name>/);
    }
    for(const view of ["reports","charts","analyze"]){
      const html=studioLinks({view,reports:3,charts:7,draft:true,folded:true});
      assert.deepEqual(actions(html),["foldStudio","analyze","reports","charts"]);
      assert.deepEqual(active(html),[view]);
      assert.match(html,/aria-controls="studioViews" aria-expanded="false"/);
      assert.match(html,/id="studioViews"[^>]*hidden/);
      assert.match(html,/class="subcount">3</);
      assert.match(html,/class="subcount">7</);
      assert.doesNotMatch(html,/class="draftDot" hidden/);
      assert.match(html,lang==="en"?/Analyze.*?/s:/提问分析/);
      assert.match(html,lang==="en"?/Charts/:/图表库/);
    }
    const general=settingsPage("general",{...preferences(),start:"home"},true,true,true,true);
    assert.match(general,lang==="en"?/disabled>Analysis studio</:/disabled>分析工作台</);
  });
}

test("Only a nonempty revision-specific draft survives in memory, never crossing project boundaries",()=>{
  const one=projectMemory(),two=projectMemory();
  one.save("a","Question 1","turn-A");one.save("b","Question 2","turn-B");
  assert.equal(one.parent("a"),"turn-A");
  assert.equal(one.parent("b"),"turn-B");
  assert.equal(two.parent("a"),null);
  one.files.set("a","source A");
  assert.equal(one.drafts.get("a"),"Question 1");
  assert.equal(two.drafts.get("a"),undefined);
  one.prune(["b"]);
  assert.deepEqual([...one.drafts],[["b","Question 2"]]);
  assert.equal(one.files.size,0);
  assert.equal(one.parent("a"),null);
  one.save("b","");
  assert.equal(one.drafts.size,0);
});

test("History entries use the authorized version, newest first, without assigning another turn's chart",()=>{
  const until=Date.now()/1000+60;
  const job=[until,"job-A","digest","csv"];
  const reply={turn:"b",until,panels:[{rows:[["x","42"]]}]};
  const history={turns:[["a","first"],["b","second"]],reply};
  const entries=historyEntries(job,history,"Test.csv");
  assert.deepEqual(entries.map(e=>[e.id,e.turn,e.number,e.q,chartCount(e.reply)]),
    [["job-A","b",2,"second",1],["job-A","a",1,"first",0]]);
  assert.equal(history.turns[0][0],"a");
  assert.equal(historyEntries(job,{...history,reply:{...reply,until:0}},"x")[0].reply,null);
  assert.deepEqual(historyEntries([0,"job-A"],history,"x"),[]);
});

test("CSV retains exact decimals, prevents labels becoming formulas and quotes multiline text",()=>{
  assert.equal(csvText([["名称","Δ"],["=1+1","-1.233000"],['a,"b"\nc',"0"]]),
    '\ufeff"名称","Δ"\r\n"\'=1+1","-1.233000"\r\n"a,""b""\nc","0"\r\n');
  for(const cell of ["+a","    @name","-12+13","\tcmd","＝1","＝SUM(1)","\nX"]){
    assert.ok(csvText([[cell]]).startsWith('\ufeff"\''));
  }
});
