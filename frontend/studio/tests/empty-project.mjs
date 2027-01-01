import test from "node:test";
import assert from "node:assert/strict";
import {bindTables} from "../tables.js";
import {emptyPage} from "../shell.js";
import {picker} from "../preparation.js";

// Exercise the actual page binding without a browser or a provider.
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const none={ids:[],jobs:[]};
const until=Date.now()/1000+80;
const one={ids:["a"],jobs:[[until,"a","digest","csv"]]};
globalThis.Option=class{constructor(textContent,value){this.textContent=textContent;this.value=value;}};
globalThis.confirm=()=>true;
function open(page,lang,request,revision=""){
  globalThis.document={documentElement:{lang},querySelector:()=>null};
  const nodes={};
  class Element {
    isConnected=true;
    dataset={};
    classList={remove(){},toggle(){}};
    options=[];
    add(option){this.options.push(option);}
    set innerHTML(html){
      this.html=html;
      for(const [,id] of html.matchAll(/id="(\w+)"/g))nodes[id]=new Element();
    }
    insertAdjacentHTML(_,html){this.innerHTML=html;}
    replaceChildren(){this.options=[];this.html="";}
    querySelector(s){return nodes[s.slice(1)]||null;}
  }
  const box=new Element();
  bindTables(box,request,{page,revision});
  return {box,nodes};
}

for(const lang of ["en","zh-CN"]){
  test("Each project destination has a distinct first step · "+lang,async()=>{
    for(const page of ["library","checks","studio","reports","history"]){
      const requests=[];
      const {box,nodes}=open(page,lang,async url=>{requests.push(url);return none;});
      assert(!nodes.rawEmpty);
      await flush();
      assert.deepEqual(requests,[""]);
      assert.equal(box.dataset.empty,"true");
      assert.equal(box.dataset.page,page);
      assert.equal(!!nodes.rawQuestion,page==="studio");
      if(page==="studio"||page==="library"){
        assert(nodes.rawFile&&!nodes.rawEmpty);
        assert.match(box.html,lang==="en"?/Upload a spreadsheet/:/上传业务表格/);
        assert.match(box.html,/Excel.*CSV/);
        assert.doesNotMatch(box.html,/Revision · expires at|文件版本 · 到期时间/);
        assert.equal(nodes.rawUploadAction.textContent,lang==="en"?"Choose file":"选择文件");
        continue;
      }
      const html=nodes.rawContent.html;
      assert.match(html,/id="rawEmpty"/);
      assert.deepEqual([...html.matchAll(/data-action="(\w+)"/g)].map(m=>m[1]),[page==="checks"?"home":"studio"]);
      const checks=lang==="en"?/Duplicate rows/:/完全重复的行/;
      assert.match(html,{checks,reports:/PowerPoint/,history:lang==="en"?/newest first/:/最近的问题/}[page]);
    }
    assert.match(picker({sheets:["A"]}),/class="primary" id="readTables"/);
  });
}

test("A file without questions keeps its version and offers a route to the studio",async t=>{
  t.mock.method(globalThis,"setTimeout",()=>0);
  for(const page of ["checks","reports","history"]){
    let files=one;
    const requests=[];
    const {box,nodes}=open(page,"en",async url=>{
      requests.push(url);
      if(!url)return files;
      if(url==="/a")return {stage:"ready",until,rows:2};
      if(url==="/a/history")return {turns:[]};
      if(url==="/a/delete"){files=none;return {pending:false};}
      throw Error(url);
    });
    await flush();
    assert.equal(box.dataset.empty,"false");
    assert.equal(nodes.rawJobs.disabled,false);
    assert.equal(nodes.rawJobs.hidden,true);
    assert.equal(nodes.rawSwitchLabel.hidden,true);
    assert.equal(nodes.rawCurrent.textContent,"CSV · digest");
    assert.equal(nodes.rawUploadAction.textContent,"Upload new file");
    assert.match(nodes.rawContent.html,/data-action="studio"/);
    assert.match(nodes.rawContent.html,page==="checks"?/source of a result/:/for this version/);
    assert(!nodes.rawQuestion);
    await nodes.rawDelete.onclick();
    assert.equal(box.dataset.empty,"true");
    assert.equal(nodes.rawJobs.disabled,true);
    assert.equal(nodes.rawUploadAction.textContent,"Choose file");
    assert.equal(nodes.rawExpiry.textContent,"");
    assert.equal(nodes.rawCurrent.textContent,"");
    assert.match(nodes.rawContent.html,/yet/);
    assert.deepEqual(requests,["","/a","/a/history","/a/delete",""]);
  }
});

test("An unavailable revision never makes other versions look missing",async t=>{
  t.mock.method(globalThis,"setTimeout",()=>0);
  const {box,nodes}=open("history","en",async()=>one,"expired");
  await flush();
  assert.equal(box.dataset.empty,"false");
  assert(!nodes.rawEmpty);
  assert.equal(nodes.rawJobs.disabled,false);
  assert.equal(nodes.rawJobs.hidden,false);
  assert.equal(nodes.rawSwitchLabel.hidden,false);
  assert.match(nodes.rawInfo.textContent,/unavailable/);
});

test("A failed upload leaves the single previous file selectable",async t=>{
  t.mock.method(globalThis,"setTimeout",()=>0);
  const {nodes}=open("library","en",async url=>{
    if(!url)return one;
    if(url==="/a")return {stage:"ready",until,rows:2};
    if(url==="/a/history")return {turns:[]};
    throw Error("upload unavailable");
  });
  await flush();
  assert(nodes.rawJobs.hidden);
  nodes.rawFile.onchange({target:{files:[{name:"new.csv",size:10}]}});
  await flush();
  assert.equal(nodes.rawJobs.hidden,false);
  assert.equal(nodes.rawJobs.options[0].value,"a");
  assert.equal(nodes.rawCurrent.textContent,"");
  assert.equal(nodes.rawDelete.disabled,true);
  nodes.rawJobs.onchange({target:{value:"a"}});
  await flush();
  assert(nodes.rawJobs.hidden);
  assert.equal(nodes.rawDelete.disabled,false);
  assert.match(nodes.rawContent.html,/Import complete/);
});

test("Access deadlines stay out of file names and reminders follow the active file",async t=>{
  let now=new Date(2027,0,2,9,14,32).getTime();
  t.mock.method(Date,"now",()=>now);
  const timers=new Map();
  t.mock.method(globalThis,"setTimeout",(action,ms)=>{timers.set(ms,action);return ms;});
  t.mock.method(globalThis,"clearTimeout",ms=>timers.delete(ms));
  const first=now/1000+3600,second=first-600;
  const {nodes}=open("library","zh-CN",async url=>{
    if(!url)return {ids:["a","b"],jobs:[[first,"a","same","csv"],[second,"b","same","csv"]]};
    if(url.endsWith("/history"))return {turns:[]};
    return {stage:"ready",until:url==="/a"?first:second,rows:2};
  });
  await flush();
  assert.equal(nodes.rawUploadAction.textContent,"上传新文件");
  assert.equal(nodes.rawJobs.hidden,false);
  assert.equal(nodes.rawSwitchLabel.hidden,false);
  const titles=nodes.rawJobs.options.map(option=>option.textContent);
  assert.notEqual(titles[0],titles[1]);
  assert.doesNotMatch(titles.join(" "),/:/);
  assert.match(nodes.rawAvailability.textContent,/可查看至 10:14。.*重新上传/);
  assert.equal(nodes.rawExpiry.textContent,"");
  const stale=timers.get(3300000);
  nodes.rawJobs.onchange({target:{value:"b"}});
  await flush();
  assert(!timers.has(3300000));
  stale();
  assert.equal(nodes.rawExpiry.textContent,"");
  assert.match(nodes.rawAvailability.textContent,/可查看至 10:04。/);
  now+=2700000;
  timers.get(2700000)();
  assert.match(nodes.rawExpiry.textContent,/10:04 .*导出/);
  now+=300000;
  timers.get(3000000)();
  assert.equal(nodes.rawAvailability.textContent,"");
  assert.equal(nodes.rawExpiry.textContent,"");
  assert.equal(nodes.rawUploadAction.textContent,"选择文件");
  assert.match(nodes.rawInfo.textContent,/已过期.*重新上传/);
});

test("An inactive file expires in place without opening it or clearing the current result",async t=>{
  let now=Date.now(),refresh;
  t.mock.method(Date,"now",()=>now);
  t.mock.method(globalThis,"setTimeout",(action,ms)=>{if(ms===60000)refresh=action;return 0;});
  const deadline=now/1000,requests=[];
  const {nodes}=open("library","en",async url=>{
    requests.push(url);
    if(!url)return {ids:["a","b"],jobs:[[deadline+900,"a","one","csv"],[deadline+60,"b","two","csv"]]};
    if(url==="/a/history")return {turns:[]};
    if(url==="/a")return {stage:"ready",until:deadline+900,rows:2};
    throw Error("expired file should not be requested");
  });
  await flush();
  assert.equal(nodes.rawJobs.hidden,false);
  const active=nodes.rawContent.html,availability=nodes.rawAvailability.textContent;
  now+=60000;
  refresh();
  assert.equal(nodes.rawJobs.hidden,true);
  assert.equal(nodes.rawCurrent.textContent,"CSV · one");
  assert.deepEqual(nodes.rawJobs.options.map(o=>o.value),["a"]);
  // A queued change from the previous list must not open an expired file.
  nodes.rawJobs.onchange({target:{value:"b"}});
  await flush();
  assert.match(nodes.rawWarning.textContent,/expired/);
  assert.equal(nodes.rawContent.html,active);
  assert.equal(nodes.rawAvailability.textContent,availability);
  assert.deepEqual(requests,["","/a","/a/history"]);
});

test("Before creating a project each task explains its own goal",()=>{
  for(const lang of ["en","zh-CN"]){
    globalThis.document={documentElement:{lang}};
    const texts=["home","checks","studio","reports","history"].map(k=>{
      const html=emptyPage(k);
      assert.match(html,/data-action="create"/);
      return html.match(/<p>([^<]+)<[/]p>/)[1];
    });
    assert.equal(new Set(texts).size,5);
  }
});
