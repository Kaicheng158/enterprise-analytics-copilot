import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {accountMenu,applyPreferences,landing,names,navigation,preferences,profile,projectList,
  quality,reports,settingsPage} from "../shell.js";
import {lab,monthly,previewTable} from "../panels.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const user={display_name:"<Alex>",account:"<account>@example.invalid"};
const tasks=["landing","projects","home","checks","analysis","reports","history"];
const buttons=html=>html.match(/<button\b[^>]*>/g)||[];
const action=tag=>tag.match(/data-action="([^"]+)"/)?.[1];
const controls=(html,key)=>buttons(html).filter(tag=>action(tag)===key);
const ids=(html,key)=>controls(html,key).map(tag=>tag.match(/data-i="([^"]*)"/)?.[1]);
const disabled=tag=>/\sdisabled\b/.test(tag);

test("task navigation keeps the account separate and maps analysis views to one destination",()=>{
  for(const page of [...tasks,"studio","goal","lab"]){
    const nav=navigation(page,user);
    const groups=[...nav.matchAll(/<div class="navGroup" role="group" aria-labelledby="(\w+)">([\s\S]*?)<\/div>/g)];
    assert.deepEqual(groups.map(([,id])=>id),["workspaceNav","projectNav"]);
    assert.deepEqual(groups.map(([,id,html])=>{
      assert.ok(html.includes(`<small id="${id}">`));
      return buttons(html).map(action);
    }),[tasks.slice(0,2),tasks.slice(2)]);
    assert.deepEqual(buttons(nav).filter(b=>b.includes('aria-current="page"')).map(action),
      [tasks.includes(page)?page:"analysis"]);
    assert.equal(controls(nav,"settings").length,1);
    assert.match(nav,/class="accountSlot">\s*<button[^>]*data-action="settings"[^>]*aria-haspopup="dialog"/);
    assert.doesNotMatch(nav,/data-action="(?:project|resume|create|prefs)"|<Alex>/);
    assert.match(nav,/&lt;Alex&gt;/);
  }
});

test("the two scopes, destination names and start preference match in both languages",()=>{
  for(const [lang,groups,labels] of [
    ["en",["Workspace","Current project"],["Home","All projects","Data files","Data checks","Analysis studio","Reports","Analysis history"]],
    ["zh-CN",["工作区","当前项目"],["首页","全部项目","数据文件","数据检查","分析工作台","分析报告","分析记录"]]
  ]){
    document.documentElement.lang=lang;
    const nav=navigation("home",user);
    assert.deepEqual([...nav.matchAll(/<small id="\w+Nav">([^<]+)<\/small>/g)].map(m=>m[1]),groups);
    assert.deepEqual([...nav.matchAll(/<span>([^<]+)<\/span><\/button>/g)].map(m=>m[1]),labels);
    const settings=settingsPage("general",{...preferences(),start:"home"},false,true);
    assert.match(settings,new RegExp('data-i="start:home"[^>]*disabled>'+labels[2]+'</button>'));
    assert.ok(projectList({projects:[],pid:""}).includes(`<h1>${labels[1]}</h1>`));
    assert.ok(monthly({page:"home",revisions:[]},false).includes(`<h1>${labels[2]}</h1>`));
    assert.ok(reports({history:[]}).includes(`<h1>${labels[5]}</h1>`));
  }
});

test("an empty home offers creation and a returning user sees their selected project first",()=>{
  const empty=landing({projects:[],pid:""},user);
  assert.deepEqual(buttons(empty).map(action),["create"]);
  const projects=Array.from({length:6},(_,i)=>({project_id:String(i),name:"<project"+i+">",used_bytes:0}));
  const state={projects,pid:"1"};
  const home=landing(state,user);
  assert.equal(ids(home,"project")[0],state.pid);
  assert.match(home,/<option value="1" selected>/);
  assert.match(home,/&lt;project1&gt;/);
  assert.doesNotMatch(home,/<Alex>|<project\d>|data-action="sample"/);
  const all=ids(projectList(state),"project");
  assert.deepEqual(all.sort(),["0","1","2","3","4","5"]);
  assert.deepEqual(projects.map(p=>p.project_id),all);
});

test("locale changes presentation without changing destinations or recovery permissions",()=>{
  const english=names(),p=preferences();
  for(const lang of ["en","zh-CN"]){
    document.documentElement.lang=lang;
    for(const key of tasks)assert.equal(names()[key]===english[key],lang==="en");
    const page=settingsPage("general",p,false,false);
    const options=controls(page,"language");
    assert.equal(options.length,2);
    assert.deepEqual(options.filter(disabled).map(b=>b.match(/data-i="([^"]+)"/)[1]),["language:"+lang]);
    const menu=accountMenu(),account=profile(user);
    assert.deepEqual(buttons(menu).map(action),["profile","prefs","logout"]);
    assert.deepEqual(ids(menu,"prefs"),["general"]);
    assert.equal(buttons(account).length,0);
    assert.match(account,/&lt;Alex&gt;/);
    assert.match(account,/&lt;account&gt;@example.invalid/);
    assert.doesNotMatch(account,/<Alex>|<account>/);
  }
});

test("settings keep language and supported recovery in a single place, with immediate dismissal",()=>{
  for(const lang of ["en","zh-CN"])for(const recovery of [false,true])for(const raw of [false,true]){
    document.documentElement.lang=lang;
    const tabs=["general","analysis","privacy"];
    for(const tab of tabs){
      const html=settingsPage(tab,preferences(),recovery,raw);
      assert.deepEqual(ids(html,"prefs"),tabs);
      assert.doesNotMatch(html,/My account|我的账户|Done|完成|data-action="(?:profile|logout)"/);
      assert.equal(controls(html,"language").length,tab==="general"?2:0);
      assert.equal(controls(html,"recovery").length,Number(recovery&&tab==="privacy"));
      if(tab==="privacy")assert.match(html,/href="\/"/);
      assert.equal(controls(html,"close").length,1);
      assert.match(controls(html,"close")[0],/aria-label="(Close settings|关闭设置)"/);
    }
  }
});

test("preferences accept only known device values and tolerate unavailable storage",t=>{
  const original=Object.getOwnPropertyDescriptor(globalThis,"localStorage");
  t.after(()=>{
    if(original)Object.defineProperty(globalThis,"localStorage",original);
    else delete globalThis.localStorage;
  });
  const storage={getItem(){throw Error("Storage unavailable");}};
  Object.defineProperty(globalThis,"localStorage",{configurable:true,value:storage});
  const defaults={start:"landing",motion:"on",palette:"echo"};
  assert.deepEqual(preferences(),defaults);
  storage.getItem=()=>"unknown";
  assert.deepEqual(preferences(),defaults);
  const saved={"studio.view.start":"home","studio.view.motion":"off","studio.view.palette":"contrast"};
  storage.getItem=key=>saved[key]??null;
  const p=preferences(),classes={};
  assert.deepEqual(p,{start:"home",motion:"off",palette:"contrast"});
  document.body={classList:{toggle:(key,value)=>{classes[key]=value;}}};
  applyPreferences(p);
  assert.deepEqual(classes,{noMotion:true,contrast:true});
  applyPreferences(defaults);
  assert.deepEqual(classes,{noMotion:false,contrast:false});
});

const revision={asset_id:"asset",dataset_revision_id:"r1",dataset_name:"<dataset>",original_filename:"<file>.csv",
  revision_number:1,source_format:"csv",source_bytes:200};
const table={total_rows:4,columns:[{name:"<column>",unit:"<unit>"}],rows:Array(4).fill(["PRIVATE_CELL"])};

test("library groups versions by asset while checks retain each revision and escape issue locations",()=>{
  const revisions=[revision,{...revision,dataset_revision_id:"r2",revision_number:2}];
  const library=monthly({page:"home",revisions},false);
  const checks=monthly({page:"checks",revisions},true);
  assert.deepEqual(ids(library,"versions"),["asset"]);
  assert.deepEqual(ids(library,"revision"),["r1","r2"]);
  assert.deepEqual(ids(checks,"inspect"),["r1","r2"]);
  assert.equal(controls(checks,"browse").length,0);
  assert.equal(controls(library,"pair").length,0);
  assert.equal(controls(checks,"pair").length,1);
  const issues=quality({...revision,quality:{warnings:[],confirmations:[],
    blocking_errors:[{code:"<error>",location:{column:"<column>",row:4}}]}});
  assert.match(issues,/&lt;error&gt;[^<]*&lt;column&gt;[^<]*4/);
  assert.doesNotMatch(library+checks+issues,/<(?:dataset|file|error|column)>/);
});

test("analysis needs a selected source and a nonblank question, and previews never show cell values",()=>{
  for(const selected of [null,revision])for(const goal of ["  ","</textarea><img>"]){
    const html=monthly({page:"studio",goal,revisions:[revision],revision:selected,preview:{tables:[table]}},true);
    const run=controls(html,"begin");
    assert.equal(run.length,1);
    assert.equal(disabled(run[0]),!selected||!goal.trim());
    assert.deepEqual(ids(html,"inspect"),selected?["r1"]:[]);
    assert.equal(controls(html,"preview").length,Number(!!selected));
    assert.doesNotMatch(html,/<img>|<column>|<unit>|PRIVATE_CELL/);
    if(goal.trim())assert.match(html,/&lt;\/textarea&gt;&lt;img&gt;/);
  }
  const preview=previewTable(table);
  assert.match(preview,/&lt;column&gt;[^<]*&lt;unit&gt;/);
  assert.equal(preview.match(/<td>/g).length,3);
  assert.doesNotMatch(preview,/PRIVATE_CELL|<column>|<unit>/);
});

const source={asset:"asset",filename:"<file>.csv",version:1,months:["2024-01","2024-02"],
  regions:["West"],currency:"USD",totals:["50","80"],values:[["50"],["80"]]};
const focus={m:1,r:-1,kind:"trend"};
const doc={id:"saved",cursor:0,focus,start:{question:"<initial>"},pins:[{index:0,focus}],
  logs:[{q:"<initial>",focus},{q:"<failed>",reason:"scope"}]};
const active={doc,sources:[source]};

test("reports link only pinned analyses and reconciliations by saved document ID",()=>{
  const draft={...active,doc:{...doc,id:"draft",pins:[]}};
  const pair={doc:{id:"pair",kind:"reconcile"},sources:[source,source],reconciliation:{}};
  const list=reports({history:[draft,active,pair]});
  assert.deepEqual(ids(list,"openReport"),["saved","pair"]);
  assert.doesNotMatch(list,/<initial>|<file>/);
  assert.match(list,/&lt;initial&gt;/);
  assert.deepEqual(buttons(reports({history:[draft]})).map(action),["analysis"]);
});

test("unresolved follow-ups keep the last chart and stay out of pinned report content",()=>{
  const work=lab({active,tab:"work",draft:"</textarea><img>"});
  assert.match(work,/role="status"[^>]*>&lt;failed&gt;/);
  assert.match(work,/<svg class="chart"/);
  assert.doesNotMatch(work,/<initial>|<failed>|<img>|<file>/);
  assert.ok(!ids(work,"jump").includes("1"));
  const report=lab({active,tab:"report"});
  assert.deepEqual(ids(report,"versions"),["asset"]);
  assert.deepEqual(ids(report,"restore"),["0"]);
  assert.equal(controls(report,"proof").length,1);
  assert.match(report,/<small>&lt;initial&gt;<\/small>/);
  assert.doesNotMatch(report,/failed|<initial>|<file>/);
});
