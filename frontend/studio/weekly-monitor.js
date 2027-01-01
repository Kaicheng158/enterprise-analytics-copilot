// Project-scoped, disposable Studio only. Project email delivery requires separate opt-in.
// The server owns the clock, authorization, source access and notification history.
import {t,esc} from "./views.js";
import {glyph} from "./orbit.js";
import {shift} from "./weekly-review.js";
import {downloadReminder} from "./weekly-reminder.js";

const withMail=()=>document.querySelector?.('meta[name="weekly-mail"]')?.content==="preview";
const zones=["Australia/Melbourne","Asia/Shanghai","UTC"];
const button=(id,label,cls="link",icon="")=>`<button id="wm${id}" class="${cls}" type="button">${icon?glyph(icon,15):""}${label}</button>`;
const postgres=s=>s.mode==="postgres";
const unread=s=>s.messages.filter(m=>!m.read).length;
const badge=n=>n?`<span class="wmCount">${t(n+" unread",n+" 条未读")}</span>`:"";
const timeAt=(at,zone)=>at?new Date(at*1000).toLocaleString(t("en-AU","zh-CN"),
  {timeZone:zone,year:"numeric",month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}):"—";
const details=()=>t("Read-only · PostgreSQL 17 demo sales","只读 · PostgreSQL 17 合成销售库");

const weekdayNames=()=>t(["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],
  ["周一","周二","周三","周四","周五","周六","周日"]);
const zoneLabels=()=>t(["Melbourne","Shanghai","UTC"],["墨尔本","北京时间","UTC"]);
const every=s=>t("Every ","每")+weekdayNames()[s.weekday??0];
const selectable=["reminders","reports","alerts"];

// Capture only consent and the server's optimistic version. Never post a recipient,
// a message, a project name or a spreadsheet with a schedule.
export function emailChoices(mail){
  if(!mail.verified)return `<small>${t("Verify your test mailbox in account notifications to enable email.",
    "如需邮件提醒，请先在账号通知中验证测试邮箱。")}</small>`;
  const local=mail.channel!=="brevo";
  const option=(key,label)=>`<label><input type="checkbox" id="wmMail-${key}" ${mail[key]?"checked":""}>${label}</label>`;
  const verify=local&&/^[0-9a-f]{32}$/.test(mail.ownerChallenge||"")?`<div id="wmOwnerReceipt">
    <label for="wmReceiptCode">${t("Verification code from your sample email","周报样信中的验证码")}</label>
    <div class="row wrap">
      <input id="wmReceiptCode" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="000000">
      <button type="button" id="wmConfirmOwner" class="border">${t("Verify delivery email","验证收件邮箱")}</button>
    </div>
    <small id="wmReceiptHint" role="status">${t("Valid for 10 minutes. Your login stays the same. This does not subscribe you.",
      "10 分钟内有效。验证只确认收件邮箱，不修改登录账号，也不会自动订阅。")}</small>
  </div>`:"";
  return `${verify}<div class="wmMailHead">${glyph("mail",16)}<b>${t("Email","邮件通知")}</b>
      <small>${local?t("Test inbox only · No external delivery","仅测试收件箱，不外发"):esc(mail.address)+" · Brevo"}</small></div>
    <div class="wmMailChoices">
      ${option("reminders",t("Email me when data needs updating","用邮件提醒我更新数据"))}
      <div id="wmReportMail" hidden>${option("reports",t("Weekly report","每周报告"))}
        <span id="wmAlertMail" hidden>${option("alerts",t("Risk alerts","风险变化"))}</span>
      </div>
    </div>
    <small id="wmMailDetail" hidden>${mail.details?t("Reports include amounts and product names.","报告将包含金额和商品名。"):
      t("Emails contain a brief notice only.","邮件仅包含简短通知。")}</small>`;
}

export function emailChange(mail,get){
  if(!mail?.verified)return {};
  const chosen=Object.fromEntries(selectable.map(key=>{
    const field=get("Mail-"+key);
    // Hidden choices never grant a new email subscription.
    return [key,field.closest?.("[hidden]")?mail[key]:field.checked];
  }));
  if(selectable.every(key=>chosen[key]===mail[key]))return {};
  return {mail:{version:mail.version,lang:mail.lang||t("en","zh"),...chosen,details:mail.details}};
}

function sourceTerms(){
  return `<div class="wmTerms">
    <b>${glyph("library",16)} ${details()}</b>
    <p>${t("Read the last two complete Monday–Sunday weeks on schedule or when you choose Run now.",
      "按计划或点击「立即运行」时，读取最近两个完整周（周一至周日）。")}</p>
    <small>${t("Business date, product, units shipped, discounted sales before refunds, settled refunds, net variable cost and currency (AUD).",
      "读取经营日期、商品、发货件数、退款前折后销售额、已结算退款、净变动成本及币种（AUD）。")}</small>
  </div>`;
}

export function monitorForm(s){
  const pg=postgres(s),existing=s.status!=="off";
  const channel=(key,value,title,note)=>`<label>
    <input type="radio" name="source" id="wm${key}" value="${value}" ${s.mode===value?"checked":""} required>
    <span><strong>${title}</strong><small>${note}</small></span></label>`;
  return `<form id="wmSettings" autocomplete="off">
    ${existing?`<div class="wmLive between wrap">
      <small>${s.status==="paused"?t("Paused","已暂停"):s.nextAt?t("Next reminder · ","下次提醒 · ")+timeAt(s.nextAt,s.zone):
        t("No further runs before expiry","到期前没有下一次提醒")}</small>
      ${s.status==="paused"?button("Resume",t("Resume","恢复提醒")):button("Pause",t("Pause","暂停提醒"))}
    </div>`:""}
    <div class="wmWhen">
      <label>${t("Repeat weekly","每周")}<select id="wmDay" required>${weekdayNames().map((day,i)=>
        `<option value="${i}" ${(s.weekday??0)===i?"selected":""}>${day}</option>`).join("")}</select></label>
      <label>${t("Time","提醒时间")}<input type="time" id="wmTime" value="${esc(s.time)}" required step="60"></label>
      <label>${t("Time zone","时区")}<select id="wmZone" required>${zones.map((z,i)=>
        `<option value="${z}" ${z===s.zone?"selected":""}>${zoneLabels()[i]}</option>`).join("")}</select></label>
    </div>
    <fieldset class="wmOptions">
      <legend>${t("Weekly task","提醒内容")}</legend>
      ${channel("Manual","manual",t("Review my data","提醒我复核数据"),
        t("Update my spreadsheet in Studio.","由我更新表格，再查看分析。"))}
      ${channel("Postgres","postgres",t("Automatic report","自动生成周报"),
        t("Demo database only.","仅使用演示数据库。"))}
    </fieldset>
    <div id="wmSource" ${pg?"":"hidden"}>
      ${sourceTerms()}
      <label class="wkConsent"><input type="checkbox" id="wmAlerts" ${s.alerts?"checked":""}>
        ${t("Notify me when a new risk appears or clears.","发现新风险或风险解除时通知我。")}</label>
    </div>
    ${withMail()?`<div id="wmEmail" aria-live="polite">${t("Checking email preferences…","正在读取邮件偏好…")}</div>`:""}
    <div class="wmCalendar">
      ${button("Download",t("Download calendar reminder","下载日历提醒"),"link","download")}
      <small id="wmDownloaded" role="status">${t("Uses the time above. Import once, then edit in your calendar.",
        "使用上方时间，导入后在日历里修改或取消。")}</small>
    </div>
    ${existing?`<p class="wkCaution" id="wmSwitch" hidden>${t(
      "Changing the source or time zone starts a new series and deletes existing automatic reports, decisions and inbox messages. Upload reminders stop database access.",
      "切换数据来源或时区会重置计划，删除已有自动周报、决策和站内消息。改用上传提醒后将停止读取数据库。")}</p>`:""}
    <p>${document.querySelector?.('meta[name="studio-practice"]')?
      t("Saved locally for up to 28 days. Keep Studio running for automatic checks.",
        "本机最多保存 28 天，自动检查需要工作台服务持续运行。"):
      withMail()?t("The schedule and results last up to 28 days or until this preview stops.",
      "计划与结果最多保留 28 天，预览停止后清除。"):t("Studio inbox only. The schedule and results last up to 28 days or until this preview stops.",
      "仅发送站内消息。计划与结果最多保留 28 天，预览停止后清除。")}</p>
    <div class="between wrap">
      <label class="wkConsent"><input type="checkbox" id="wmConfirm" required>
        <span id="wmTerms"></span></label>
      <div class="row wrap">
        ${existing?button("Cancel",t("Undo edits","撤销修改")):""}
        <button type="submit" id="wmSave" class="primary">${s.status==="active"?t("Save changes","保存修改"):t("Enable reminders","启用提醒")}</button>
      </div>
    </div>
  </form>`;
}

// Exact deltas, even where revenue in minor units exceeds Number precision.
function metric(key,label,r){
  const money=key!=="units";
  const parse=x=>BigInt(money?x.replace(".",""):x);
  const change=parse(r.current[key])-parse(r.prior[key]);
  const signed=change<0n?"−":change>0n?"+":"";
  const magnitude=String(change<0n?-change:change).padStart(money?3:1,"0");
  const delta=signed+(money?magnitude.slice(0,-2)+"."+magnitude.slice(-2):magnitude);
  return `<div><small>${label}${money?" · "+esc(r.currency):""}</small>
    <strong>${esc(r.current[key])}</strong><span>${t("Prior","上周")} ${esc(r.prior[key])} · ${delta}</span></div>`;
}

const factors={
  unknown:["Unknown","暂不清楚"],promotion:["Promotion","促销"],price:["Price change","价格调整"],
  supply:["Stock availability","供货变化"],returns:["Refunds","退款"]
};
const reviewStatus={
  pending:["Awaiting next week","等待下一周"],observed:["Observed change","观察到的变化"],
  insufficient:["Incomplete week · retry after the source updates","本周数据不足，更新后请重试"],
  missed:["Review week missed · no comparison","复盘周已错过，停止比较"],
  changed:["Figures revised · comparison withdrawn","数据已修订，暂停比较"]
};

function trackOption(r,f,i,state){
  if(!state||!state.enabled||issue(state)||state.mode!=="postgres")return "";
  if(state.actions?.some(x=>x.product===f.product&&x.end===r.end)){
    return `<small>${t("Added to decision review below","已加入下方决策复盘")}</small>`;
  }
  if(!state.nextAt)return `<small>${t("Schedule expires before another review.","计划将在下次复盘前到期。")}</small>`;
  return `<details><summary>${t("Next review","下次复盘")} · ${esc(shift(r.end,8+(state.weekday??0)))}</summary>
    <p>${t("Save this plan and its baseline until the schedule expires. Compare the next week’s units and contribution in Studio only. Execution is recorded separately.",
      "保存核查计划和基准至计划到期。下周仅在站内对比销量和贡献额，实际执行需另行登记。")}</p>
    ${button("Track"+i,t("Save and track","保存并追踪"),"border")}
  </details>`;
}

function reviewList(s){
  if(!s.actions?.length)return "";
  const latest=s.reports[0];
  const cards=s.actions.map((x,i)=>{
    const done=x.execution,observed=x.status==="observed"&&x.observed&&x.delta!=null;
    const editable=s.enabled&&!issue(s)&&!done&&x.status==="pending"&&latest?.end===x.end;
    const plan=x.baseline.kind==="risk"?t("Check refunds and costs","核对退款与成本"):t("Check stock and demand","核对库存与需求");
    return `<article class="wmTask">
      <div class="between wrap"><b>${esc(x.product)} · ${plan}</b>
        <strong>${t(...reviewStatus[x.status])}</strong></div>
      <small>${t("Baseline week ended","基准周截至")} ${esc(x.end)} · ${t("Review week ended","复盘周截至")} ${esc(x.reviewEnd)} · ${esc(s.zone)}</small>
      <p>${t("Contribution","贡献额")} ${esc(x.currency)} ${esc(x.baseline.contribution)}${observed?
        " → "+esc(x.observed.contribution)+" ("+esc(x.delta)+")":""} · ${t("Units","销量")} ${esc(x.baseline.units)}${observed?" → "+esc(x.observed.units):""}</p>
      <p>${done?t("Reported complete","自报已执行")+" · "+timeAt(done.at,s.zone)+" · "+t("Other factor","其他影响")+" · "+t(...factors[done.factor]):
        t("Plan saved · no execution recorded","已保存计划，尚未登记执行")}</p>
      ${editable?`<details><summary>${t("Record execution","登记执行")}</summary>
        <label>${t("Another possible influence","可能同时存在的其他影响")}
          <select id="wmFactor${i}">${Object.entries(factors).map(([k,v])=>`<option value="${k}">${t(...v)}</option>`).join("")}</select>
        </label>
        ${button("Execute"+i,t("I completed this check","我已完成这项核查"),"border")}
      </details>`:""}
      <details><summary>${t("Remove tracking","移除追踪")}</summary>
        <p>${t("Remove this plan, execution and review. The weekly report stays.","删除这项计划、执行与复盘记录，保留原周报。")}</p>
        ${button("Forget"+i,t("Confirm removal","确认移除"),"border wmDanger")}
      </details>
    </article>`;
  });
  return `<section id="wmActions" tabindex="-1">
    <h3>${t("Decision review","决策复盘")} · ${s.actions.length}</h3>
    <small>${t("Changes alone do not establish cause. Check pricing, promotions and supply.",
      "前后变化不能证明行动效果，请同时核对定价、促销和供货。")}</small>
    ${cards.slice(0,3).join("")}
    ${cards.length>3?`<details><summary>${t("Older decisions","更早的决策")}</summary>${cards.slice(3).join("")}</details>`:""}
  </section>`;
}

export function monitorReport(r,state=null){
  const finding=(f,i)=>{
    const risk=f.kind==="risk";
    return `<article class="wkFinding ${risk?"wkRisk":"wkOpportunity"}">
      <div class="between wrap"><b>${t(risk?"Risk":"Opportunity",risk?"风险":"机会")} · ${esc(f.product)}</b>
        <strong>${risk?t("Loss","亏损"):t("Contribution gain","贡献额增加")} ${esc(r.currency)} ${esc(f.impact)}</strong></div>
      <p>${t("Units","销量")} ${esc(f.units)} · ${t("Contribution","贡献额")} ${esc(f.contribution)} · ${risk?
        t("Check refunds and unit costs before reordering.","补货前先核对退款和单位成本。"):
        t("Check stock and demand before expanding.","增加备货前先核对库存和需求。")}</p>
      ${trackOption(r,f,i,state)}
    </article>`;
  };
  return `<div class="wmComparison">
    <small>${t("Latest week","本期")} ${esc(shift(r.end,-6))} – ${esc(r.end)} · ${t("Prior","上期")} ${esc(r.start)} – ${esc(shift(r.end,-7))}</small>
    <div class="wkNumbers">
      ${metric("contribution",t("Contribution","贡献额"),r)}
      ${metric("sales",t("Sales before refunds","退款前销售额"),r)}
      ${metric("units",t("Units shipped","发货件数"),r)}
    </div>
    ${r.findings.length?r.findings.map(finding).join(""):`<p>${t("No matching risks or opportunities.","未发现符合条件的风险或机会。")}</p>`}
    <details><summary>${t("How this was calculated","查看计算口径")} · ${esc(r.rule)}</summary>
      <p>${t("Contribution = sales − settled refunds − net variable costs. Fixed costs are excluded.",
        "贡献额 = 销售额 − 已结算退款 − 净变动成本。未扣除固定成本。")}</p>
      <p>${t("Risk flags the top two sellers including ties with at least 100 units and a loss of AUD 100 or more.",
        "风险筛查销量前两名（含并列）中销量至少 100 件且亏损至少 100 澳元的商品。")}</p>
      <p>${t("Opportunity requires positive contribution both weeks, positive prior units, at least 20% more units and a contribution gain of AUD 100 or more.",
        "机会要求两周贡献额均为正、上周有销量、销量增长至少 20% 且贡献额增加至少 100 澳元。")}</p>
    </details>
  </div>`;
}

const notices={
  review:["A decision is due for review. Check the results and any missing data.","决策复盘已到期，请查看结果并核对缺失数据。"],
  reminder:["Time to upload your latest spreadsheet","请上传最新经营数据"],
  report:["Your weekly report is ready","经营周报已生成"],
  risk:["New risk detected. Review the flagged products.","发现新风险，请核对相关商品。"],
  recovered:["A previously flagged risk has cleared.","此前提示的风险已解除。"],
  stale:["Source data is late. Retry after the source updates.","数据尚未更新，请等数据到齐后重试。"],
  incomplete:["Incomplete data. Check coverage and retry.","数据不完整，请补齐后重试。"],
  unavailable:["The source is unavailable. Check access and retry.","数据源不可用，请核对访问权限后重试。"]
};
const issue=s=>["stale","incomplete","unavailable"].includes(s.lastIssue);
const notice=m=>Object.hasOwn(notices,m.kind)?t(...notices[m.kind]):t("Check your schedule.","请核对周检计划。");
function inbox(s){
  if(!s.messages.length)return "";
  return `<section id="wmInbox"><div class="between wrap">
      <h3>${t("Studio inbox","站内消息")} ${badge(unread(s))}</h3>
      ${unread(s)?button("Read",t("Mark all as read","全部标为已读"),"link","check"):""}
    </div>
    <ul>${s.messages.map(m=>`<li class="${m.read?"":"wmUnread"}">
      <span>${notice(m)}</span><small>${t("Week ending","截至")} ${esc(m.end)} · ${timeAt(m.at,s.zone)}</small>
    </li>`).join("")}</ul>
  </section>`;
}

export function monitorOverview(s){
  const pg=postgres(s),paused=s.status==="paused",r=s.reports[0];
  const failed=issue(s);
  return `<div class="between wrap wmControl">
    <div><b>${pg?details():t("Upload reminder","上传提醒")}</b>
      <small>${every(s)} ${esc(s.time)} · ${esc(s.zone)}${pg&&s.alerts?t(" · Risk alerts on"," · 已开启风险提醒"):""}</small></div>
    <div class="row wrap">
      ${button("Edit",t("Edit","编辑"),"link","edit")}
      ${paused?button("Resume",t("Resume","恢复"),"primary"):button("Pause",t("Pause","暂停"),"border")}
      ${paused?"":button("Run",pg?t(failed?"Retry":"Run now",failed?"重新运行":"立即运行"):t("Remind me now","立即提醒"),"primary")}
    </div></div>
    ${failed?`<p class="wkCaution">${notice({kind:s.lastIssue})} ${r?t("Last successful report below.","以下为最近一次成功生成的周报。"):""}</p>`:""}
    ${r?`<section id="wmReport">
      <div class="between wrap"><h3>${t("Weekly report","经营周报")}</h3>
        <small>${t("Generated","生成于")} ${timeAt(r.at,s.zone)}</small></div>
      ${monitorReport(r,s)}
      ${s.reports.slice(1).map((older,i)=>`<details id="wmOlder${i}">
        <summary>${t("Earlier report","历史周报")} · ${esc(older.end)} · ${timeAt(older.at,s.zone)}</summary>
        ${monitorReport(older)}</details>`).join("")}
    </section>`:""}
    ${reviewList(s)}
    ${inbox(s)}
    <div class="between wrap wmFooter">
      <small>${pg?t("Last successful read ","上次成功读取 ")+timeAt(s.lastRead,s.zone)+" · ":""}
        ${t("Expires by ","最晚到期 ")}${timeAt(s.expires,s.zone)}</small>
      ${button("Disconnect",t("Remove schedule","移除计划"),"wmDanger")}
    </div>
    <div id="wmConfirmRevoke" hidden>
      <p>${t("Remove this schedule, revoke its access and permanently delete its automatic reports, tracked decisions and inbox messages?",
        "移除本计划、撤销其读取授权并永久删除自动周报、追踪决策和站内消息？")}</p>
      ${button("Keep",t("Keep schedule","保留计划"))}
      ${button("Revoke",t("Remove and delete","确认移除并删除"),"border wmDanger")}
    </div>`;
}

function summary(s){
  const active=s?.status==="active",paused=s?.status==="paused";
  const sub=active?s.nextAt?t("Next ","下次 ")+timeAt(s.nextAt,s.zone)+" · "+s.zone:
    t("No further runs before expiry","到期前没有下一次提醒") :
    paused?t("Paused","已暂停"):t("Set up reminders or reports","设置站内提醒或自动周报");
  return `<span class="wmClock">${glyph("history",18)}</span><span class="wmCaption${active||paused?" wmConfigured":""}">
    <strong>${t("Weekly reminders & reports","每周提醒与周报")}</strong>${s?badge(unread(s)):""}<span>${esc(sub)}</span>
  </span>${glyph("down",16)}`;
}

const actions={
  track:["Plan saved. Record execution only after completing the check.","计划已保存，完成核查后再登记执行。"],
  execute:["Execution recorded. Check back after the review week closes.","已记录执行，复盘周结束后可查看变化。"],
  forget:["Tracking removed. The report is unchanged.","追踪已移除，原周报保留。"],
  save:["Schedule enabled.","计划已启用。"],
  read:["Inbox marked as read.","站内消息已读。"],
  pause:["Paused. No further scheduled reads or reminders.","已暂停定时读取和提醒。"],
  resume:["Schedule resumed.","计划已恢复。"],
  disconnect:["Removed schedule, reports and inbox messages.","已移除计划及其自动周报和站内消息。"]
};

export function mountMonitor(root,request,active,onUnread,editInDialog=null){
  const get=id=>root.querySelector("#wm"+id);
  let state,controller,writing=false,dirty=false,stale=false,disposed=false,timer;
  let configuring=false,mailTask;
  const live=()=>!disposed&&root.isConnected&&active();
  root.innerHTML=`<button type="button" id="wmToggle" aria-controls="wmPanel" aria-expanded="false">${summary()}</button>
    <div id="wmPanel" hidden>
      <p id="wmNotice" role="status"></p><p id="wmError" role="alert"></p>
      ${button("Reload",t("Reload schedule","重新载入计划"),"border")}
      <div id="wmBody"></div>
    </div>`;
  const toggle=get("Toggle"),panel=get("Panel"),body=get("Body"),reload=get("Reload");
  const notice=get("Notice"),error=get("Error");
  reload.hidden=true;
  function alert(message,refresh=true){
    notice.textContent="";
    error.textContent=message;
    reload.hidden=!refresh;
    reload.textContent=dirty?t("Discard edits and reload","放弃修改并重新载入"):t("Reload schedule","重新载入计划");
  }
  function forget(){
    mailTask?.abort();clearTimeout(timer);state=null;dirty=stale=false;
    body.replaceChildren();toggle.innerHTML=summary();onUnread(0);
  }
  function expiry(){
    clearTimeout(timer);
    if(!state?.expires)return;
    const remaining=state.expires*1000-Date.now();
    if(remaining>0)timer=setTimeout(expiry,Math.min(remaining,86400000));
    else{
      controller?.abort();
      forget();alert(t("This preview schedule expired. Reload to start again.","计划已到期，请重新载入后再设置。"));
    }
  }
  function bind(id,fn){const node=get(id);if(node)node.onclick=fn;}
  function form(){
    notice.textContent="";
    dirty=false;
    let mail,loadingMail=withMail();
    body.innerHTML=monitorForm(state);
    const settings=get("Settings"),confirm=get("Confirm"),database=get("Postgres");
    const update=()=>{
      const pg=database.checked;
      get("Source").hidden=!pg;
      if(mail?.verified){
        if(!pg)get("Mail-reports").checked=mail.reports;
        if(!pg||!get("Alerts").checked)get("Mail-alerts").checked=mail.alerts;
        get("ReportMail").hidden=!pg;
        get("AlertMail").hidden=!pg||!get("Alerts").checked;
        get("MailDetail").hidden=!pg||!(get("Mail-reports").checked||get("Alerts").checked&&get("Mail-alerts").checked);
      }
      const reset=state.status!=="off"&&(pg!==postgres(state)||get("Zone").value!==state.zone);
      if(get("Switch"))get("Switch").hidden=!reset;
      get("Terms").textContent=reset?t("I agree to reset this series and enable the selected schedule.","同意删除原有周报和消息，并按上述范围启用新计划。"):pg?t("I authorize these read-only checks and saved summaries.","我同意按上述范围只读查询并保存周报。"):
        mail?.verified&&get("Mail-reminders").checked?
          t("Enable inbox and email reminders.","同意接收站内和邮件提醒。"):
          t("Enable reminders in this project.","同意接收本项目的站内提醒。");
    };
    const plan=()=>({weekday:Number(get("Day").value),time:get("Time").value,zone:get("Zone").value});
    const calendarHint=get("Downloaded").textContent;
    bind("Download",()=>{
      if(!live()||panel.hidden||root.closest("[hidden]")||!get("Time").reportValidity())return;
      try{
        downloadReminder(plan());
        if(state.status==="off"&&!database.checked&&!confirm.checked&&!emailChange(mail,get).mail){
          // A calendar-only visit needs no separate Studio subscription.
          settings.removeAttribute("data-dirty");
        }
        get("Downloaded").textContent=t("Open the file in your calendar. Changes there stay separate from Studio.",
          "打开下载的文件添加提醒。之后请在日历里单独修改或取消。");
      }catch{
        get("Downloaded").textContent=t("Check the time and try again.","请核对提醒时间后再试。");
      }
    });
    async function loadMail(receipt=null){
      const task=mailTask=new AbortController();
      const current=()=>live()&&!task.signal.aborted&&get("Settings")===settings;
      confirm.disabled=true;
      get("Save").disabled=true;
      try{
        const data=await request(receipt?"/weekly-mail/confirm-owner":"/weekly-mail/load",{
          method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify(receipt||{}),signal:task.signal,cache:"no-store",redirect:"error"});
        if(!current())return;
        if(!data||typeof data.verified!=="boolean"||data.verified&&(
          ![undefined,"local","brevo"].includes(data.channel)||typeof data.address!=="string"||!data.address.trim()||
          !data.version||![...selectable,"details"].every(k=>typeof data[k]==="boolean")))throw Error();
        get("Email").innerHTML=emailChoices(data);
        if(get("ConfirmOwner")){
          const input=get("ReceiptCode"),verify=get("ConfirmOwner");
          input.oninput=e=>e.stopPropagation();
          verify.onclick=()=>{
            if(!current()||loadingMail)return;
            const code=input.value.trim();
            if(!/^[0-9]{6}$/.test(code)){
              get("ReceiptHint").textContent=t("Enter the six digits from the sample email.","请输入样信里的 6 位数字。");
              input.focus();return;
            }
            input.value="";
            verify.disabled=loadingMail=true;
            confirm.checked=false;
            loadMail({challenge:data.ownerChallenge,code});
          };
          input.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();verify.click();}};
        }
        const {verified,version,lang,reminders,alerts,reports,details}=data;
        mail={verified,version,lang,reminders,alerts,reports,details};
        loadingMail=false;
        confirm.disabled=get("Save").disabled=false;
        update();
      }catch{
        if(!current())return;
        if(receipt&&get("ReceiptHint")){
          get("ReceiptHint").textContent=t("Check the code and its expiry. Reload to check before trying again.",
            "请核对验证码和有效期。如已提交过，重新载入查看结果。");
          get("ConfirmOwner").disabled=loadingMail=false;
          reload.hidden=false;
          return;
        }
        get("Email").textContent=t("Email settings unavailable. Reload before saving.","邮件偏好暂时无法核对，请重新载入后再保存。");
        reload.hidden=false;
      }
    }
    update();
    if(loadingMail)loadMail();
    for(const op of ["Pause","Resume"])bind(op,()=>{if(!dirty)send(op.toLowerCase());});
    settings.oninput=e=>{
      dirty=true;
      settings.toggleAttribute?.("data-dirty",true);
      if([get("Day"),get("Time"),get("Zone")].includes(e.target))get("Downloaded").textContent=calendarHint;
      for(const op of ["Pause","Resume"])if(get(op))get(op).disabled=true;
      if(e.target!==confirm)confirm.checked=false;
      update();
    };
    settings.onsubmit=e=>{
      e.preventDefault();
      if(!loadingMail&&confirm.checked&&settings.reportValidity()){
        send("save",{mode:database.checked?"postgres":"manual",alerts:database.checked&&get("Alerts").checked,
          ...plan(),...emailChange(mail,get),confirmed:true});
      }
    };
    bind("Cancel",()=>{if(stale)reload.click();else show();});
  }
  function show(){
    mailTask?.abort();
    dirty=stale=false;alert("",false);
    if(configuring)return form();
    if(state.status==="off"){
      if(!editInDialog)return form();
      panel.hidden=true;
      toggle.setAttribute("aria-expanded","false");
      body.replaceChildren();
      return;
    }
    body.innerHTML=monitorOverview(state);
    for(const op of ["Run","Pause","Resume","Read"])bind(op,()=>send(op.toLowerCase()));
    const current=state.reports[0];
    current?.findings.forEach(({product},i)=>bind("Track"+i,()=>
      send("track",{product,end:current.end,confirmed:true})));
    state.actions?.forEach(({product,end},i)=>{
      bind("Execute"+i,()=>send("execute",{product,end,confirmed:true,factor:get("Factor"+i).value}));
      bind("Forget"+i,()=>send("forget",{product,end,confirmed:true}));
    });
    bind("Edit",editInDialog||(()=>{form();get("Day").focus();}));
    const confirm=get("ConfirmRevoke");
    bind("Disconnect",()=>{
      confirm.hidden=false;
      get("Keep").focus();
    });
    bind("Keep",()=>{confirm.hidden=true;get("Disconnect").focus();});
    bind("Revoke",()=>{if(!confirm.hidden)send("disconnect");});
  }
  function conflict(){
    stale=true;
    if(get("Confirm"))get("Confirm").checked=false;
    alert(t("The schedule changed. Reload before making another change.","计划已经更新，请重新载入再操作。"));
  }
  async function send(op,values={},force=false){
    const load=op==="load";
    if(!live()||writing)return;
    if(!load){
      if(panel.hidden||root.closest("[hidden]")||document.hidden||!state)return;
      if(stale)return conflict();
      if(state.expires&&state.expires*1000<=Date.now())return expiry();
    }
    if(controller){
      if(load&&!force)return;
      controller.abort();
    }
    const task=controller=new AbortController();
    const old=state;
    writing=!load||force;
    root.toggleAttribute?.("data-saving",!load);
    const controls=writing?body.querySelectorAll("input,select,button"):[];
    for(const control of controls)control.disabled=true;
    if(writing||!old){
      alert("",false);
      notice.textContent=op==="run"?t("Running…","正在执行…"):t("Syncing schedule…","正在同步计划…");
    }
    try{
      const data=load?{}:{version:old.version,...values};
      const next=await request("/weekly-monitor/"+op,{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify(data),signal:task.signal,cache:"no-store",redirect:"error"});
      if(!live()||task.signal.aborted)return;
      if(!next||!["active","paused","off"].includes(next.status)||typeof next.version!=="string"||
        (next.weekday!==undefined&&(!Number.isInteger(next.weekday)||next.weekday<0||next.weekday>6))||
        !zones.includes(next.zone)||!Array.isArray(next.messages)||!Array.isArray(next.reports))throw Error();
      if(load&&!force&&old&&next.version===old.version){
        if(stale&&!dirty){stale=false;alert("",false);}
        return;
      }
      if(load&&!force&&old&&next.version!==old.version&&dirty&&next.status!=="off"){
        onUnread(unread(next));
        return conflict();
      }
      state=next;
      show();toggle.innerHTML=summary(state);onUnread(unread(state));expiry();
      if(op==="track"||op==="execute")get("Actions")?.focus();
      if(op==="run"){
        const failed=issue(next);
        notice.textContent=failed?"":next.version===old.version?t("Already up to date.","已是最新。"):
          postgres(next)?t("Checked the latest complete week.","已核对最近完整周。"):t("Reminder sent to this inbox.","已发送站内提醒。");
      }else if(!load)notice.textContent=t(...actions[op]);
    }catch(e){
      if(!live()||task.signal.aborted)return;
      if([401,403,404,410].includes(e.status)){
        forget();
        alert(e.status===410?t("Schedule expired. Reload before setting up a new one.","计划已过期，请重新载入后再设置。"):
          t("Reopen the project and check access.","请重新打开项目并核对访问权限。"));
      }else if(e.status===409&&["track","execute","forget"].includes(op)){
        stale=true;
        alert(t("Check the latest report and refresh. A new decision needs a full review week before expiry.",
          "请刷新并核对最新周报。新增追踪需要在授权到期前留足一个完整复盘周。"));
      }else if(e.status===409)conflict();
      else{
        if(!load||old)stale=true;
        alert(load?t("Could not refresh the schedule. Reload to check its current state.","计划同步失败，请重新载入以核对状态。"):
          t("Change unconfirmed. Reload before retrying.","未能确认操作结果，请重新载入核对后再试。"));
      }
    }finally{
      if(controller===task){
        controller=null;writing=false;root.toggleAttribute?.("data-saving",false);
        for(const control of controls)control.disabled=false;
      }
    }
  }
  const refresh=()=>send("load");
  reload.onclick=()=>send("load",{},true);
  function open(){
    if(!live())return;
    panel.hidden=false;toggle.setAttribute("aria-expanded","true");
    root.scrollIntoView({block:"nearest"});
    if(!state)refresh();
  }
  toggle.onclick=()=>{
    if(panel.hidden)return open();
    panel.hidden=true;toggle.setAttribute("aria-expanded","false");
    if(!state||state.status==="off")root.closest("#weekly")?.querySelector?.("#wkSettings")?.focus();
  };
  // One live controller per project. Move its form into the dialog so the
  // background refresh cannot race a second copy or reset unsaved choices.
  function attach(host){
    const parent=root.parentNode,anchor=root.nextSibling,wasOpen=!panel.hidden;
    configuring=true;
    host.append(root);toggle.hidden=true;panel.hidden=false;
    if(state&&!writing)show();
    refresh();
    return ()=>{
      mailTask?.abort();
      configuring=false;
      if(disposed)return;
      parent.insertBefore(root,anchor?.parentNode===parent?anchor:null);
      toggle.hidden=false;
      panel.hidden=!wasOpen;
      toggle.setAttribute("aria-expanded",String(wasOpen));
      if(state)show();
      if(!state&&!writing)refresh();
    };
  }
  return {refresh,open,attach,dispose(){
    disposed=true;mailTask?.abort();controller?.abort();clearTimeout(timer);root.replaceChildren();state=null;
  }};
}
