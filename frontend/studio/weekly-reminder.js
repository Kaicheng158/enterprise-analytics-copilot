// A recurring local-calendar event, independent of projects, data and accounts.
import {t} from "./views.js";
import {glyph} from "./orbit.js";

const pad=n=>String(n).padStart(2,"0");

function firstMonday(time,now){
  if(typeof time!=="string"||!/^([01]\d|2[0-3]):[0-5]\d$/.test(time))throw new RangeError("Invalid time");
  const [hour,minute]=time.split(":").map(Number);
  const start=new Date(now.getFullYear(),now.getMonth(),now.getDate()+(8-now.getDay())%7,hour,minute);
  if(start<=now)start.setDate(start.getDate()+7);
  return start;
}

export function reminderCalendar(time,now=new Date()){
  // Floating local DTSTART keeps the wall time across daylight-saving changes.
  // Only the generation timestamp is UTC. Never include workbook or session data.
  const date=firstMonday(time,now);
  const day=date.getFullYear()+pad(date.getMonth()+1)+pad(date.getDate());
  const hhmm=time.replace(":","");
  const stamp=now.toISOString().slice(0,19).replace(/[-:]/g,"")+"Z";
  const title=t("Weekly business check","每周经营检查");
  const note=t("Upload the latest sales data to Studio for a weekly check.",
    "请在工作台上传最新销售数据，完成经营周检。");
  return [
    "BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Analytics Copilot//Weekly check//EN",
    "BEGIN:VEVENT","UID:analytics-copilot-weekly-mo-"+hhmm+"@studio.invalid",
    "DTSTAMP:"+stamp,"DTSTART:"+day+"T"+hhmm+"00","DURATION:PT10M",
    "RRULE:FREQ=WEEKLY;BYDAY=MO","CLASS:PRIVATE","TRANSP:TRANSPARENT",
    "SUMMARY:"+title,"DESCRIPTION:"+note,
    "BEGIN:VALARM","ACTION:DISPLAY","TRIGGER:PT0S","DESCRIPTION:"+note,"END:VALARM",
    "END:VEVENT","END:VCALENDAR",""
  ].join("\r\n");
}

export function mountReminder(root){
  root.innerHTML=`<summary>
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
      <rect x="2.5" y="4" width="15" height="13.5" rx="2.5"/><path d="M6 2v4m8-4v4M3 8.5h14m-11 4.4 2.3 2.3 4.2-4.2"/>
    </svg>${t("Add a calendar reminder","添加到个人日历")}${glyph("down",15)}
  </summary>
  <small>${t("Optional for uploads. Import once and enable calendar alerts. This is separate from your Studio schedule.",
    "手动上传时可用。将文件导入日历并开启通知。此提醒与工作台的周一计划各自独立。")}</small>
  <div class="wkSchedule">
    <label>${t("Every Monday","每周一")} <input id="wkReminderTime" type="time" value="09:00" required step="60"></label>
    <small id="wkReminderNext"></small>
    <button type="button" class="border" id="wkCalendarDownload">${glyph("download",15)}${t("Download .ics","下载日历提醒 .ics")}</button>
  </div>
  <small id="wkReminderStatus" role="status"></small>`;
  const time=root.querySelector("#wkReminderTime"),next=root.querySelector("#wkReminderNext");
  const status=root.querySelector("#wkReminderStatus");
  function preview(){
    status.textContent="";
    if(!time.value||!time.validity.valid){next.textContent="";return;}
    const date=firstMonday(time.value,new Date()).toLocaleDateString(t("en-AU","zh-CN"),{day:"numeric",month:"short",year:"numeric"});
    next.textContent=t("Local time · Starts "+date,"当地时间 · "+date+" 起");
  }
  root.ontoggle=()=>{if(root.open)preview();};
  time.oninput=preview;
  root.querySelector("#wkCalendarDownload").onclick=()=>{
    if(!root.open||!time.reportValidity())return;
    preview();
    const file=new Blob([reminderCalendar(time.value)],{type:"text/calendar;charset=utf-8"});
    const link=document.createElement("a");
    link.download="weekly-check.ics";
    link.href=URL.createObjectURL(file);
    try{
      link.click();
      status.textContent=t("Open the downloaded file to add the reminder. Edit or cancel it in your calendar.",
        "打开下载的文件，在日历中添加提醒。之后可在日历里修改或取消。");
    }finally{setTimeout(()=>URL.revokeObjectURL(link.href),30000);}
  };
}
