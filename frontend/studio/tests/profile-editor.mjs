import test from "node:test";
import assert from "node:assert/strict";
import {avatarPreference,initial,nameDraft,profileForm} from "../profile-editor.js";
import {navigation,profile} from "../shell.js";

test("Name normalization uses code points and rejects blank or overlong names",()=>{
  assert.deepEqual(nameDraft("  Ａda  李 "),{name:"Ada 李",length:5,valid:true});
  assert.equal(initial("  alex "),"A");
  assert.equal(initial("陈晓"),"陈");
  for(const text of [" \n ","A\0B","𠮷".repeat(81)])assert.equal(nameDraft(text).valid,false);
  assert.equal(nameDraft("𠮷".repeat(80)).valid,true);
});

for(const lang of ["en","zh-CN"])test("Profile preview and navigation escape the account · "+lang,()=>{
  globalThis.document={documentElement:{lang}};
  const user={display_name:'"><img src=x>',account:"<bad>"};
  const form=profileForm(user,"mint");
  assert.match(form,lang==="en"?/Save changes/:/保存更改/);
  assert.match(form,/value="mint"[^>]+ checked/);
  assert.equal((form.match(/type="radio"/g)||[]).length,6);
  assert.doesNotMatch(form,/bad|type="email"/);
  for(const html of [form,profile(user,"mint"),navigation("home",user,"mint")]){
    assert.match(html,/data-tone="mint"/);
    assert.match(html,/&lt;img/);
    assert.doesNotMatch(html,/<img src=x>|<bad>/);
  }
});

test("Palette tokens are scoped to each account on this device",async()=>{
  const map=new Map();
  globalThis.localStorage={getItem:key=>map.get(key),setItem:(key,value)=>map.set(key,value)};
  const first=await avatarPreference("synthetic-one");
  assert.equal(first.color,"peach");
  assert.equal(first.set("sky"),true);
  assert.equal((await avatarPreference("synthetic-one")).color,"sky");
  assert.equal((await avatarPreference("synthetic-two")).color,"peach");
  assert.match([...map.keys()][0],/^studio\.avatar\.[0-9a-f]{64}$/);
  assert.deepEqual([...map.values()],["sky"]);
  map.set([...map.keys()][0],"__proto__");
  assert.equal((await avatarPreference("synthetic-one")).color,"peach");
  delete globalThis.localStorage;
  const blocked=await avatarPreference("synthetic-one");
  assert.equal(blocked.set("mint"),false);
  assert.equal(blocked.color,"mint");
});
