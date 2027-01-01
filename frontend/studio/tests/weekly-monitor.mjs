import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {emailChoices,emailChange,monitorForm,monitorOverview,monitorReport,mountMonitor} from "../weekly-monitor.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"},hidden:false};});
const blank=()=>({
  version:"",status:"off",enabled:false,mode:"manual",time:"09:00",zone:"Australia/Melbourne",
  alerts:false,nextAt:null,lastRead:null,lastIssue:null,expires:null,reports:[],messages:[]
});
const next=()=>Math.floor(Date.now()/1000)+300;
const active=()=>({...blank(),status:"active",enabled:true,version:"a".repeat(32),mode:"postgres",alerts:true,
  expires:next()+86400,nextAt:next()});
const report=()=>({
  start:"2026-01-05",end:"2026-01-18",at:1768784400,rule:"weekly-v4",currency:"AUD",
  prior:{units:70,sales:"900719925474099.01",contribution:"100.01"},
  current:{units:140,sales:"900719925474099.02",contribution:"-210.00"},
  findings:[{kind:"risk",impact:"210.00",units:140,product:"<product>",contribution:"-210.00"}]
});

for(const lang of ["en","zh-CN"]){
  test("Optional manual or database consent with no secrets · "+lang,()=>{
    document.documentElement.lang=lang;
    const form=monitorForm(blank());
    assert.match(form,/id="wmManual" value="manual" checked/);
    assert.match(form,/id="wmPostgres" value="postgres"  required/);
    assert.match(form,/id="wmSource" hidden/);
    assert.match(form,/id="wmConfirm" required/);
    assert.doesNotMatch(form,/type="password"|https?:\/\/[^\s]*postgres/);
    assert.match(form,lang==="en"?/Studio inbox only/:/仅发送站内消息/);
    assert.match(form,/PostgreSQL 17/);
    assert.match(monitorForm(active()),lang==="en"?/deletes existing automatic reports/:/删除已有自动周报/);
  });

  test("Exact week comparison and escaped product text · "+lang,()=>{
    document.documentElement.lang=lang;
    const html=monitorReport(report());
    assert.match(html,/2026-01-12 – 2026-01-18/);
    assert.match(html,/2026-01-05 – 2026-01-11/);
    assert.match(html,/−310\.01/);
    assert.match(html,/\+0\.01/);
    assert.match(html,/\+70/);
    assert.match(html,/&lt;product&gt;/);
    assert.doesNotMatch(html,/<product>/);
    assert.match(html,lang==="en"?/Loss AUD 210\.00/:/亏损 AUD 210\.00/);
  });
}

test("Every weekday is selectable and the form shares its clock with calendar export",()=>{
  for(let weekday=0;weekday<7;weekday++){
    const s={...active(),weekday},html=monitorForm(s);
    assert.ok(html.includes('<option value="'+weekday+'" selected>'));
    assert.equal(html.match(/id="wmTime"/g).length,1);
    assert.match(html,/id="wmDownload"[^>]+type="button"/);
    assert.doesNotMatch(html,/data-action="prefs"|wmMailSettings/);
    assert.ok(monitorOverview(s).includes("Every "+["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"][weekday]));
  }
  assert.match(monitorForm(blank()),/value="0" selected>Monday/);
});

test("Weekly mail is explicit, versioned and never carries a recipient or sample data",()=>{
  const state={version:"v",verified:true,lang:"zh",channel:"local",address:"private@invalid",reports:true,
    alerts:false,reminders:false,details:false,messages:[{subject:"private message"}]};
  const html=emailChoices(state);
  assert.match(html,/Test inbox only/);
  assert.doesNotMatch(html,/private|type="email"|id="wmMail-reminders" checked/);
  assert.doesNotMatch(emailChoices({...state,verified:false}),/type="checkbox"/);
  assert.match(emailChoices({...state,channel:"brevo",address:"<fake>"}),/&lt;fake&gt; · Brevo/);
  const form={...state},get=k=>({checked:form[k.slice(5)]});
  assert.deepEqual(emailChange(state,get),{});
  form.reminders=true;
  assert.deepEqual(emailChange(state,get),{mail:{version:"v",lang:"zh",reports:true,alerts:false,reminders:true,details:false}});
  assert.deepEqual(emailChange({...state,verified:false},get),{});
});

test("Data issues take precedence over prior successful reports and read messages",()=>{
  const s={...active(),reports:[report()],messages:[
    {kind:"stale",end:"2026-01-25",at:1769389200,read:true},
    {kind:"recovered",end:"2026-01-18",at:1768784400,read:false}]};
  for(const lastIssue of ["stale","incomplete","unavailable"]){
    const html=monitorOverview({...s,lastIssue});
    assert.match(html,/Retry/);
    assert.match(html,/Last successful report below/);
    assert.match(html,/Mark all as read/);
    assert.match(html,/1 unread/);
    assert.match(html,/has cleared/);
  }
  const restored=monitorOverview(s);
  assert.doesNotMatch(restored,/Last successful report below/);
  const paused=monitorOverview({...s,status:"paused",enabled:false});
  assert.match(paused,/id="wmResume"/);
  assert.doesNotMatch(paused,/id="wmRun"|id="wmPause"/);
});

function mount(t){
  const fields={},calls=[],counts=[],answers=[],hidden={value:false},access={value:true};
  const get=name=>fields[name]??=( {
    value:"",checked:false,hidden:false,textContent:"",innerHTML:"",focus(){},setAttribute(){},
    replaceChildren(){this.innerHTML="";},querySelectorAll(){return [];},reportValidity(){return true;}
  });
  get("Panel").hidden=true;
  get("Time").value="09:00";
  get("Day").value="0";
  get("Zone").value="Australia/Melbourne";
  get("ConfirmRevoke").hidden=true;
  const root={isConnected:true,closest:()=>hidden.value,querySelector:name=>get(name.slice(3)),scrollIntoView(){},
    replaceChildren(){this.innerHTML="";}};
  const request=async(path,init)=>{
    calls.push({path,body:JSON.parse(init.body),signal:init.signal});
    assert.equal(init.method,"POST");
    assert.equal(init.cache,"no-store");
    assert.equal(init.redirect,"error");
    const answer=answers.shift();
    if(answer?.statusCode)throw Object.assign(new Error("private internal detail"),{status:answer.statusCode});
    return answer;
  };
  const api=mountMonitor(root,request,()=>access.value,n=>counts.push(n));
  t.after(()=>api.dispose());
  return {get,calls,counts,answers,api,hidden,access,root};
}

test("Saving requires confirmation after the last edit and sends only the fixed scope",async t=>{
  const {get,calls,answers,api}=mount(t);
  answers.push(blank());
  await api.refresh();api.open();
  const form=get("Settings");
  get("Confirm").checked=true;
  get("Alerts").checked=get("Postgres").checked=true;
  get("Time").value="13:47";
  get("Day").value="6";
  get("Zone").value="Asia/Shanghai";
  form.oninput({target:get("Zone")});
  assert.equal(get("Confirm").checked,false);
  assert.equal(get("Source").hidden,false);
  form.onsubmit({preventDefault(){}});
  assert.equal(calls.length,1);
  get("Confirm").checked=true;
  answers.push(active());
  form.onsubmit({preventDefault(){}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(calls[1].path,"/weekly-monitor/save");
  assert.deepEqual(calls[1].body,{version:"",mode:"postgres",alerts:true,weekday:6,time:"13:47",zone:"Asia/Shanghai",confirmed:true});
});

test("Polling preserves a draft, blocks stale edits and requires explicit reload",async t=>{
  const {get,calls,answers,api}=mount(t);
  answers.push(blank(),blank(),active(),active());
  await api.refresh();api.open();
  get("Settings").oninput({target:get("Time")});
  get("Body").innerHTML="draft";
  await api.refresh();
  assert.equal(get("Body").innerHTML,"draft");
  await api.refresh();
  assert.equal(get("Body").innerHTML,"draft");
  assert.match(get("Error").textContent,/schedule changed/i);
  get("Confirm").checked=true;
  get("Settings").onsubmit({preventDefault(){}});
  assert.equal(calls.length,3);
  await get("Reload").onclick();
  assert.match(get("Body").innerHTML,/wmRun/);
});

test("Read and pause are version-bound, deletion is explicit, hidden and inactive views never write",async t=>{
  const {get,calls,counts,answers,api,hidden,access}=mount(t);
  const s={...active(),messages:[{kind:"reminder",end:"2026-01-18",at:1768784400,read:false}]};
  answers.push(s,active(),{...active(),status:"paused",enabled:false},blank());
  await api.refresh();
  assert.equal(counts.at(-1),1);
  await get("Read").onclick();
  api.open();
  hidden.value=true;await get("Run").onclick();hidden.value=false;
  access.value=false;await get("Run").onclick();access.value=true;
  document.hidden=true;await get("Run").onclick();document.hidden=false;
  assert.equal(calls.length,1);
  await get("Read").onclick();
  assert.equal(counts.at(-1),0);
  await get("Pause").onclick();
  assert.deepEqual(calls.slice(1).map(c=>c.path),["/weekly-monitor/read","/weekly-monitor/pause"]);
  assert.deepEqual(calls.at(-1).body,{version:s.version});
  get("Revoke").onclick();
  get("Disconnect").onclick();get("Keep").onclick();
  assert.equal(calls.length,3);
  get("Disconnect").onclick();get("Revoke").onclick();
  assert.equal(calls[3].path,"/weekly-monitor/disconnect");
});

test("Authorization loss clears reports, unknown writes are not replayed and a stale response cannot revive a disposed project",async t=>{
  const {get,calls,counts,answers,api,root}=mount(t);
  answers.push({...active(),nextAt:null,reports:[report()]},{statusCode:503},{statusCode:403});
  await api.refresh();api.open();
  assert.match(get("Toggle").innerHTML,/No further runs/);
  await get("Run").onclick();
  assert.match(get("Error").textContent,/unconfirmed/);
  assert.doesNotMatch(get("Error").textContent,/private/);
  await get("Run").onclick();
  assert.equal(calls.length,2);
  await get("Reload").onclick();
  assert.equal(get("Body").innerHTML,"");assert.equal(counts.at(-1),0);
  let finish;
  answers.push(new Promise(resolve=>{finish=resolve;}));
  const inFlight=api.refresh();
  api.dispose();finish(active());await inFlight;
  assert.equal(calls.at(-1).signal.aborted,true);
  assert.equal(root.innerHTML,"");
});

test("A pending legacy sample is scoped to the local proof and never rendered as a credential",()=>{
  const challenge="3".repeat(32), owner={verified:true,channel:"local",ownerChallenge:challenge};
  const html=emailChoices(owner);
  assert.match(html,/wmReceiptCode/);
  assert.doesNotMatch(html,new RegExp(challenge));
  assert.doesNotMatch(emailChoices({...owner,ownerChallenge:'<unsafe>'}),/wmReceiptCode|unsafe/);
  assert.doesNotMatch(emailChoices({...owner,channel:"brevo",address:"demo@example.org"}),/wmReceiptCode/);
});
