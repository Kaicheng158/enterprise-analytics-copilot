import {test,beforeEach} from "node:test";
import assert from "node:assert/strict";
import {bindModelAccess,accessPanel,publicAccess} from "../model-access.js";
import {settingsPage,preferences} from "../shell.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});
const testKey="sk-"+"x".repeat(22);
const platform={mode:"platform",platform:{status:"ready",remaining:4},has_key:false,
  expires_at:null,version:"1".repeat(64)};
const byok={...platform,mode:"byok",has_key:true,expires_at:1784500000,version:"2".repeat(64)};

test("Model access is opt-in and localized, without key previews",()=>{
  for(const lang of ["en","zh-CN"]){
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    assert.doesNotMatch(settingsPage("general",preferences(),true,true),/data-i="model"|modelAccess/);
    const privacy=settingsPage("privacy",preferences(),true,true,true,true,true);
    assert.match(privacy,/DeepSeek/);
    assert.match(privacy,zh?/敏感信息/:/sensitive details/);
    assert.doesNotMatch(settingsPage("privacy",preferences(),true,true),/DeepSeek/);
    const page=settingsPage("model",preferences(),true,true,true);
    assert.match(page,/data-i="model"/);
    assert.match(page,zh?/模型与 API/:/Model & API/);
    for(const data of [platform,byok]){
      const html=accessPanel({...data,key:testKey,preview:testKey});
      assert.ok(!html.includes(testKey)&&!html.includes(data.version));
      const input=html.match(/<input[^>]+>/)[0];
      assert.match(input,/type="password"/);
      assert.match(input,/autocomplete="off"/);
      assert.doesNotMatch(input,/\b(?:name|value)=/);
      assert.match(html,zh?/墨尔本时间午夜/:/midnight in Melbourne/);
      assert.match(html,zh?/今日剩余 4 \/ 5/:/4 of 5 left today/);
      assert.equal(html.includes("modelRemove"),data.has_key);
    }
  }
});

test("Only public status metadata may cross the workspace boundary",()=>{
  const status=publicAccess({...byok,secret:testKey,platform:{...byok.platform,key:testKey}});
  assert.deepEqual(status,byok);
  for(const value of [{version:testKey},{mode:testKey},{expires_at:testKey},
                       {platform:{remaining:testKey,status:"ready"}},{platform:{remaining:5,status:testKey}}]){
    assert.throws(()=>publicAccess({...byok,...value}),/Invalid model status/);
  }
  for(const status of ["live_quota","site_quota","live_review","live_off","live_busy"]){
    const state=publicAccess({...platform,platform:{status,remaining:0}});
    assert.doesNotMatch(accessPanel(state),/4 of 5 left/);
  }
});

// Each paint replaces input nodes, just like the modal.
function panel(){
  return {
    isConnected:true,
    set innerHTML(value){
      this.body=value;
      this.nodes=new Map([...value.matchAll(/id="([^"]+)"/g)].map(([,id])=>["#"+id,{value:"",focus(){}}]));
    },
    querySelector(id){return this.nodes.get(id);}
  };
}

test("Reopening settings refreshes only validated availability and never makes a write",async()=>{
  const host=panel(),updates=[];
  for(const reply of [{...platform,key:testKey},{...platform,version:"bad"}]){
    await bindModelAccess(host,{read:()=>reply,refreshed:value=>updates.push(value),
      write:()=>assert.fail("Unexpected write"),updated:()=>assert.fail("Unexpected switch")});
  }
  assert.deepEqual(updates,[platform]);
});

test("Save clears the field immediately, blocks repeats and removes without sending a key",async()=>{
  const host=panel(),updates=[],writes=[];
  let resolve;
  await bindModelAccess(host,{read:()=>platform,write:body=>{
    writes.push(body);
    return new Promise(done=>{resolve=done;});
  },updated:data=>updates.push(data)});
  const input=host.querySelector("#modelKey"),save=host.querySelector("#modelSave");
  input.value="wrong";
  await save.onclick();
  assert.equal(writes.length,0);
  assert.equal(input.value,"");
  input.value=testKey;
  input.oninput();
  const request=save.onclick();
  assert.equal(input.value,"");
  assert.ok(save.disabled);
  await save.onclick();
  assert.deepEqual(writes,[{action:"save",version:platform.version,key:testKey}]);
  resolve({...byok,key:testKey});
  await request;
  assert.deepEqual(updates,[byok]);
  assert.ok(!host.body.includes(testKey));
  const removal=host.querySelector("#modelRemove").onclick();
  assert.deepEqual(writes[1],{action:"remove",version:byok.version});
  resolve(platform);
  await removal;
  assert.deepEqual(updates,[byok,platform]);
});

test("A rejected or uncertain write never repeats or reflects a secret",async()=>{
  for(const code of ["live_key","live_changed","live_busy",testKey]){
    let writes=0;
    const host=panel();
    await bindModelAccess(host,{read:()=>platform,write:async()=>{writes++;throw {code,message:testKey};},
      updated:()=>assert.fail("Unconfirmed switch")});
    const key=host.querySelector("#modelKey");
    key.value=testKey;
    await host.querySelector("#modelSave").onclick();
    assert.equal(writes,1);
    assert.equal(key.value,"");
    const text=host.querySelector("#modelNotice").textContent;
    assert.ok(text&&!text.includes(testKey));
  }
});
