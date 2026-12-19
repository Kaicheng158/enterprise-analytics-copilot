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
