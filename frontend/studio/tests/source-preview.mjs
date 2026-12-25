import test from "node:test";
import assert from "node:assert/strict";
import {columnName,previewPath,sourceGrid} from "../source-preview.js";

test("Spreadsheet letters respect zero-based positions across the supported width",()=>{
  assert.deepEqual([0,1,25,26,51,52,63].map(columnName),["A","B","Z","AA","AZ","BA","BL"]);
});

test("Initial preview defaults to the imported sheet, then requests explicit original coordinates",()=>{
  assert.equal(previewPath("rev",{}),"/rev/preview?offset=0&column=0&limit=50");
  assert.equal(previewPath("rev",{sheet:0,offset:50}),"/rev/preview?offset=50&column=0&limit=50&sheet=0");
  assert.equal(previewPath("rev",{sheet:7,offset:110,limit:1}),"/rev/preview?offset=110&column=0&limit=1&sheet=7");
});

class Element {
  constructor(tag){this.tag=tag;this.children=[];}
  set innerHTML(value){assert.fail("Source text cannot be interpreted as markup");}
  setAttribute(key,value){this[key]=value;}
  append(element){this.children.push(element);return element;}
  createTHead(){return this.append(new Element("thead"));}
  createTBody(){return this.append(new Element("tbody"));}
  insertRow(){return this.append(new Element("tr"));}
  insertCell(){return this.append(new Element("td"));}
}

for(const lang of ["en","zh-CN"])test("Original row numbers, empty cells, duplicate rows and literal input · "+lang,()=>{
  globalThis.document={documentElement:{lang},createElement:key=>new Element(key)};
  const input=["  apple  ","<a>","=1+1","000123.00","",null];
  const table=sourceGrid({
    offset:50,column:0,rows:[input,input,input.map(()=>"")],formulas:[[50,3],[51,4]]
  },"<script>");
  const [header,rows]=table.children;
  assert.equal(table["aria-label"],"<script>");
  assert.deepEqual(header.children[0].children.map(th=>th.textContent),["#","A","B","C","D","E","F"]);
  assert.deepEqual(rows.children.map(row=>row.children[0].textContent),["51","52","53"]);
  const [first,second,blank]=rows.children.map(row=>row.children.slice(1));
  for(const row of [first,second])assert.deepEqual(row.map(td=>td.children.at(-1).textContent),[...input.slice(0,5),""]);
  assert.ok(blank.every(td=>td.children.at(-1).textContent===""));
  assert.equal(first[3].children[0].title,lang==="en"?"Saved formula result":"已保存的公式结果");
  assert.equal(second[4].children[0].title,lang==="en"?"No saved result":"无已保存的结果");
  assert.equal(second[3].children.length,1);
  assert.equal(first[2].children.length,1);
});
