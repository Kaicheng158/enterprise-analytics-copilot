import test,{beforeEach} from "node:test";
import assert from "node:assert/strict";
import {mountReminder,reminderCalendar} from "../weekly-reminder.js";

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
  const button={},next={},status={},nodes={"#wkReminderTime":input,"#wkCalendarDownload":button,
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
  assert.equal(clicks,0);
  assert.equal(blob,undefined);
  button.onclick();
  assert.equal(clicks,1);
  assert.equal(link.download,"weekly-check.ics");
  assert.equal(link.href,"blob:local");
  assert.match(blob.type,/^text\/calendar/);
  assert.match(await blob.text(),/DTSTART:\d{8}T143000\r\n/);
  assert.match(status.textContent,/Open the downloaded file/);
  revoke();
  assert.deepEqual(revoked.mock.calls[0].arguments,["blob:local"]);
});
