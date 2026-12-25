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

const accountRows=()=>server.map((p,i)=>({...p,project_version:1798176000123456+i,trashed:false}));

test("account names and reversible Trash come from the latest workspace across browsers",async()=>{
  const rows=accountRows(),a=projectPreferences("account-1",true),b=projectPreferences("account-1",true);
  const initial=await a.split(rows);
  const stale=(await b.split(rows)).projects[0];
  const calls=[];
  async function send(path,body){
    calls.push({path,body});
    const next={...rows[0],project_version:rows[0].project_version+800};
    assert.equal(body.expected_version,rows[0].project_version);
    if(path.endsWith("/rename"))next.name=body.name;
    else next.trashed=path.endsWith("/trash");
    rows[0]=next;
    return next;
  }
  await changePreference(initial.projects[0],rows,"rename","  Ｓales    plan ",send);
  assert.deepEqual(calls[0],{path:"/product-api/v2/projects/project-a/rename",
    body:{expected_version:stale.project_version,name:"Sales plan"}});
  assert.equal(initial.projects[0].name,"Original A");
  assert.throws(()=>changePreference(stale,rows,"trash",null,send),{status:409});
  const renamed=await b.split(rows);
  assert.equal(renamed.projects[0].name,"Sales plan");
  await changePreference(renamed.projects[0],rows,"trash",null,send);
  const after=await a.split(rows);
  assert.deepEqual(after.projects,[rows[1]]);
  assert.deepEqual(after.hiddenProjects,[rows[0]]);
  assert.throws(()=>changePreference(after.hiddenProjects[0],rows,"rename","Other",send),{status:409});
  const all=projectList({...after,pid:"project-b",raw:true});
  assert.doesNotMatch(all,/Sales plan/);
  assert.match(all,/Trash · 1/);
  await changePreference(after.hiddenProjects[0],rows,"restore",null,send);
  assert.deepEqual(calls.slice(1),[
    {path:"/product-api/v2/projects/project-a/trash",body:{expected_version:renamed.projects[0].project_version}},
    {path:"/product-api/v2/projects/project-a/restore",body:{expected_version:after.hiddenProjects[0].project_version}},
  ]);
  assert.deepEqual(await b.split(rows),{projects:rows,hiddenProjects:[]});
  assert.equal(saved.size,0);
});

test("old browser choices never override a synced workspace or migrate without confirmation",async()=>{
  const a=projectPreferences("account-1");
  const before=await a.split(server);
  changePreference(before.projects[0],server,"rename","Local choice");
  changePreference((await a.split(server)).projects[0],server,"trash");
  const old=[...saved];
  const rows=accountRows();
  const next=await a.split(rows);
  assert.deepEqual(next,{projects:rows,hiddenProjects:[]});
  assert.deepEqual([...saved],old);
  const rename=(entry,result)=>changePreference(entry,rows,"rename","New choice",async()=>result);
  const result={...rows[0],name:"New choice",project_version:rows[0].project_version+1};
  await assert.rejects(rename(next.projects[0],{...result,project_id:"project-b"}),{status:409});
  await assert.rejects(rename(next.projects[0],{...result,project_version:rows[0].project_version}),{status:409});
  await assert.rejects(rename(next.projects[0],{...result,trashed:true}),{status:409});
  await assert.rejects(rename(next.projects[0],{...result,name:"Other"}),{status:409});
  await assert.rejects(changePreference(next.projects[0],rows,"trash",null,async()=>{throw Error("offline")}));
  assert.deepEqual([...saved],old);
  const other=(await projectPreferences("account-2").split(rows)).projects[0];
  await rename(other,result);
  assert.deepEqual([...saved],old);
  await rename(next.projects[0],result);
  assert.deepEqual(JSON.parse([...saved.values()][0]),{alias:"",hidden:true});
  rows[0]=result;
  const refreshed=await a.split(rows);
  assert.deepEqual(refreshed,{projects:rows,hiddenProjects:[]});
  await changePreference(refreshed.projects[0],rows,"trash",null,async()=>
    ({...result,trashed:true,project_version:result.project_version+1}));
  assert.equal(saved.size,0);
});

test("unavailable storage never prevents a synced write, stale or invalid entries cannot trigger one",async()=>{
  Object.defineProperty(globalThis,"localStorage",{configurable:true,get(){throw Error("blocked");}});
  const prefs=projectPreferences("account-1",true),rows=accountRows();
  const entry=(await prefs.split(rows)).projects[0];
  let count=0;
  const send=async()=>{count++;return {...entry,trashed:true,project_version:entry.project_version+1};};
  for(const faulty of [{},{trashed:false},{project_version:12},{trashed:false,project_version:0.5},{trashed:false,project_version:0}]){
    await assert.rejects(prefs.split([{...server[0],...faulty}]));
  }
  for(const current of [[],server,[{...entry,trashed:true}],[{...entry,project_version:entry.project_version+10}]]){
    assert.throws(()=>changePreference(entry,current,"trash",null,send),{status:409});
  }
  assert.throws(()=>changePreference({...entry},rows,"trash",null,send));
  assert.throws(()=>changePreference(entry,rows,"delete",null,send));
  assert.throws(()=>changePreference(entry,rows,"rename","\ufb03".repeat(41),send));
  assert.throws(()=>changePreference(entry,rows,"rename","bad\ud800",send));
  assert.equal(count,0);
  assert.match(await changePreference(entry,rows,"trash",null,send),/Moved to Trash/);
  assert.equal(count,1);
  assert.equal(saved.size,0);
});

test("a late server conflict is never retried or written over a newer browser preference",async()=>{
  const prefs=projectPreferences("account-1");
  changePreference((await prefs.split(server)).projects[0],server,"rename","Before");
  const rows=accountRows();
  const entry=(await prefs.split(rows)).projects[0];
  let attempts=0;
  await assert.rejects(changePreference(entry,rows,"rename","Draft",async()=>{
    attempts++;
    throw Object.assign(Error("Conflict"),{status:409});
  }),{status:409});
  assert.equal(attempts,1);
  assert.equal(JSON.parse([...saved.values()][0]).alias,"Before");
  await changePreference(entry,rows,"rename","Confirmed",async()=>{
    changePreference((await prefs.split(server)).projects[0],server,"rename","Other browser tab");
    return {...rows[0],name:"Confirmed",project_version:entry.project_version+10};
  });
  assert.equal(JSON.parse([...saved.values()][0]).alias,"Other browser tab");
});
