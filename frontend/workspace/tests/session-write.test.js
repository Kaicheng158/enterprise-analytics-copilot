import assert from "node:assert/strict";
import test from "node:test";
import {sessionWrite} from "../session-write.js";

const current={user:{user_id:"owner"},session_id:"one",csrf_token:"stale"};
const original={method:"POST",headers:{"X-CSRF-Token":"stale","Idempotency-Key":"fixed"},body:"synthetic"};
const path="/product-api/v2/projects/example/retention/version";
const reply = fields => ({ok:true, json:async()=>({...current,csrf_token:"fresh",...fields})});

test("rotation replaces only the outgoing CSRF token", async()=>{
  const calls=[];
  await sessionWrite(current,path,original,()=>true,assert.fail,async(url,options)=>{
    calls.push([url,options]);
    return reply({});
  });
  assert.deepEqual(calls.map(([p])=>p),["/auth-api/session",path]);
  assert.equal(calls[1][1].headers["X-CSRF-Token"],"fresh");
  assert.equal(calls[1][1].headers["Idempotency-Key"],"fixed");
  assert.equal(calls[1][1].body,original.body);
  assert.equal(original.headers["X-CSRF-Token"],"stale");
});

test("account, session or token mismatch prevents the write",async()=>{
  for(const fields of [{user:{user_id:"other"}},{session_id:"changed"},{csrf_token:null}]) {
    let calls=0,cleared=false;
    await assert.rejects(sessionWrite(current,path,original,()=>true,()=>{cleared=true;},
      async()=>{calls++;return reply(fields);}),/verified/);
    assert.equal(calls,1);
    assert.ok(cleared);
  }
});

test("switching during refresh cancels before dispatch",async()=>{
  let valid=true, calls=0;
  await assert.rejects(sessionWrite(current,path,original,()=>valid,assert.fail,
    async()=>{calls++;valid=false;return reply({});}),{name:"AbortError"});
  assert.equal(calls,1);
});

test("no retry on uncertainty, and no external writes",async()=>{
  let posts=0;
  await assert.rejects(sessionWrite(current,path,original,()=>true,assert.fail,async url=>{
    if (url===path) {posts++;throw Error("unknown");}
    return reply({});
  }),/unknown/);
  assert.equal(posts,1);
  assert.throws(()=>sessionWrite(current,"//invalid.example",original,()=>true,assert.fail));
});

test("recovery writes require the same live session, not a replacement login",async()=>{
  const calls=[];
  let changed=false;
  await assert.rejects(sessionWrite(current,"/auth-api/recovery/manage",original,()=>true,()=>{changed=true;},
    async url=>{calls.push(url);return reply({session_id:"next"});}));
  assert.equal(changed,true);
  assert.deepEqual(calls,["/auth-api/session"]);
  assert.throws(()=>sessionWrite(current,"/auth-api/recovery/reset",original,()=>true,assert.fail));
});
