import test from "node:test";
import assert from "node:assert/strict";
import {columnName,previewPath,sourceGrid,cleanedExportType} from "../source-preview.js";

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

test("Cleaned pagination keeps the original worksheet index, size and explicit view",()=>{
  assert.equal(previewPath("rev",{sheet:0,cleaned:true}),"/rev/preview?offset=0&column=0&limit=50&sheet=0&view=cleaned");
  assert.equal(previewPath("rev",{sheet:15,offset:9,limit:1,cleaned:true}),"/rev/preview?offset=9&column=0&limit=1&sheet=15&view=cleaned");
  assert.equal(previewPath("rev",{cleaned:true}),"/rev/preview?offset=0&column=0&limit=50&view=cleaned");
});
test("Cleaned downloads are confined to whole-workbook XLSX or one whole CSV sheet",()=>{
  const base="/abcd1234-0000-4444-bbbb-a123456789ab/";
  assert.equal(cleanedExportType(base+"cleaned.xlsx"),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  for(const i of [0,7,11,63])assert.equal(cleanedExportType(base+"cleaned.csv?sheet="+i),"text/csv");
  for(const suffix of ["cleaned.xls","cleaned.csv","cleaned.csv?sheet=64","cleaned.xlsx?sheet=0",
                        "cleaned.csv?sheet=-1","cleaned.csv?sheet=0&offset=50","../cleaned.xlsx","history"])
    assert.throws(()=>cleanedExportType(base+suffix));
  assert.throws(()=>cleanedExportType("/../../cleaned.xlsx"));
  assert.throws(()=>cleanedExportType("https://example.invalid"+base+"cleaned.xlsx"));
});
for(const lang of ["en","zh-CN"])test("Cleaned view uses literal headers and source row numbers with gaps · "+lang,()=>{
  globalThis.document={documentElement:{lang},createElement:key=>new Element(key)};
  const [head,body]=sourceGrid({
    offset:50,column:0,headers:["<img>","Item","金额"],source_rows:[57,63],
    rows:[["=a","apple","2"],["b","梨","-4"]],formulas:[[51,2]]
  },"Data").children;
  assert.deepEqual(head.children[0].children.map(th=>th.textContent),["#","<img>","Item","金额"]);
  assert.deepEqual(body.children.map(row=>row.children[0].textContent),["57","63"]);
  assert.equal(body.children[0].children[1].children[0].textContent,"=a");
  assert.equal(body.children[0].children[3].children.length,1);
  assert.equal(body.children[1].children[3].children[0].title,lang==="en"?"Saved formula result":"已保存的公式结果");
});
