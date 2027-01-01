// A recurring local-calendar event, independent of projects, data and accounts.
import {t} from "./views.js";
import {glyph} from "./orbit.js";

const days=["MO","TU","WE","TH","FR","SA","SU"];
const zones=["Australia/Melbourne","Asia/Shanghai","UTC"];
const basic=date=>date.toISOString().slice(0,19).replace(/[-:]/g,"");

function validate(weekday,time){
  if(!Number.isInteger(weekday)||weekday<0||weekday>6)throw new RangeError("Invalid weekday");
  if(typeof time!=="string"||!/^([01]\d|2[0-3]):[0-5]\d$/.test(time))throw new RangeError("Invalid time");
}

function localStart(weekday,time,now){
  validate(weekday,time);
  const [hour,minute]=time.split(":").map(Number);
  const start=new Date(now.getFullYear(),now.getMonth(),now.getDate()+(weekday+8-now.getDay())%7,hour,minute);
  if(start<=now)start.setDate(start.getDate()+7);
  return start;
}

// Represent a wall clock on a UTC grid for calendar arithmetic. Compare real
// instants to handle Melbourne's second 02:xx and the skipped spring hour.
function zonedStart({weekday,time,zone},now){
  const fmt=new Intl.DateTimeFormat("en-GB",{timeZone:zone,year:"numeric",month:"numeric",
    day:"numeric",hour:"numeric",minute:"numeric",hourCycle:"h23"});
  function wall(instant){
    const p=Object.fromEntries(fmt.formatToParts(instant).map(({type,value})=>[type,Number(value)]));
    return Date.UTC(p.year,p.month-1,p.day,p.hour,p.minute);
  }
  const day=new Date(wall(now));
  day.setUTCDate(day.getUTCDate()+(weekday+8-day.getUTCDay())%7);
  day.setUTCHours(...time.split(":").map(Number));
  // Use the earliest matching instant in an overlap. For a gap, applying
  // the pre-transition offset moves this instance forward by one hour.
  const candidates=[-1,1].map(d=>{
    const sample=day.getTime()+d*86400000;
    return day.getTime()-(wall(sample)-sample);
  });
  const first=Math.min(...candidates.filter(ms=>wall(ms)>=day.getTime()));
  if(first<=now.getTime())day.setUTCDate(day.getUTCDate()+7);
  return basic(day).slice(0,8);
}

// RFC 5545 §3.6.5. Keep the event anchored to the chosen schedule, even
// when the importing calendar has a different default time zone.
function zoneRules(zone){
  if(!zone||zone==="UTC")return [];
  const rules=zone==="Asia/Shanghai"?[
    "BEGIN:STANDARD","DTSTART:19920101T000000","TZOFFSETFROM:+0800","TZOFFSETTO:+0800","END:STANDARD"
  ]:[
    "BEGIN:STANDARD","DTSTART:20080406T030000","TZOFFSETFROM:+1100","TZOFFSETTO:+1000",
    "RRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU","END:STANDARD",
    "BEGIN:DAYLIGHT","DTSTART:20081005T020000","TZOFFSETFROM:+1000","TZOFFSETTO:+1100",
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=1SU","END:DAYLIGHT"
  ];
  return ["BEGIN:VTIMEZONE","TZID:"+zone,...rules,"END:VTIMEZONE"];
}

// RFC 5545 §3.3.10 skips nonexistent recurrence times. Explicitly include
// the shifted spring reminder for the next ten years under current VIC rules.
function springDates({weekday,time,zone},day){
  if(zone!=="Australia/Melbourne"||weekday!==6||!time.startsWith("02:"))return [];
  const dates=[],year=Number(day.slice(0,4));
  for(let y=year;y<year+10;y++){
    const october=new Date(Date.UTC(y,9,1));
    october.setUTCDate(1+(7-october.getUTCDay())%7);
    const date=basic(october).slice(0,8);
    if(date>day)dates.push("RDATE;TZID="+zone+":"+date+"T03"+time.slice(3)+"00");
  }
  return dates;
}

function calendar(plan,now){
  const {weekday,time,zone}=plan;
  let day;
  if(zone){
    day=zonedStart(plan,now);
  }else{
    const local=localStart(weekday,time,now);
    day=basic(new Date(Date.UTC(local.getFullYear(),local.getMonth(),local.getDate()))).slice(0,8);
  }
  const hhmm=time.replace(":",""),code=days[weekday];
  const uid=code.toLowerCase()+"-"+hhmm+(zone?"-"+zone.replace("/","-"):"");
  const start=zone&&zone!=="UTC"?"DTSTART;TZID="+zone+":":"DTSTART:";
  const title=t("Weekly analysis","每周分析");
  const note=zone?t("Open Studio to review this week’s business performance.","请打开工作台，复核本周经营情况。"):
    t("Upload the latest sales data to Studio for weekly analysis.",
      "请在工作台上传最新销售数据，完成每周分析。");
  return [
    "BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Analytics Copilot//Weekly check//EN",
    ...zoneRules(zone),
    "BEGIN:VEVENT","UID:analytics-copilot-weekly-"+uid+"@studio.invalid",
    "DTSTAMP:"+basic(now)+"Z",start+day+"T"+hhmm+"00"+(zone==="UTC"?"Z":""),"DURATION:PT10M",
    "RRULE:FREQ=WEEKLY;BYDAY="+code,...springDates(plan,day),"CLASS:PRIVATE","TRANSP:TRANSPARENT",
    "SUMMARY:"+title,"DESCRIPTION:"+note,
    "BEGIN:VALARM","ACTION:DISPLAY","TRIGGER:PT0S","DESCRIPTION:"+note,"END:VALARM",
    "END:VEVENT","END:VCALENDAR",""
  ].join("\r\n");
}

export function reminderCalendar(input,now=new Date()){
  // Legacy callers pass only a time, for a floating Monday event.
  if(typeof input==="string")return calendar({weekday:0,time:input},now);
  const {weekday,time,zone}=input??{};
  validate(weekday,time);
  if(!zones.includes(zone))throw new RangeError("Invalid time zone");
  return calendar({weekday,time,zone},now);
}

function saveCalendar(ics){
  const file=new Blob([ics],{type:"text/calendar;charset=utf-8"});
  const link=document.createElement("a");
  link.download="weekly-check.ics";
  link.href=URL.createObjectURL(file);
  try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(link.href),30000);}
}

export function downloadReminder(plan){
  saveCalendar(reminderCalendar(plan));
}

export function mountReminder(root){
  const labels=t(["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],
    ["周一","周二","周三","周四","周五","周六","周日"]);
  root.innerHTML=`<summary>
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
      <rect x="2.5" y="4" width="15" height="13.5" rx="2.5"/><path d="M6 2v4m8-4v4M3 8.5h14m-11 4.4 2.3 2.3 4.2-4.2"/>
    </svg>${t("Add a calendar reminder","添加到个人日历")}${glyph("down",15)}
  </summary>
  <small>${t("Import the file once and enable notifications in your calendar.",
    "将下载的文件导入个人日历，开启日历通知即可。")}</small>
  <div class="wkSchedule">
    <label>${t("Every","每周")} <select id="wkReminderDay">${labels.map((label,i)=>`<option value="${i}">${label}</option>`).join("")}</select></label>
    <label>${t("Time","时间")} <input id="wkReminderTime" type="time" value="09:00" required step="60"></label>
    <small id="wkReminderNext"></small>
    <button type="button" class="border" id="wkCalendarDownload">${glyph("download",15)}${t("Download .ics","下载日历提醒 .ics")}</button>
  </div>
  <small id="wkReminderStatus" role="status"></small>`;
  const time=root.querySelector("#wkReminderTime"),next=root.querySelector("#wkReminderNext");
  const status=root.querySelector("#wkReminderStatus"),weekday=root.querySelector("#wkReminderDay");
  function preview(){
    status.textContent="";
    if(!time.value||!time.validity.valid){next.textContent="";return;}
    const date=localStart(Number(weekday.value),time.value,new Date()).toLocaleDateString(t("en-AU","zh-CN"),{day:"numeric",month:"short",year:"numeric"});
    next.textContent=t("Local time · Starts "+date,"当地时间 · "+date+" 起");
  }
  root.ontoggle=()=>{if(root.open)preview();};
  time.oninput=weekday.onchange=preview;
  root.querySelector("#wkCalendarDownload").onclick=()=>{
    if(!root.open||!time.reportValidity())return;
    preview();
    saveCalendar(calendar({weekday:Number(weekday.value),time:time.value},new Date()));
    status.textContent=t("Open the downloaded file to add the reminder. Edit or cancel it in your calendar.",
      "打开下载的文件，在日历中添加提醒。之后可在日历里修改或取消。");
  };
}
