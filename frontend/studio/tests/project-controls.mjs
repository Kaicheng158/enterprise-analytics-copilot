import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {projectPreferences,changePreference} from "../project-controls.js";
import {landing,projectBar,projectList} from "../shell.js";

const user={display_name:"Owner"};
const server=[{project_id:"project-a",name:"Original A"},{project_id:"project-b",name:"Original B"}];
let saved;
beforeEach(ctx=>{
  globalThis.document={documentElement:{lang:"en"}};
  saved=new Map();
  const original=Object.getOwnPropertyDescriptor(globalThis,"localStorage");
  Object.defineProperty(globalThis,"localStorage",{configurable:true,value:{
    getItem:k=>saved.get(k)??null,
    setItem:(k,v)=>saved.set(k,v),
    removeItem:k=>saved.delete(k)
  }});
  ctx.after(()=>{
    if(original)Object.defineProperty(globalThis,"localStorage",original);
    else delete globalThis.localStorage;
  });
});

test("display aliases and reversible trash apply only to this account's currently authorized projects",async()=>{
  const prefs=projectPreferences("account-1");
  const {projects}=await prefs.split(server);
  changePreference(projects[0],server,"rename","   Analytics    plan  ");
  const renamed=(await prefs.split(server)).projects;
  assert.equal(renamed[0].name,"Analytics plan");
  assert.deepEqual(server.map(p=>p.name),["Original A","Original B"]);
  changePreference(renamed[0],server,"trash");
  const next=await projectPreferences("account-1").split(server);
  assert.deepEqual(next.projects,[server[1]]);
  assert.equal(next.hiddenProjects[0].name,"Analytics plan");
  assert.doesNotMatch(JSON.stringify([...saved]),/Original|account-1|project-a|project-b/);
  assert.deepEqual(await projectPreferences("account-2").split(server),{projects:server,hiddenProjects:[]});
  assert.deepEqual(await prefs.split([server[1]]),{projects:[server[1]],hiddenProjects:[]});
  changePreference(next.hiddenProjects[0],server,"restore");
  const restored=(await prefs.split(server)).projects;
  assert.equal(restored[0].name,"Analytics plan");
  changePreference(restored[0],server,"rename",server[0].name);
  assert.equal(saved.size,0);
});

test("revoked, stale, forged or invalid changes do not modify preferences",async()=>{
  const prefs=projectPreferences("account-1");
  const entry=(await prefs.split(server)).projects[0];
  assert.throws(()=>changePreference(entry,[],"trash"));
  assert.throws(()=>changePreference(entry,[{...entry,name:"changed"}],"trash"));
  assert.throws(()=>changePreference({...entry},server,"trash"));
  assert.throws(()=>changePreference(entry,server,"restore"));
  assert.throws(()=>changePreference(entry,server,"delete"));
  for(const invalid of ["\x01","  ","x".repeat(121),"A\u202eB",null,42])
    assert.throws(()=>changePreference(entry,server,"rename",invalid));
  assert.equal(saved.size,0);
  changePreference(entry,server,"rename","Valid");
  assert.throws(()=>changePreference(entry,server,"trash"));
  assert.equal((await prefs.split(server)).projects[0].name,"Valid");
  const key=saved.keys().next().value;
  for(const corrupted of ["!",'{"alias":42,"hidden":"false"}','{"alias":"\\u0000"}']){
    saved.set(key,corrupted);
    assert.deepEqual(await prefs.split(server),{projects:server,hiddenProjects:[]});
  }
});

test("disabled browser storage gives temporary feedback and never mutates the server list",async()=>{
  Object.defineProperty(globalThis,"localStorage",{configurable:true,get(){throw Error("blocked");}});
  const prefs=projectPreferences("account-1");
  const entry=(await prefs.split(server)).projects[0];
  assert.match(changePreference(entry,server,"trash"),/until you reload/);
  assert.deepEqual((await prefs.split(server)).hiddenProjects,[server[0]]);
  assert.deepEqual((await projectPreferences("account-1").split(server)).projects,server);
});

test("project actions remain separate from open buttons and the Studio switcher in both languages",async()=>{
  const prefs=projectPreferences("account-1");
  const {projects}=await prefs.split(server);
  changePreference(projects[0],server,"rename",'<img src="x">');
  const current=await prefs.split(server);
  const state={...current,pid:"project-a",raw:true};
  for(const lang of ["en","zh-CN"]){
    document.documentElement.lang=lang;
    for(const html of [landing(state,user),projectList(state)]){
      assert.equal(html.match(/data-project-menu=/g).length,2);
      assert.equal(html.match(/data-action="project"/g).length,2);
      assert.match(html,/<\/button>\s*<button type="button" class="projectMore"/);
      assert.match(html,lang==="en"?/Project actions for/:/项目操作/);
      assert.match(html,/&lt;img src=&quot;x&quot;&gt;/);
      assert.doesNotMatch(html,/<img\b/);
    }
    const bar=projectBar(state,"");
    assert.match(bar,/id="project"/);
    assert.doesNotMatch(bar,/data-project-menu|<img\b/);
    assert.match(projectList(state),/id="projectSearch"/);
  }
  changePreference(current.projects[0],server,"trash");
  changePreference(current.projects[1],server,"trash");
  const hidden=await prefs.split(server);
  assert.match(projectList(hidden),/id="projectBin".*[\s\S]*回收站 · 2/);
  assert.doesNotMatch(projectList(hidden),/data-action="project"/);
  assert.match(landing(hidden,user),/回收站/);
});
