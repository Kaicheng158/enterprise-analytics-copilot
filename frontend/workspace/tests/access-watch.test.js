import test from "node:test";
import assert from "node:assert/strict";
import {guard,verifyAccess,LIMIT,PERIOD} from "../access-watch.js";

function fixture(){
  let now=0, id=1;
  const changes=[], requests=[], callbacks=new Map();
  const g=guard({scope:()=>({id}),clock:()=>now,mask:v=>changes.push(v),deny:()=>changes.push("stop"),
    timers:{setTimeout(fn,limit){assert.equal(limit,LIMIT); callbacks.set(fn,fn);return fn;},
      clearTimeout(fn){callbacks.delete(fn);}},
    verify:(scope,signal)=>new Promise((ok,fail)=>requests.push({scope,ok,fail,signal}))});
  return {g,changes,requests,advance:delta=>now+=delta,replace:()=>id++,expire:()=>callbacks.forEach(f=>f())};
}

test("A wake cannot be unlocked by a delayed response or an old selection",async()=>{
  const {g,requests,changes,replace}=fixture();
  const first=g.wake(), second=g.wake();
  assert.equal(requests[0].signal.aborted,true);
  requests[0].ok();
  await first;
  replace();
  requests[1].ok();
  await Promise.resolve();
  assert.deepEqual(changes,[true,true]);
  assert.equal(requests[2].scope.id,2);
  requests[2].ok();
  await second;
  assert.deepEqual(changes,[true,true,false]);
});

test("Timeout and offline deny once even if a stale success arrives",async()=>{
  const {g,requests,changes,expire}=fixture();
  const pending=g.wake();
  expire();
  g.block();
  requests[0].ok();
  await pending;
  await g.wake();
  assert.deepEqual(changes,[true,"stop"]);
  assert.equal(requests.length,1);
});

test("Clock movement masks the content and expiry during suspension cannot authorize",async()=>{
  for(const gap of [-1,70000]){
    const {g,requests,changes,advance}=fixture();
    advance(gap);
    const hold=g.tick();
    advance(LIMIT);
    requests[0].ok();
    await hold;
    assert.deepEqual(changes,[true,"stop"]);
  }
});

test("Idle probes are single flight, disposal fences a delayed denial",async()=>{
  const {g,requests,changes,advance}=fixture();
  for(let i=0;i<PERIOD*2;i+=500){advance(500);g.tick();}
  assert.equal(requests.length,1);
  g.stop();
  requests[0].fail();
  await Promise.resolve();
  assert.deepEqual(changes,[]);
});

test("Identity, every comparison source, history and child provenance must match",async()=>{
  const session={session_id:"s",user:{user_id:"u"}};
  const scope={project:"p",revisions:["a","b"],sessions:["d"],parent:"t",child:"c"};
  const valid=[{principal:{session_id:"s",user_id:"u"}},
    {project_id:"p",revisions:["a","b"].map(id=>({dataset_revision_id:id,state:"ready",project_id:"p"}))},
    {ids:["d"]},{task_id:"c",status:"completed",report:{parent_id:"t",revision_id:"a"}}];
  const run=rows=>verifyAccess(session,scope,async()=>rows.shift());
  await run(structuredClone(valid));
  for(const change of [rows=>rows[0].principal.session_id="x",rows=>rows[0].principal.user_id="x",
    rows=>rows[1].revisions.pop(),rows=>rows[2].ids=[],rows=>rows[3].report.parent_id="x"]){
    const rows=structuredClone(valid);
    change(rows);
    await assert.rejects(run(rows));
  }
});

test("An old denial must recheck the new selection instead of erasing it",async()=>{
  const {g,requests,replace,changes}=fixture();
  const waiting=g.wake();
  replace();
  requests[0].fail();
  await Promise.resolve();
  assert.equal(requests[1].scope.id,2);
  requests[1].ok();
  await waiting;
  assert.deepEqual(changes,[true,false]);
});

test("Studio verifies catalog identity and active project access before syncing",async()=>{
  const session={session_id:"s",user:{user_id:"owner"}};
  const identity={principal:{session_id:"s",user_id:"owner"}};
  const scope={project:"p",revisions:[],syncProjects:true};
  const catalog={user_id:"owner",projects:[{project_id:"p",trashed:false}]};
  const run=(...rows)=>verifyAccess(session,scope,async()=>rows.shift());
  assert.deepEqual(await run(identity,catalog,{project_id:"p",revisions:[]}),{catalog});
  await assert.rejects(run(identity,{...catalog,user_id:"other"}));
  await assert.rejects(run(identity,{...catalog,projects:[]}));
  await assert.rejects(run(identity,catalog,{project_id:"other",revisions:[]}));
  catalog.projects[0].trashed=true;
  assert.deepEqual(await run(identity,catalog),{catalog,archived:true});
});

test("An archive must clear the previous view before it is visible again",async()=>{
  for(const handle of [true,false]){
    const actions=[];
    const g=guard({scope:()=>({project:"p"}),mask:on=>actions.push(on?"cover":"reveal"),
      verify:async()=>({archived:true}),deny:()=>actions.push("stop"),
      apply:handle?result=>{assert.ok(result.archived);actions.push("clear");}:undefined});
    await g.wake();
    assert.deepEqual(actions,handle?["cover","clear","reveal"]:["cover","stop"]);
  }
});

test("A deleted raw upload cannot stay open after a browser wakes",async()=>{
  const session={session_id:"s",user:{user_id:"owner"}},scope={project:"p",revisions:[],syncProjects:true,preview:"file"};
  const run=ids=>verifyAccess(session,scope,async path=>({
    "/auth-api/my-workspace":{principal:{session_id:"s",user_id:"owner"}},
    "/product-api/v2/studio/projects":{user_id:"owner",projects:[{project_id:"p",trashed:false}]},
    "/product-api/v2/projects/p/datasets":{project_id:"p",revisions:[]},
    "/product-api/v2/projects/p/tables":{ids}
  })[path]);
  await run(["file"]);
  await assert.rejects(run(["other"]));
});

test("An upload check cannot hold a closed preview open or unmask a different project",async()=>{
  let current={project:"p",preview:"upload"};
  const calls=[],actions=[];
  const g=guard({scope:()=>current,mask:on=>actions.push(on),deny:()=>actions.push("denied"),
    verify:(snapshot,signal)=>new Promise(done=>calls.push({snapshot,signal,done}))});
  const old=g.wake();
  current={project:"q",preview:""};
  const now=g.tick();
  assert.equal(calls[0].signal.aborted,true);
  calls[0].done();
  await old;
  assert.deepEqual(actions,[true,true]);
  calls[1].done();
  await now;
  assert.deepEqual(actions,[true,true,false]);
});

test("Raw-only ownership comes from the active account catalog and any open upload is checked",async()=>{
  const session={session_id:"s",user:{user_id:"owner"}};
  const scope={project:"p",rawOnly:true,syncProjects:true,revisions:[],sessions:[],preview:"upload"};
  const rows={"/auth-api/my-workspace":{principal:{session_id:"s",user_id:"owner"}},
    "/product-api/v2/studio/projects":{user_id:"owner",projects:[{project_id:"p",trashed:false}]},
    "/product-api/v2/projects/p/tables":{ids:["upload"]}};
  const run=()=>verifyAccess(session,scope,async path=>{assert.ok(Object.hasOwn(rows,path));return rows[path];});
  await run();
  scope.revisions=["monthly"];
  await assert.rejects(run);
  scope.revisions=[];
  rows["/product-api/v2/projects/p/tables"].ids=[];
  await assert.rejects(run);
  scope.preview="";
  rows["/product-api/v2/studio/projects"].projects=[];
  await assert.rejects(run);
});
