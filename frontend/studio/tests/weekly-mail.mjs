import {test,beforeEach} from "node:test";
import assert from "node:assert/strict";
import {settingsPage,preferences} from "../shell.js";
import {monitorForm} from "../weekly-monitor.js";
import {mailPanel,bindMailNotifications,mailDocument} from "../weekly-mail.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"},hidden:false};});
const project={name:"Shop <svg onload=bad()>",project_id:"test"};
const empty=()=>({
  version:"",address:"test@example.invalid",verified:false,pending:false,expires:null,codeExpires:null,
  resendAt:null,blockedUntil:null,delivery:"idle",lang:"",messages:[],schedule:"off",scheduleAlerts:false,
  reports:false,alerts:false,reminders:false,details:false
});
const pin=()=>({...empty(),version:"pending",pending:true,lang:"en",delivery:"sent",
  codeExpires:Math.floor(Date.now()/1000)+60,
  messages:[{id:"safe-id",kind:"verify",subject:"Verify",plain:"Code\n012345",html:"",at:1700000000}]});
const verified=()=>({...empty(),version:"bound",verified:true,lang:"en"});

for(const lang of ["en","zh-CN"]){
  test("Only the email-enabled preview exposes the project tab, reader and notices · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    assert.doesNotMatch(settingsPage("general",preferences(),true,true,true,true),/data-i="notifications"/);
    assert.match(settingsPage("notifications",preferences(),true,true,false,true,true),zh?/通知/:/Notifications/);
    assert.match(settingsPage("notifications",preferences(),true,true,false,true,true),/id="mailSettings"/);
    const local=mailPanel(empty(),project);
    assert.match(local,zh?/不会发到外部邮箱/:/No external email/);
    assert.doesNotMatch(local,/mailOptions|mailSample|type="email"|<svg onload/);
    assert.match(local,/&lt;svg onload/);
    assert.match(mailPanel(pin(),project),/mailPin">012345/);
    const active=mailPanel(verified(),project);
    assert.match(active,zh?/当前仅发送通知/:/Notice only/);
    assert.match(active,/id="mailDetails" type="checkbox" >/);
    assert.doesNotMatch(active,/ checked|mailPin/);
    assert.match(mailPanel({...verified(),schedule:"paused"},project),zh?/已暂停/:/paused/);
    assert.match(mailPanel({...verified(),schedule:"manual"},project),zh?/上传/:/Upload reminders only/);
    document.querySelector=()=>({content:"preview"});
    assert.doesNotMatch(monitorForm({mode:"manual",status:"off"}),/仅发送站内消息|Studio inbox only/);
  });
}

test("Inbox list escapes envelope metadata and keeps received HTML and body text out of Studio",()=>{
  const panel=mailPanel({...verified(),address:'<img src="private">',messages:[
    {kind:"report",id:'"><input>',subject:'<script>bad</script>',at:100,plain:"raw amount",html:"<iframe>malicious</iframe>"}
  ]},project);
  assert.doesNotMatch(panel,/raw amount|<img|<iframe|<script>|<input>/);
  assert.match(panel,/&lt;script&gt;/);
  assert.match(panel,/data-mail-open="0"/);
});

test("Reader keeps inert table formatting and drops scripts, navigation, events and remote resources",()=>{
  const nodes=["P","A","HTML","SCRIPT","META","IMG","svg","FORM","IFRAME"].map(tagName=>({
    tagName,attributes:["href","onclick","style","src","background","target"].map(name=>({name})),
    remove(){this.removed=true;},
    removeAttribute(name){this.attributes=this.attributes.filter(a=>a.name!==name);}
  }));
  document.createElement=name=>{
    assert.equal(name,"template");
    return {content:{querySelectorAll:()=>nodes},set innerHTML(v){assert.equal(v,"fixture");},get innerHTML(){return "<p>clean</p>";}};
  };
  const html=mailDocument("fixture");
  assert.match(html,/default-src 'none'/);
  assert.match(html,/base-uri 'none'; form-action 'none'/);
  assert.match(html,/<body><p>clean<\/p>/);
  assert.deepEqual(nodes.filter(x=>!x.removed).map(x=>x.tagName),["P","A"]);
  for(const node of nodes.slice(0,2))assert.deepEqual(node.attributes,[{name:"style"}]);
});

function fixture(t){
  const nodes={},calls=[],answers=[];
  const get=id=>nodes[id]??={textContent:"",value:"",checked:false,hidden:false,disabled:false,
    open:false,focus(){},replaceChildren(){this.innerHTML="";},querySelectorAll(){return [];}};
  const host={isConnected:true,querySelector:id=>get(id.slice(5))};
  const request=async(op,payload)=>{
    calls.push([op,payload]);
    const next=answers.shift();
    if(next?.status)throw Object.assign(new Error("private backend detail"),next);
    return next;
  };
  t.after(()=>{host.isConnected=false;});
  return {host,get,calls,answers,start:()=>bindMailNotifications(host,project,request)};
}

test("No current project means no request and a route to create one",async t=>{
  const {host}=fixture(t);
  await bindMailNotifications(host,undefined,()=>assert.fail("Unscoped request"));
  assert.match(host.innerHTML,/data-action="create"/);
  assert.doesNotMatch(host.innerHTML,/mailInbox/);
});

test("Issue and verify only a six-digit code, with no recipient override or duplicate submission",async t=>{
  const {start,calls,get,answers}=fixture(t);
  answers.push(empty(),pin(),verified());
  await start();
  const pending=get("Issue").onclick();
  await get("Issue").onclick();
  await pending;
  const submit=()=>get("Verification").onsubmit({preventDefault(){}});
  get("Code").value="invalid";
  await submit();
  assert.equal(calls.length,2);
  get("Code").value="012345";
  const result=submit();
  assert.equal(get("Code").value,"");
  await result;
  assert.deepEqual(calls,[["load",{}],["issue",{version:"",lang:"en"}],["verify",{version:"pending",code:"012345"}]]);
  assert.doesNotMatch(get("Body").innerHTML,/012345|mailCode/);
});

test("Invalid code reloads the server counter without retrying, then uses the current version",async t=>{
  const {start,calls,get,answers}=fixture(t);
  answers.push(pin(),{status:422},{...pin(),version:"updated"},verified());
  await start();
  get("Code").value="123456";
  await get("Verification").onsubmit({preventDefault(){}});
  assert.match(get("Error").textContent,/Check the latest code/);
  get("Code").value="012345";
  await get("Verification").onsubmit({preventDefault(){}});
  assert.deepEqual(calls.map(c=>c[0]),["load","verify","load","verify"]);
  assert.equal(calls.at(-1)[1].version,"updated");
});

test("No surprise delivery while edits are pending, a saved sample uses the saved language",async t=>{
  const {start,calls,get,answers}=fixture(t);
  answers.push(verified(),{...verified(),reports:true,details:true,lang:"zh",version:"next"},
    {...verified(),delivery:"queued"});
  await start();
  get("Reports").checked=get("Details").checked=true;
  get("Lang").value="zh";
  get("Options").onchange();
  assert.equal(get("Sample").disabled,true);
  await get("Sample").onclick();
  assert.equal(calls.length,1);
  await get("Save").onclick();
  await get("Sample").onclick();
  assert.deepEqual(calls.slice(1),[
    ["save",{version:"bound",reports:true,alerts:false,reminders:false,details:true,lang:"zh"}],
    ["sample",{version:"next",lang:"zh"}]
  ]);
  assert.match(get("Body").innerHTML,/Queued for delivery/);
  assert.equal(get("Sample").disabled,true);
});

test("A stale request cannot reveal or restore a detached project's inbox",async t=>{
  const {start,host,answers,get}=fixture(t);
  let finish;
  answers.push(new Promise(resolve=>{finish=resolve;}));
  const call=start();
  host.isConnected=false;
  finish(pin());
  await call;
  assert.equal(get("Body").innerHTML,undefined);
});

test("Unconfirmed writes are never replayed, and disconnect needs deliberate confirmation",async t=>{
  const {start,calls,answers,get}=fixture(t);
  answers.push(verified(),{status:503},verified(),empty());
  await start();
  await get("Sample").onclick();
  assert.equal(get("Body").innerHTML,"");
  assert.doesNotMatch(get("Error").textContent,/private backend detail/);
  assert.equal(get("Reload").hidden,false);
  await get("Reload").onclick();
  get("Disconnect").onclick();
  get("Keep").onclick();
  await get("Revoke").onclick();
  assert.equal(calls.length,3);
  get("Disconnect").onclick();
  await get("Revoke").onclick();
  assert.deepEqual(calls.map(c=>c[0]),["load","sample","load","disconnect"]);
  assert.doesNotMatch(get("Body").innerHTML,/mailSample|mailRevoke/);
});

const registered=channel=>({...verified(),channel,address:"owner@example.invalid"});
for(const lang of ["en","zh-CN"]){
  test("Registered address is read-only, subscriptions start off and delivery modes stay distinct · "+lang,()=>{
    document.documentElement.lang=lang;
    const zh=lang==="zh-CN";
    for(const channel of ["local","brevo"]){
      const html=mailPanel(registered(channel),project);
      assert.match(html,zh?/注册邮箱/:/Registration email/);
      assert.match(html,/owner@example\.invalid/);
      assert.match(html,/mailReports.*type="checkbox"/);
      assert.match(html,/mailAlerts.*type="checkbox"/);
      assert.doesNotMatch(html,/ checked|mailDisconnect|mailCode|mailIssue|mailVerify|type="email"|Remove address|解除绑定/);
      if(channel==="local"){
        assert.match(html,/mailInbox/);
        assert.match(html,zh?/不会发到外部邮箱/:/No external email/);
        assert.doesNotMatch(html,/Brevo|mailSendNow/);
      }else{
        assert.match(html,/Brevo/);
        assert.match(html,/id="mailSampleConfirm" hidden/);
        assert.doesNotMatch(html,/mailInbox|测试收件箱|Test inbox/);
      }
    }
    const accepted=mailPanel({...registered("brevo"),delivery:"accepted",expires:1700000000},project);
    assert.match(accepted,zh?/Brevo 已受理/:/Brevo accepted/);
    assert.match(accepted,/mailDisconnect/);
    assert.doesNotMatch(accepted,/delivered|已送达|解除绑定|Remove address/i);
    const escaped=mailPanel({...registered("brevo"),address:"<script>bad</script>"},project);
    assert.doesNotMatch(escaped,/<script>/);
  });
}

test("Real sample requires explicit confirmation and never sends a recipient or an email challenge",async t=>{
  const {start,calls,answers,get}=fixture(t);
  answers.push(registered("brevo"),{...registered("brevo"),delivery:"accepted",version:"next"});
  await start();
  assert.equal(get("Issue").onclick,undefined);
  assert.equal(get("Verification").onsubmit,undefined);
  get("Lang").value="en";
  await get("SendNow").onclick();
  get("Sample").onclick();
  assert.equal(get("SampleConfirm").hidden,false);
  get("CancelSample").onclick();
  await get("SendNow").onclick();
  get("Sample").onclick();
  get("Reports").checked=true;
  get("Options").onchange();
  assert.equal(get("SampleConfirm").hidden,true);
  get("Reports").checked=false;
  get("Options").onchange();
  await get("SendNow").onclick();
  assert.deepEqual(calls,[["load",{}]]);
  get("Sample").onclick();
  const sent=get("SendNow").onclick();
  await get("SendNow").onclick();
  await sent;
  assert.deepEqual(calls,[["load",{}],["sample",{version:"bound",lang:"en"}]]);
  assert.match(get("Body").innerHTML,/Brevo accepted/);
});

test("Project opt-in only persists explicit preferences. Reset retains registration and clears project options",async t=>{
  const {start,calls,answers,get}=fixture(t);
  const saved={...registered("local"),reports:true,alerts:true,version:"saved",expires:Math.floor(Date.now()/1000)+60};
  answers.push(registered("local"),saved,registered("local"));
  await start();
  get("Lang").value="en";
  get("Alerts").checked=get("Reports").checked=true;
  get("Options").onchange();
  await get("Save").onclick();
  assert.match(get("Body").innerHTML,/mailDisconnect/);
  get("Disconnect").onclick();
  await get("Revoke").onclick();
  assert.deepEqual(calls,[["load",{}],
    ["save",{version:"bound",lang:"en",reports:true,alerts:true,details:false,reminders:false}],
    ["disconnect",{version:"saved"}]]);
  assert.match(get("Body").innerHTML,/owner@example\.invalid/);
  assert.match(get("Notice").textContent,/registration email is unchanged/);
  assert.doesNotMatch(get("Body").innerHTML,/ checked|mailIssue|mailDisconnect/);
});

test("Invalid account state or channel change closes the panel without falling back to binding or sending again",async t=>{
  for(const next of [registered("local"),verified(),{...registered("brevo"),verified:false},
    {...registered("brevo"),address:"different@example.invalid"},{...registered("brevo"),messages:pin().messages}]){
    const {start,calls,answers,get}=fixture(t);
    answers.push(registered("brevo"),next);
    await start();
    await get("Refresh").onclick();
    assert.deepEqual(calls,[["load",{}],["load",{}]]);
    assert.equal(get("Body").innerHTML,"");
    assert.equal(get("Reload").hidden,false);
  }
});

test("Verified notification-only mailbox never claims to replace a login",()=>{
  const html=mailPanel({...registered("brevo"),notificationOnly:true},project);
  assert.match(html,/Verified delivery email|已验证的收件邮箱/);
  assert.match(html,/login is unchanged|登录账号保持不变/);
});
