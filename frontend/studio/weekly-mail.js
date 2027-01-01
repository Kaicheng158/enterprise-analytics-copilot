// The server derives the recipient. Settings only submit project preferences.
import {t,esc,button} from "./views.js";
import {glyph} from "./orbit.js";

const locale=()=>t("en","zh");
const action=(id,title,style="link")=>`<button type="button" class="${style}" id="mail${id}">${title}</button>`;
const when=at=>new Date(at*1000).toLocaleString(t("en-AU","zh-CN"),
  {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
const expired=at=>!!at&&at*1000<=Date.now();
const choices=["reports","alerts","reminders","details"];

function schedule(s){
  if(s.schedule==="paused")return t("Weekly schedule paused. Resume it to receive scheduled mail.",
    "每周提醒已暂停，恢复后才会按时发送。");
  if(s.schedule==="manual")return t("Upload reminders only. Choose automatic reports in Weekly reminders for reports and alerts.",
    "当前计划仅提醒上传。若要接收周报和预警，请在每周提醒中改用自动周报。");
  if(s.schedule!=="postgres")return t("Try a sample now. For recurring mail, enable Weekly reminders in Analysis settings.",
    "可以先试收样例。定期收信还需在「分析设置」中启用「每周提醒」。");
  return s.scheduleAlerts?t("Your weekly schedule is active, including risk checks.","每周提醒已启用，包含风险提醒。"):
    t("Your schedule is active. Turn on risk alerts in Weekly reminders for separate warnings.",
      "每周提醒已启用。若要接收风险提醒，还需在计划中勾选风险通知。");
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

function identity(s){
  // Only the original isolated test profile has per-project code challenges.
  if(s.channel===undefined)return binding(s);
  return `<div class="mailIdentity">
    <div class="between wrap"><h3>${s.notificationOnly?t("Verified delivery email","已验证的收件邮箱"):t("Registration email","注册邮箱")}</h3>
      <span class="mailVerified">${glyph("check",15)}${s.channel==="local"?
        t("Verified in preview","预览验证通过"):t("Verified","已验证")}</span>
    </div>
    <strong class="mailAddress">${esc(s.address)}</strong>
    <p>${schedule(s)}</p>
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
  if(s.channel==="brevo"&&s.delivery==="accepted")return `<p class="mailAccepted" role="status">${t(
    "Brevo accepted the email. Check your inbox or spam folder to confirm delivery.",
    "Brevo 已受理，请查看收件箱或垃圾邮件，确认是否收到。")}</p>`;
  const states={
    queued:s.channel==="brevo"?t("Queued. Refresh to check delivery status.","邮件已排队，请刷新查看投递状态。"):t("Queued for delivery. Refresh to check the inbox.","邮件已排队，请刷新收件箱查看。"),
    failed:t("Delivery failed. Check the schedule and try again later.","投递失败，请核对计划后稍后再试。"),
    unknown:t("Delivery is unconfirmed. Check the inbox before trying again.","投递状态待核实，请先检查收件箱，避免重复发送。")
  };
  return Object.hasOwn(states,s.delivery)?`<p class="mailCaution">${states[s.delivery]}</p>`:"";
}

function trial(s){
  if(!s.verified)return "";
  const live=s.channel==="brevo";
  return `<div class="mailTrial">
    <strong>${t("Try a weekly email","试收一封周报")}</strong>
    <small>${s.details?t("Includes synthetic figures.","包含合成经营数据。"):
      t("Notice only. Turn on business figures and save for a detailed report.","当前仅发送通知。开启并保存经营数据摘要后，可试收详细周报。")}</small>
    ${action("Sample",live?t("Review sample delivery","确认样信收件人"):t("Send sample email","发送周报样例"),"border")}
    ${live?`<div id="mailSampleConfirm" hidden>
      <p>${t("Send one sample email via Brevo to ","通过 Brevo 向 ")}<bdi>${esc(s.address)}</bdi>${t("?"," 发送一封样信吗？")}</p>
      <div class="row wrap">${action("CancelSample",t("Cancel","取消"))}
        ${action("SendNow",t("Send one email","发送一封样信"),"primary")}</div>
    </div>`:""}
  </div>`;
}

function inbox(s){
  if(s.channel==="brevo")return `<aside class="mailCard">
    <div class="between wrap">
      <h3>${glyph("mail",18)}${t("Email via Brevo","通过 Brevo 投递")}</h3>
      ${action("Refresh",t("Refresh","刷新"))}
    </div>
    <small>${s.notificationOnly?t("Brevo uses this verified address only for the emails you enable. Your login is unchanged.",
      "Brevo 仅向已验证的收件邮箱发送你开启的邮件，登录账号保持不变。"):t("Brevo sends the emails you enable and save to your registration email. Samples are sent once on request.",
      "保存后，Brevo 会把已开启的通知发到注册邮箱。试收样信仅发送一次。")}</small>
    ${trial(s)}
    ${delivery(s)}
  </aside>`;
  return `<aside class="mailCard">
    <div class="between wrap">
      <h3>${glyph("mail",18)}${t("Test inbox","测试收件箱")}</h3>
      ${action("Refresh",t("Refresh","刷新"))}
    </div>
    <small>${t("Only this project receives mail here. No external email is sent.",
      "这里只接收本项目的测试邮件，不会发到外部邮箱。")}</small>
    ${trial(s)}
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

function removal(s){
  const registered=s.channel!==undefined;
  if(!(registered?s.expires:s.version))return "";
  const confirm=registered?t(
    "Stop emails and reset preferences for this project? Your registration email and weekly schedule stay in place.",
    "停止本项目的邮件并重置偏好？注册邮箱和每周提醒均会保留。")+
    (s.channel==="local"?t(" This also clears the test inbox.","测试收件箱也将清空。"):""):t(
    "Stop project emails and remove this binding, preferences and test inbox? Your weekly schedule will stay in place.",
    "停止此项目的邮件，删除邮箱绑定、偏好和测试邮件？每周提醒会保留。");
  return `<div class="between wrap mailBottom">
    <small>${s.expires?t("Expires by ","最晚到期 ")+when(s.expires)+" · ":""}
      ${document.querySelector?.('meta[name="studio-practice"]')?
        t("Local test inbox only. Settings keep their original expiry.","仅使用本机测试收件箱，设置按原期限保留。"):
        registered?t("This preview clears project settings when it stops.","预览停止时清除项目设置。"):t("Cleared when this preview stops.","预览结束后清除。")}</small>
    ${action("Disconnect",registered?t("Reset notifications","重置通知"):t("Remove address","解除绑定"),"mailDanger")}
  </div>
  <div id="mailConfirm" hidden>
    <p>${confirm}</p>
    <div class="row wrap">${action("Keep",t("Cancel","取消"))}
      ${action("Revoke",registered?t("Stop and reset","确认停止并重置"):t("Remove and delete","确认解绑并删除"),"border mailDanger")}</div>
  </div>`;
}

export function mailPanel(s,project){
  return `<div class="mailScope">${glyph("projects",16)}<b>${esc(project.name)}</b>
      <span>${t("Project only","仅限当前项目")}</span></div>
    <div class="mailLayout">
      <div>${identity(s)}${s.verified?preferences(s):""}</div>
      ${inbox(s)}
    </div>
    ${removal(s)}`;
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
  if(status===410)return t("Expired. Reload notification settings.","已过期，请重新加载通知设置。");
  if(status===422&&op==="verify")return t("Check the latest code and try again.","请核对最新验证码后重试。");
  return op==="load"?t("Could not load notifications. Please retry.","通知设置暂时不可用，请重试。"):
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
  function validate(next){
    if(!next||!Array.isArray(next.messages)||typeof next.version!=="string")throw Error();
    if(next.channel!==undefined){
      if(!["local","brevo"].includes(next.channel)||next.verified!==true||next.pending||
          typeof next.address!=="string"||!next.address.trim()||
          (next.channel==="brevo"&&next.messages.length))throw Error();
    }
    if(state&&(state.channel!==next.channel||state.address!==next.address))throw Error();
  }
  function paint(next){
    state=next;
    dirty=false;
    body.innerHTML=mailPanel(state,project);
    if(!state.channel)bind("Issue",()=>send("issue",{lang:locale()}));
    if(!state.channel&&get("Verification"))get("Verification").onsubmit=e=>{
      e.preventDefault();
      const code=get("Code").value;
      if(get("Verify").disabled||!/^\d{6}$/.test(code))return;
      get("Code").value="";
      return send("verify",{code});
    };
    bind("Refresh",()=>send("load"));
    const live=state.channel==="brevo";
    const confirmSample=show=>{
      if(!live)return;
      get("SampleConfirm").hidden=!show;
      get("Sample").hidden=show;
    };
    bind("Disconnect",()=>{confirmSample(false);get("Confirm").hidden=false;get("Keep").focus();});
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
      confirmSample(false);
      const fields=options();
      dirty=fields.lang!==(state.lang||locale())||choices.some(k=>fields[k]!==state[k]);
      notice.textContent="";
      status();
    };
    bind("Save",()=>{if(dirty)return send("save",options());});
    const sample=()=>send("sample",{lang:get("Lang").value});
    bind("Sample",()=>{
      if(dirty||get("Sample").disabled)return;
      if(!live)return sample();
      if(get("Confirm"))get("Confirm").hidden=true;
      confirmSample(true);
      get("CancelSample").focus();
    });
    if(live){
      confirmSample(false);
      bind("CancelSample",()=>{confirmSample(false);get("Sample").focus();});
      bind("SendNow",()=>{
        if(dirty||get("Sample").disabled||get("SampleConfirm").hidden)return;
        confirmSample(false);
        return sample();
      });
    }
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
      validate(next);
      if(op!=="load"||!dirty||next.version!==old?.version)paint(next);
      notice.textContent=({
        issue:next.delivery==="sent"?t("Check your test inbox.","请查看测试收件箱。"):"",
        verify:t("Verified. Choose what to receive.","邮箱已验证，请选择通知偏好。"),
        save:t("Email preferences saved.","邮件偏好已保存。"),
        disconnect:next.channel?t("Project emails stopped. Your registration email is unchanged.","本项目邮件已停止，注册邮箱保持不变。"):
          t("Removed the address and cleared the inbox.","已解绑并清空测试收件箱。")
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
          validate(fresh);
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
