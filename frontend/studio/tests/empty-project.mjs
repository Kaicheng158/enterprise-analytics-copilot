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
globalThis.Option=class{};
globalThis.confirm=()=>true;
function open(page,lang,request,revision=""){
  globalThis.document={documentElement:{lang},querySelector:()=>null};
  const nodes={};
  class Element {
    isConnected=true;
    dataset={};
    classList={remove(){},toggle(){}};
    add(){}
    set innerHTML(html){
      this.html=html;
      for(const [,id] of html.matchAll(/id="(\w+)"/g))nodes[id]=new Element();
    }
    insertAdjacentHTML(_,html){this.innerHTML=html;}
    replaceChildren(){this.html="";}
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
    assert.match(nodes.rawContent.html,/data-action="studio"/);
    assert.match(nodes.rawContent.html,page==="checks"?/source of a result/:/for this version/);
    assert(!nodes.rawQuestion);
    await nodes.rawDelete.onclick();
    assert.equal(box.dataset.empty,"true");
    assert.equal(nodes.rawJobs.disabled,true);
    assert.match(nodes.rawContent.html,/yet/);
    assert.deepEqual(requests,["","/a","/a/history","/a/delete",""]);
  }
});

test("An unavailable revision never makes other versions look missing",async()=>{
  const {box,nodes}=open("history","en",async()=>one,"expired");
  await flush();
  assert.equal(box.dataset.empty,"false");
  assert(!nodes.rawEmpty);
  assert.equal(nodes.rawJobs.disabled,false);
  assert.match(nodes.rawInfo.textContent,/unavailable/);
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
