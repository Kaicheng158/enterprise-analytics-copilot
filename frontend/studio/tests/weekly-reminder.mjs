import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {downloadReminder,mountReminder,reminderCalendar} from "../weekly-reminder.js";

beforeEach(()=>{globalThis.document={documentElement:{lang:"en"}};});

test("Next local Monday includes today only when the selected time is still ahead",()=>{
  for(const [now,start] of [
    [new Date(2026,11,26,21),"20261228"],
    [new Date(2026,11,27,23,59),"20261228"],
    [new Date(2026,11,28,8,59,59),"20261228"],
    [new Date(2026,11,28,9),"20270104"],
    [new Date(2026,11,28,9,1),"20270104"],
    [new Date(2026,11,29,8),"20270104"]
  ]){
    assert.ok(reminderCalendar("09:00",now).includes("\r\nDTSTART:"+start+"T090000\r\n"));
  }
});

test("The reminder follows local wall time across both Melbourne DST transitions",t=>{
  const original=process.env.TZ;
  t.after(()=>{if(original===undefined)delete process.env.TZ;else process.env.TZ=original;});
  process.env.TZ="Australia/Melbourne";
  const autumn=reminderCalendar("09:15",new Date("2026-04-04T06:00:00Z"));
  const spring=reminderCalendar("09:15",new Date("2026-10-03T05:00:00Z"));
  assert.match(autumn,/DTSTART:20260406T091500\r\n/);
  assert.match(spring,/DTSTART:20261005T091500\r\n/);
  assert.match(spring,/DTSTAMP:20261003T050000Z\r\n/);
  const uid=text=>text.match(/^UID:.+$/m)[0];
  assert.equal(uid(autumn),uid(spring));
  assert.notEqual(uid(autumn),uid(reminderCalendar("09:30")));
});

test("Invalid times cannot inject event content",()=>{
  for(const bad of ["",null,"9:00","09:00:01","09:60","24:00","19:29\r\nURL:https://invalid/",["10:00"]]){
    assert.throws(()=>reminderCalendar(bad),RangeError);
  }
});

for(const lang of ["en","zh-CN"]){
  test("Private weekly display alarm contains only fixed, bounded fields · "+lang,()=>{
    document.documentElement.lang=lang;
    const ics=reminderCalendar("00:00",new Date(2026,11,27,10));
    const lines=ics.split("\r\n");
    assert.equal(lines[0],"BEGIN:VCALENDAR");
    assert.deepEqual(lines.slice(-3),["END:VEVENT","END:VCALENDAR",""]);
    assert.ok(lines.every(line=>!/[\r\n]/.test(line)&&Buffer.byteLength(line)<=75));
    assert.ok(lines.includes("DTSTART:20261228T000000"));
    assert.ok(lines.includes("RRULE:FREQ=WEEKLY;BYDAY=MO"));
    assert.ok(lines.includes("CLASS:PRIVATE"));
    assert.equal(lines.filter(line=>line==="BEGIN:VEVENT").length,1);
    assert.match(ics,/BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:PT0S\r\nDESCRIPTION:[^\r]+\r\nEND:VALARM/);
    assert.match(ics,lang==="zh-CN"?/上传最新销售数据/:/Upload the latest sales data/);
    assert.doesNotMatch(ics,/ATTENDEE|ORGANIZER|URL:|ATTACH|https?:|project|\.xlsx|\.csv|token/i);
  });
}

test("Opening or editing sends nothing. Only an explicit click creates a local file",async t=>{
  const input={value:"09:00",validity:{valid:true},reportValidity(){return this.validity.valid;}};
  const button={},next={},status={},nodes={"#wkReminderDay":{value:"0"},"#wkReminderTime":input,"#wkCalendarDownload":button,
    "#wkReminderNext":next,"#wkReminderStatus":status};
  const root={open:true,querySelector:s=>nodes[s]};
  const link={click(){clicks++;}};
  let clicks=0,blob,revoke;
  document.createElement=tag=>{assert.equal(tag,"a");return link;};
  t.mock.method(globalThis,"fetch",()=>assert.fail("Unexpected network call"));
  t.mock.method(globalThis,"setTimeout",fn=>{revoke=fn;});
  t.mock.method(URL,"createObjectURL",file=>{blob=file;return "blob:local";});
  const revoked=t.mock.method(URL,"revokeObjectURL",()=>{});
  mountReminder(root);
  assert.match(root.innerHTML,/type="time" value="09:00"/);
  root.ontoggle();
  assert.match(next.textContent,/Local time/);
  input.value="";input.validity.valid=false;input.oninput();button.onclick();
  assert.equal(next.textContent,"");
  input.value="14:30";input.validity.valid=true;input.oninput();
  nodes["#wkReminderDay"].value="4";nodes["#wkReminderDay"].onchange();
  assert.equal(clicks,0);
  assert.equal(blob,undefined);
  button.onclick();
  assert.equal(clicks,1);
  assert.equal(link.download,"weekly-check.ics");
  assert.equal(link.href,"blob:local");
  assert.match(blob.type,/^text\/calendar/);
  assert.match(await blob.text(),/DTSTART:\d{8}T143000\r\n/);
  assert.match(await blob.text(),/RRULE:FREQ=WEEKLY;BYDAY=FR/);
  assert.match(status.textContent,/Open the downloaded file/);
  revoke();
  assert.deepEqual(revoked.mock.calls[0].arguments,["blob:local"]);
});

test("All seven weekdays anchor to the chosen time zone across a year boundary",()=>{
  const now=new Date("2026-12-27T15:00:00Z");
  for(const [weekday,code] of ["MO","TU","WE","TH","FR","SA","SU"].entries()){
    const plan={weekday,time:"09:00",zone:"Australia/Melbourne"};
    const event=reminderCalendar(plan,now);
    const day=["20261228","20261229","20261230","20261231","20270101","20270102","20270103"][weekday];
    assert.ok(event.includes("DTSTART;TZID=Australia/Melbourne:"+day+"T090000\r\n"));
    assert.ok(event.includes("RRULE:FREQ=WEEKLY;BYDAY="+code+"\r\n"));
    assert.match(event,/BEGIN:VTIMEZONE\r\nTZID:Australia\/Melbourne\r\n/);
    assert.match(event,/TZOFFSETFROM:\+1100\r\nTZOFFSETTO:\+1000\r\nRRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU/);
    assert.match(event,/TZOFFSETFROM:\+1000\r\nTZOFFSETTO:\+1100\r\nRRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=1SU/);
    assert.ok(event.split("\r\n").every(line=>Buffer.byteLength(line)<=75));
  }
});

test("Shanghai and UTC events use their own clock, including midnight and exact cutoffs",()=>{
  const now=new Date("2027-01-01T16:00:00Z");
  const plan={weekday:5,time:"00:00",zone:"Asia/Shanghai"};
  const shanghai=reminderCalendar(plan,now);
  assert.match(shanghai,/DTSTART;TZID=Asia\/Shanghai:20270109T000000\r\n/);
  assert.match(shanghai,/TZID:Asia\/Shanghai\r\nBEGIN:STANDARD[\s\S]+TZOFFSETTO:\+0800/);
  assert.doesNotMatch(shanghai,/DAYLIGHT/);
  assert.match(reminderCalendar({...plan,time:"00:01"},now),/DTSTART;TZID=Asia\/Shanghai:20270102T000100/);
  const utc=reminderCalendar({...plan,zone:"UTC"},now);
  assert.match(utc,/DTSTART:20270102T000000Z\r\n/);
  assert.doesNotMatch(utc,/TZID|VTIMEZONE/);
  assert.notEqual(utc.match(/^UID:.+$/m)[0],shanghai.match(/^UID:.+$/m)[0]);
});

test("Sunday 02:30 uses the first autumn instance and shifts the spring gap only once",()=>{
  const plan={weekday:6,time:"02:30",zone:"Australia/Melbourne"};
  for(const [now,date] of [
    ["2026-04-04T15:29:59Z","20260405"],
    ["2026-04-04T15:30:00Z","20260412"],
    ["2026-04-04T16:05:00Z","20260412"],
    ["2026-10-03T16:29:59Z","20261004"],
    ["2026-10-03T16:30:00Z","20261011"]
  ]){
    const event=reminderCalendar(plan,new Date(now));
    assert.ok(event.includes("DTSTART;TZID=Australia/Melbourne:"+date+"T023000\r\n"));
    assert.ok(event.includes("RRULE:FREQ=WEEKLY;BYDAY=SU\r\n"));
    assert.equal(event.includes("RDATE;TZID=Australia/Melbourne:20261004T033000"),date<"20261004");
    assert.ok(event.includes("RDATE;TZID=Australia/Melbourne:20271003T033000"));
  }
  assert.doesNotMatch(reminderCalendar({...plan,time:"03:30"}),/RDATE/);
});

test("Invalid schedule fields are rejected before creating a file",()=>{
  const plan={weekday:1,time:"10:05",zone:"Australia/Melbourne"};
  for(const [key,bad] of Object.entries({
    zone:[null,undefined,"local","Asia/Shanghai\r\nURL:abc","Europe/Berlin",["UTC"]],
    time:["17:60","01:45\r\nLOCATION:abc",null],
    weekday:[-1,7,2.4,undefined,"5",true,"3\r\nEMAIL:abc"]
  })){
    for(const value of bad)assert.throws(()=>downloadReminder({...plan,[key]:value}),RangeError);
  }
});

test("Integrated download uses the unsaved choice, excludes private fields and stays local",async t=>{
  const files=[];
  document.documentElement.lang="zh-CN";
  document.createElement=tag=>{assert.equal(tag,"a");return {click(){assert.equal(this.download,"weekly-check.ics");}};};
  t.mock.method(globalThis,"fetch",()=>assert.fail("Unexpected network call"));
  t.mock.method(globalThis,"setTimeout",fn=>fn());
  t.mock.method(URL,"createObjectURL",file=>{files.push(file);return "blob:calendar";});
  const revoked=t.mock.method(URL,"revokeObjectURL",()=>{});
  downloadReminder({weekday:2,time:"17:25",zone:"Asia/Shanghai",email:"me@example.org",project:"private-name"});
  assert.equal(files.length,1);
  assert.equal(revoked.mock.callCount(),1);
  const event=await files[0].text();
  assert.match(event,/DTSTART;TZID=Asia\/Shanghai:\d{8}T172500/);
  assert.match(event,/RRULE:FREQ=WEEKLY;BYDAY=WE/);
  assert.match(event,/CLASS:PRIVATE/);
  assert.match(event,/复核本周经营情况/);
  assert.doesNotMatch(event,/上传最新销售数据/);
  assert.doesNotMatch(event,/ATTENDEE|ORGANIZER|URL:|ATTACH|https?:|project|\.xlsx|\.csv|token|private-name|example\.org/i);
  assert.ok(event.split("\r\n").every(line=>Buffer.byteLength(line)<=75));
});
