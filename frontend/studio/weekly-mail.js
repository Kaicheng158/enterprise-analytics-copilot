// Isolated Studio only. No free-form recipients, persistence or external delivery.
import {t,esc,button} from "./views.js";
import {glyph} from "./orbit.js";

const locale=()=>t("en","zh");
const action=(id,title,style="link")=>`<button type="button" class="${style}" id="mail${id}">${title}</button>`;
const when=at=>new Date(at*1000).toLocaleString(t("en-AU","zh-CN"),
  {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
const expired=at=>!!at&&at*1000<=Date.now();
const choices=["reports","alerts","reminders","details"];

function schedule(s){
  if(s.schedule==="paused")return t("Monday schedule paused. Resume it to receive scheduled mail.",
    "周一计划已暂停，恢复后才会按时发送。");
  if(s.schedule==="manual")return t("Upload reminders only. Choose automatic reports in Monday schedule for reports and alerts.",
    "当前计划仅提醒上传。若要接收周报和预警，请在周一计划中改用自动周报。");
  if(s.schedule!=="postgres")return t("Try a sample now. For recurring mail, enable Monday schedule under Weekly check.",
    "可以先试收样例。定期收信还需在「经营周检」中启用「周一计划」。");
  return s.scheduleAlerts?t("Your Monday schedule is active, including risk checks.","周一计划已启用，包含风险提醒。"):
    t("Your schedule is active. Turn on risk alerts in Monday schedule for separate warnings.",
      "周一计划已启用。若要接收风险提醒，还需在计划中勾选风险通知。");
}

function preferences(s){
  const choice=(id,title,help)=>`<label class="mailChoice">
    <span><strong>${title}</strong><small>${help}</small></span>
    <input id="mail${id}" type="checkbox" ${s[id.toLowerCase()]?"checked":""}></label>`;
  return `<div id="mailOptions">
    ${choice("Reports",t("Weekly report","经营周报"),t("When your weekly check finishes.","每周检查完成后通知我。"))}
    ${choice("Alerts",t("Risk alerts","风险提醒"),t("When a risk appears or clears.","发现新风险或风险解除时通知我。"))}
    ${choice("Reminders",t("Data reminders","数据提醒"),t("Upload requests and late or incomplete data.","需要上传、更新或补全数据时通知我。"))}
    ${choice("Details",t("Include business figures","附上经营数据摘要"),
      t("Show amounts and product names, including in sample mail. Otherwise send a notice only.",
        "在邮件和样例中展示金额和商品名。关闭时只发送简短通知。"))}
    <label class="between mailLanguage">${t("Email language","邮件语言")}
      <select id="mailLang">${[["en","English"],["zh","简体中文"]].map(([code,label])=>
        `<option value="${code}" ${(s.lang||locale())===code?"selected":""}>${label}</option>`).join("")}</select>
    </label>
    <div class="row wrap">
      ${action("Save",t("Save preferences","保存偏好"),"primary")}
      <small id="mailUnsaved" hidden>${t("Save before sending a sample.","请先保存，再试收样例。")}</small>
    </div>
  </div>`;
}

function binding(s){
  const pending=s.pending&&!expired(s.codeExpires);
  return `<div class="mailIdentity">
    <div class="between wrap"><h3>${t("Delivery address","接收邮箱")}</h3>
      ${s.verified?`<span class="mailVerified">${glyph("check",15)}${t("Verified","已验证")}</span>`:""}
    </div>
    <strong class="mailAddress">${esc(s.address)}</strong>
    ${s.verified?`<p>${schedule(s)}</p>`:
      `<p>${pending?t("Read the six digits in your test inbox and enter them here.","请查看测试收件箱里的六位验证码，填入下方。"):
        t("Verify this test address to try weekly emails.","先验证这个测试邮箱，即可试收周报。")}</p>
      ${pending?`<form id="mailVerification" autocomplete="off">
        <label for="mailCode" class="muted">${t("Verification code · valid until ","验证码 · 有效期至 ")}${when(s.codeExpires)}</label>
        <div class="row wrap">
          <input id="mailCode" class="box" type="text" inputmode="numeric" maxlength="6" pattern="[0-9]{6}"
            autocomplete="off" placeholder="000000" required>
          <button id="mailVerify" class="primary" type="submit">${t("Verify","验证邮箱")}</button>
        </div>
      </form>`:""}
      ${action("Issue",pending?t("Resend code","重新发送验证码"):t("Send verification code","发送验证码"),pending?"link":"primary")}
      <small id="mailWait"></small>`}
  </div>`;
}

function delivery(s){
  const states={
    queued:t("Queued for delivery. Refresh to check the inbox.","邮件已排队，请刷新收件箱查看。"),
    failed:t("Delivery failed. Check the schedule and try again later.","投递失败，请核对计划后稍后再试。"),
    unknown:t("Delivery is unconfirmed. Check the inbox before trying again.","投递状态待核实，请先检查收件箱，避免重复发送。")
  };
  return Object.hasOwn(states,s.delivery)?`<p class="mailCaution">${states[s.delivery]}</p>`:"";
}

function inbox(s){
  return `<aside class="mailCard">
    <div class="between wrap">
      <h3>${glyph("mail",18)}${t("Test inbox","测试收件箱")}</h3>
      ${action("Refresh",t("Refresh","刷新"))}
    </div>
    <small>${t("Only this project receives mail here. No external email is sent.",
      "这里只接收本项目的测试邮件，不会发到外部邮箱。")}</small>
    ${s.verified?`<div class="mailTrial">
      <strong>${t("Try a weekly email","试收一封周报")}</strong>
      <small>${s.details?t("Includes synthetic figures.","包含合成经营数据。"):
        t("Notice only. Turn on business figures and save for a detailed report.","当前仅发送通知。开启并保存经营数据摘要后，可试收详细周报。")}</small>
      ${action("Sample",t("Send sample email","发送周报样例"),"border")}
    </div>`:""}
    ${delivery(s)}
    <div id="mailInbox">${s.messages.map((m,i)=>{
      const pin=s.pending&&m.kind==="verify"&&!expired(s.codeExpires)&&i===0?m.plain.match(/\b[0-9]{6}\b/)?.[0]:null;
      return `<button type="button" data-mail-open="${i}">
        <span><strong>${esc(m.subject)}</strong><small>${when(m.at)}</small>
        ${pin?`<span class="mailPin">${pin}</span>`:""}</span>${glyph("right",15)}
      </button>`;
    }).join("")||`<p class="mailEmpty">${t("Delivered emails will appear here.","收到的邮件会显示在这里。")}</p>`}</div>
  </aside>`;
}

export function mailPanel(s,project){
  return `<div class="mailScope">${glyph("projects",16)}<b>${esc(project.name)}</b>
      <span>${t("Project only","仅限当前项目")}</span></div>
    <div class="mailLayout">
      <div>${binding(s)}${s.verified?preferences(s):""}</div>
      ${inbox(s)}
    </div>
    ${s.version?`<div class="between wrap mailBottom">
      <small>${s.expires?t("Expires by ","最晚到期 ")+when(s.expires)+" · ":""}
        ${t("Cleared when this preview stops.","预览结束后清除。")}</small>
      ${action("Disconnect",t("Remove address","解除绑定"),"mailDanger")}
    </div>
    <div id="mailConfirm" hidden>
      <p>${t("Stop project emails and remove this binding, preferences and test inbox? Your Monday schedule will stay in place.",
        "停止此项目的邮件，删除邮箱绑定、偏好和测试邮件？周一计划会保留。")}</p>
      <div class="row wrap">${action("Keep",t("Cancel","取消"))}
        ${action("Revoke",t("Remove and delete","确认解绑并删除"),"border mailDanger")}</div>
    </div>`:""}`;
}

// A received message never enters the application DOM. Keep only layout markup
// in an inert template and display it inside a scriptless, opaque origin.
export function mailDocument(html){
  const template=document.createElement("template");
  template.innerHTML=html;
  for(const el of template.content.querySelectorAll("*")){
    if(!/^(TABLE|TFOOT|THEAD|TR|TD|TH|TBODY|STYLE|A|P|H[1-6]|DIV|SPAN|BR|STRONG|B|I|EM|SMALL|HR|UL|OL|LI)$/.test(el.tagName)){
      el.remove();
      continue;
    }
    for(const attr of [...el.attributes]){
      if(!/^(style|class|width|height|align|valign|cellspacing|cellpadding|colspan|rowspan|role|aria-label|bgcolor|border|dir|lang)$/.test(attr.name)){
        el.removeAttribute(attr.name);
      }
    }
  }
  return `<!doctype html><html lang="${locale()}"><head>
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'">
    <meta name="referrer" content="no-referrer"><style>body{margin:0}a{pointer-events:none}</style>
    </head><body>${template.innerHTML}</body></html>`;
}

function openMessage(host,m){
  const reader=host.querySelector("#mailReader");
  reader.innerHTML=`<header class="between">
    <div><h3 id="mailSubject"></h3><small>Analytics Copilot · ${when(m.at)}</small></div>
    <div class="row">
      ${action("Plain",t("Plain text","纯文本"),"link")}
      <button id="mailClose" type="button" aria-label="${t("Close email","关闭邮件")}">${glyph("close",20)}</button>
    </div>
  </header>
  <iframe id="mailFrame" title="${t("Email content","邮件正文")}" sandbox="" referrerpolicy="no-referrer"></iframe>
  <pre hidden></pre>`;
  reader.querySelector("#mailSubject").textContent=m.subject;
  const frame=reader.querySelector("iframe"),plain=reader.querySelector("pre"),toggle=reader.querySelector("#mailPlain");
  plain.textContent=m.plain;
  toggle.onclick=()=>{
    frame.hidden=!frame.hidden;
    plain.hidden=!frame.hidden;
    toggle.textContent=plain.hidden?t("Plain text","纯文本"):"HTML";
  };
  if(m.html&&"srcdoc" in frame)frame.srcdoc=mailDocument(m.html);
  else{toggle.click();toggle.hidden=true;}
  reader.querySelector("#mailClose").onclick=()=>reader.close();
  reader.onclose=()=>reader.replaceChildren();
  reader.showModal();
}

function errorNotice(status,op){
  if([401,403,404].includes(status))return t("Check access and reopen the project.","请核对权限并重新打开项目。");
  if(status===409)return t("This project changed. Reload before continuing.","项目已更新，请重新加载后继续。");
  if(status===429)return t("Please wait before trying again.","操作频繁，请稍后再试。");
  if(status===410)return t("Expired. Reload and request a new code.","已过期，请重新加载并获取新验证码。");
  if(status===422&&op==="verify")return t("Check the latest code and try again.","请核对最新验证码后重试。");
  return op==="load"?t("Could not load the inbox. Please retry.","收件箱暂时不可用，请重试。"):
    t("Result unconfirmed. Reload to check before trying again.","无法确认结果，请重新加载核对后再试。");
}

export async function bindMailNotifications(host,project,request){
  if(!project){
    host.innerHTML=`<p>${t("Create or open a project to set up emails.","请先创建或打开项目，再设置邮件通知。")}</p>
      ${button("create",t("Create project","创建项目"),"primary")}`;
    return;
  }
  host.innerHTML=`<p id="mailNotice" role="status"></p><p id="mailError" role="alert"></p>
    ${action("Reload",t("Reload settings","重新加载设置"),"border")}
    <div id="mailBody"></div>
    <dialog id="mailReader" aria-labelledby="mailSubject"></dialog>`;
  const get=id=>host.querySelector("#mail"+id);
  const body=get("Body"),notice=get("Notice"),error=get("Error"),reload=get("Reload");
  let state,busy=false,dirty=false,timer;
  const bind=(id,fn)=>{const node=get(id);if(node)node.onclick=fn;};
  function lock(message){
    clearTimeout(timer);
    state=null;
    if(get("Reader").open)get("Reader").close();
    body.replaceChildren();
    notice.textContent="";
    error.textContent=message;
    reload.hidden=false;
  }
  function status(){
    clearTimeout(timer);
    if(!host.isConnected||!state||busy)return;
    if(expired(state.expires)||state.pending&&expired(state.codeExpires))return lock(errorNotice(410));
    const wait=at=>Math.max(0,Math.ceil((at||0)-Date.now()/1000));
    if(state.verified){
      const disabled=state.delivery==="queued";
      get("Sample").disabled=dirty||disabled;
      get("Save").disabled=!dirty;
      get("Unsaved").hidden=!dirty;
    }else{
      const block=wait(state.blockedUntil),delay=Math.max(block,wait(state.resendAt));
      if(get("Verify"))get("Verify").disabled=!!block;
      get("Issue").disabled=!!delay;
      get("Wait").textContent=delay?t("Wait "+delay+"s",delay+" 秒后可重试"):"";
    }
    if(state.expires||state.pending||wait(state.blockedUntil)||wait(state.resendAt))timer=setTimeout(status,1000);
  }
  function paint(next){
    state=next;
    dirty=false;
    body.innerHTML=mailPanel(state,project);
    bind("Issue",()=>send("issue",{lang:locale()}));
    if(get("Verification"))get("Verification").onsubmit=e=>{
      e.preventDefault();
      const code=get("Code").value;
      if(get("Verify").disabled||!/^\d{6}$/.test(code))return;
      get("Code").value="";
      return send("verify",{code});
    };
    bind("Refresh",()=>send("load"));
    bind("Disconnect",()=>{get("Confirm").hidden=false;get("Keep").focus();});
    bind("Keep",()=>{get("Confirm").hidden=true;get("Disconnect").focus();});
    bind("Revoke",()=>{if(!get("Confirm").hidden)return send("disconnect");});
    for(const item of body.querySelectorAll("[data-mail-open]")){
      const message=state.messages[Number(item.dataset.mailOpen)];
      item.onclick=()=>send("load",{},message.id);
    }
    if(!state.verified)return;
    const options=()=>({lang:get("Lang").value,...Object.fromEntries(choices.map(key=>
      [key,get(key[0].toUpperCase()+key.slice(1)).checked]))});
    get("Options").onchange=()=>{
      const fields=options();
      dirty=fields.lang!==(state.lang||locale())||choices.some(k=>fields[k]!==state[k]);
      notice.textContent="";
      status();
    };
    bind("Save",()=>{if(dirty)return send("save",options());});
    bind("Sample",()=>{if(!dirty&&!get("Sample").disabled)return send("sample",{lang:get("Lang").value});});
  }
  async function send(op,params={},openId=null){
    if(busy||!host.isConnected||document.hidden||get("Reader").open)return;
    if(op!=="load"&&!state)return;
    const old=state;
    busy=true;
    clearTimeout(timer);
    reload.hidden=true;
    error.textContent="";
    notice.textContent=op==="sample"||op==="issue"?t("Sending…","正在发送…"):t("Syncing…","正在同步…");
    body.inert=true;
    try{
      const next=await request(op,op==="load"?{}:{version:old.version,...params});
      if(!host.isConnected)return;
      if(!next||!Array.isArray(next.messages)||typeof next.version!=="string")throw Error();
      if(op!=="load"||!dirty||next.version!==old?.version)paint(next);
      notice.textContent=({
        issue:next.delivery==="sent"?t("Check your test inbox.","请查看测试收件箱。"):"",
        verify:t("Verified. Choose what to receive.","邮箱已验证，请选择通知偏好。"),
        save:t("Email preferences saved.","邮件偏好已保存。"),
        disconnect:t("Removed the address and cleared the inbox.","已解绑并清空测试收件箱。")
      })[op]||"";
      body.inert=false;
      if(op==="issue")get("Code")?.focus();
      const message=op==="sample"?next.messages.find(m=>m.kind==="sample"&&!old.messages.some(before=>before.id===m.id)):
        openId&&next.messages.find(m=>m.id===openId);
      if(message&&!document.hidden)openMessage(host,message);
    }catch(e){
      if(!host.isConnected)return;
      const detail=errorNotice(e.status,op);
      if([422,429].includes(e.status)&&op!=="load"){
        try{
          const fresh=await request("load",{});
          if(!host.isConnected)return;
          paint(fresh);
          notice.textContent="";
          error.textContent=detail;
          return;
        }catch{/* On a failed refresh keep the inbox closed. */}
      }
      lock(detail);
    }finally{
      busy=false;
      body.inert=false;
      status();
    }
  }
  reload.onclick=()=>send("load");
  return send("load");
}
