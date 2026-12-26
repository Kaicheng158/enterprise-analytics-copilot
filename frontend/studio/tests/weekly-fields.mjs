import {test} from "node:test";
import assert from "node:assert/strict";
import {automatic,choiceOf,letter,mappingFor,provenance,sameChoice,watchNext} from "../weekly-fields.js";
import {weeklyError,weeklyRequest} from "../weekly.js";
import {journalRequest} from "../weekly-journal.js";

globalThis.document={documentElement:{lang:"zh-CN"}};
const cols=[null,1,0,4,6,5,3,7,null];
const mapping={sheet:1,header:3,cols,currency:null,costMode:"line"};
const discover=(updates={})=>({selected:1,sheets:[{index:1,header:3,suggested:cols,ambiguous:[],
  columns:["Product","Date","Channel","Cost","Quantity","Refund","Sales","Currency"],...updates}]});

test("Skip the editor only for a unique sheet and confident roles",()=>{
  assert.deepEqual(automatic(discover()),mapping);
  assert.equal(automatic({...discover(),selected:null}),null);
  for(const i of [1,2,3,4,7])assert.equal(automatic(discover({suggested:cols.with(i,null)})),null);
  for(const i of [0,1,2,3,4,5,6,7,8])assert.equal(automatic(discover({ambiguous:[i]})),null);
  assert.equal(automatic(discover({suggested:cols.with(6,null)})).cols[6],null);
});

test("Show physical fields, escape source text and submit only positional choices",()=>{
  const source={...mapping,fields:[{column:"BL",title:'<img src="x">'}]};
  assert.equal(letter(0),"A");assert.equal(letter(26),"AA");assert.equal(letter(63),"BL");
  assert.match(provenance(source),/BL · &lt;img/);
  assert.doesNotMatch(provenance(source),/<img/);
  assert.deepEqual(choiceOf(source),mapping);
  assert.ok(sameChoice(source,mapping));
  for(const patch of [{sheet:2},{header:1},{costMode:"unit"},{currency:"EUR"},{cols:cols.with(4,2)}]){
    assert.equal(sameChoice(source,{...mapping,...patch}),false);
  }
  assert.match(weeklyError({code:"weekly_mapped_date:G:BL23"},"followup"),/第三周.*BL23.*NetVariableCost/);
  assert.doesNotMatch(weeklyError({code:"weekly_mapped_date:G:BM23"}),/BM23/);
});

test("Changed mappings and extended receipts stop even on a replay of the same file",async()=>{
  const file=new File(["content"],"raw.xlsx");
  const opts={mapping,ticket:"inspect",until:Math.floor(Date.now()/1000)+300};
  const call=delta=>weeklyRequest(async()=>({sourceMapping:mapping,revision:"r",ticket:"verified",until:opts.until,...delta}),
    file,"inspect",opts,new AbortController().signal);
  assert.equal((await call({})).ticket,"verified");
  for(const patch of [{sourceMapping:undefined},{sourceMapping:{...mapping,costMode:"unit"}},{until:opts.until+1}]){
    await assert.rejects(call(patch),e=>e.code==="weekly_changed");
  }
});

test("A new week matches independently, clears consent, ignores stale selections and binds the saved comparison",async()=>{
  const area={},consent={checked:true},button={};
  const host={isConnected:true,setAttribute(){},querySelector:()=>button};
  document.createElement=()=>host;
  const form={id:"wjNext",querySelector:k=>k.includes("checkbox")?consent:null};
  const target={type:"file",form,closest:()=>({after(){}}),setCustomValidity(v){this.validationMessage=v;}};
  const first=new File(["old"],"week.csv"),second=new File(["new"],"week.csv");
  let finish;
  const cancel=watchNext(area,file=>file===first?new Promise(r=>{finish=r;}):{mapping:discover()},String);
  target.files=[first];
  const stale=area.onchange({target});
  assert.ok(target.validationMessage);
  target.files=[second];
  await area.onchange({target});
  finish({mapping:discover()});await stale;
  assert.equal(mappingFor(first),undefined);
  assert.deepEqual(mappingFor(second),mapping);
  assert.equal(target.validationMessage,"");
  assert.equal(consent.checked,false);
  let sent;
  const stop=new Error("captured");
  await assert.rejects(journalRequest(async(_,init)=>{sent=JSON.parse(init.headers["X-Weekly"]);throw stop;},
    "next",{confirmed:true},new AbortController().signal,second),stop);
  assert.deepEqual(sent.mapping,mapping);
  cancel();
});
