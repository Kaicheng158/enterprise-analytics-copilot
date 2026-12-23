import {t,esc,button as btn,scope,file,describe,board,conversation,report,title} from "./views.js";
import {pairTitle,pairReport} from "./reconciliation.js";
import {revisionRows,names} from "./shell.js";
import {glyph as g} from "./orbit.js";

export const goals=()=>[t("Sales trend and unusual months","查看销售趋势和异常月份"),t("Regional contributions to growth","找出各地区对增长的贡献"),
  t("Compare versions","对比两版销售额"),t("Explore sales changes","自主探索值得关注的变化")];
const label=r=>`${r.dataset_name} · ${r.original_filename} · V${r.revision_number}`;
const pairButton=enabled=>enabled?btn("pair",pairTitle(),"border"):"";
const uploadControl=()=>'<input id="file" type="file" hidden accept=".csv,.xlsx">';
function drop(foundation){
  return `<div class="drop">${uploadControl()}<span>${g("upload",24)}</span>
    <h3>${t("Drop your spreadsheet here","将数据文件拖入此处")}</h3>
    <small>${foundation?t("CSV or XLSX · sales, orders or settlements","CSV 或 XLSX · 销售、订单或结算"):
      t("CSV or XLSX · one row per region and month","CSV 或 XLSX · 每月每地区一行")}</small>
    ${btn("browse",t("Choose file","选择文件"),"border")}</div>`;
}
function versions(state){
  const groups=new Map(state.revisions.map(r=>[r.asset_id,r.dataset_name]));
  return Array.from(groups,([id,n])=>btn("versions",esc(n)+t(" · Versions ⌄"," · 版本 ⌄"),"link",id)).join("");
}
function source(state,foundation){
  const r=state.revision,table=state.preview?.tables[0];
  if(!r||!table)return drop(foundation);
  return `<div class="fileBox drop">${uploadControl()}
    <div class="row">${g("file",24)}<div>${btn("versions",esc(label(r))+" ⌄","link",r.asset_id)}
    <small>${table.total_rows} ${t("rows","行")} · ${table.columns.length} ${t("columns","列")}</small></div></div>
    <div class="fieldGrid">${table.columns.slice(0,4).map(c=>`<span>${g("hash",15)} ${esc(c.name)} ${esc(c.unit||"")}</span>`).join("")}</div>
    <div class="between wrap">${btn("preview",t("Preview columns","查看字段")+g("eye",15),"link")}
    ${btn("inspect",t("Data checks","数据检查")+g("checks",16),"link",r.dataset_revision_id)}</div></div>`;
}
export function previewTable(table){
  return `<small>${t("Values masked · Sample rows","预览已脱敏 · 样例行")}</small>
    <div class="tableWrap"><table><thead><tr>${table.columns.map(c=>`<th>${esc(c.name)} ${esc(c.unit||"")}</th>`).join("")}</tr></thead>
    <tbody>${table.rows.slice(0,3).map(row=>`<tr>${row.map(()=>"<td>•••</td>").join("")}</tr>`).join("")}</tbody></table></div>`;
}
export function monthly(state,foundation){
  const {page,revisions,revision:r}=state;
  if(page==="home"||page==="checks"){
    const checks=page==="checks";
    return `<div class="between wrap"><h1>${names()[page]}</h1>${pairButton(foundation)}</div>
      <p>${checks?t("Open a revision to inspect its import checks and units.","选择修订版本，查看导入检查结果和字段单位。"):
        t("Upload a file or select a revision to start an analysis.","上传文件或选择修订版本，开始分析。")}</p>
      ${checks?"":drop(foundation)}
      <div class="row wrap">${versions(state)}</div>${revisionRows(state,checks)}
      ${checks&&!revisions.length?btn("home",t("Open data library","打开数据资料库"),"primary"):""}
      ${checks?"":`<details class="examples"><summary>${t("Practice files · 24 months of synthetic sales","练习文件 · 24 个月合成销售数据")}</summary>
      ${btn("sample",t("Original CSV","原版 CSV"),"link",0)}${btn("sample",t("Revised CSV","修订 CSV"),"link",1)}</details>`}`;
  }
  return `<div class="sheetTabs">${btn("studio",g("table",16)+t("Workspace","工作区"),"active")}
    ${state.last?btn("resume",g("chart",16)+t("Last analysis","上次分析"),"",state.last):""}</div>
    <div class="between wrap"><h1>${t("New analysis","新分析")}</h1>${pairButton(foundation)}</div>
    <p>${foundation?t("Choose your data and describe what you want to learn.","添加数据，写下你想弄清楚的问题。"):
      t("Use monthly sales dated YYYY-MM-01 with one row per region per month.","请使用日期为 YYYY-MM-01 的月度销售数据，每月每地区一行。")}</p>
    <div class="taskGrid">
      <section><div class="between"><h2><i>1</i>${t("Data source","数据来源")}</h2>
      ${r?btn("browse",g("plus",16)+t("Add file","添加文件"),"border"):""}</div>${source(state,foundation)}</section>
      <section><div class="between"><h2><i>2</i>${t("Analysis question","分析问题")}</h2></div>
      <div class="question"><textarea class="box" id="goal" aria-label="${t("Analysis question","分析问题")}" maxlength="400" placeholder="${t("What would you like to find out?","你想从这些数据中了解什么？")}">${esc(state.goal)}</textarea>
      <small id="length">${state.goal.length} / 400</small></div></section></div>
      <div class="between wrap runRow"><div class="chips">${goals().map((q,i)=>btn("goal",q,"",i)).join("")}</div>
      ${btn("begin",g("studio",17)+t("Run analysis","开始分析"),"primary","","",!r||!state.goal.trim())}</div>
      ${revisions.length?`<section class="projectSources"><div class="between wrap"><h2>${t("Project files","项目文件")}</h2>${versions(state)}</div>${revisionRows(state)}</section>`:""}`;
}
function followup(state){
  const {active:data,full,draft}=state;
  const [s]=data.sources, f=data.doc.focus;
  const prompts=[f.kind==="heat"?t("Regional shares","各地区占比和构成"):t("Heatmap","生成热力图"),
    f.kind==="rank"?t("Compare versions","比较两版"):t("Region ranking","地区排名"),
    f.kind==="trend"?t("Compare versions","比较两版"):t("Sales trend","销售趋势")];
  return `<section class="talk">
    <div class="between"><h2>${t("Follow-up analysis","继续分析")}</h2>
    <div>${btn("expand",g("switch",17),"","",full?t("Exit full screen","退出全屏"):t("Full screen","全屏"))}
    ${btn("fold",g("close",17),"","",t("Collapse","收起"))}</div></div>
    <small>${esc(scope(s,f))} · V${s.version} · ${t("Local rules","本机规则")}</small>
    <div class="question"><textarea class="box" rows="3" id="entry" aria-label="${t("Follow-up question","追问")}" placeholder="${t("What else would you like to find out?","还想进一步了解什么？")}" maxlength="400">${esc(draft)}</textarea></div>
    <div class="between wrap"><div class="chips">${(s.regions.length?prompts:[t("Sales trend","销售趋势"),t("Previous month","上个月呢"),t("Compare versions","比较两版")]).map(q=>btn("prompt",q,"",q)).join("")}</div>
    ${btn("send",g("follow",16)+t("Run follow-up","分析追问"),"primary")}</div>
    <details class="explorations" open><summary>${t("Analysis record","分析记录")} · ${data.doc.logs.length}</summary>
      <div class="msgs" id="msgs">${conversation(data)}</div></details></section>`;
}
export function lab(state){
  const {active:data,tab,full,fold}=state, {doc,sources}=data,[s]=sources;
  if(data.reconciliation)return '<div class="sheet">'+pairReport(data)+'</div>';
  const cursor=tab==="insights"?0:doc.cursor;
  const tabs=doc.logs.flatMap((l,i)=>l.focus?[i]:[]);
  const start=Math.min(Math.max(0,tabs.indexOf(cursor)-1),Math.max(0,tabs.length-3));
  const bar=`<div class="sheetTabs studioNav">
    ${btn("studio",g("table",16)+t("Workspace","工作区"))}
    ${tabs.slice(start,start+3).map(i=>btn("jump",String(i+1).padStart(2,"0")+"　"+title(doc.logs[i].focus.kind),tab!=="report"&&i===cursor?"active":"",i,doc.logs[i].q)).join("")}
    ${btn("studio",g("plus",17),"","",t("New question","新问题"))}
    ${btn("rounds",g("layers",16)+t("All sheets","全部分析页")+" · "+tabs.length,"allSheets")}</div>
    <div class="between wrap reviewBar"><div class="segment">${[["insights",t("Insights","洞察")],["work",t("Explore","探索")],["report",t("Report","报告")+(doc.pins.length?" · "+doc.pins.length:"")]].map(([id,n])=>btn("tab",n,tab===id?"on":"",id)).join("")}</div>
    ${btn("versions",g("file",16)+esc(file(s))+" ⌄","file",s.asset)}</div>`;
  if(tab==="report") return bar+`<div class="sheet"><h1>${t("My analysis report","我的分析报告")}</h1>
    <p>${esc(sources.map(file).join(" / "))} · ${t("Pinned results only","只收录主动固定的结果")} ${btn("proof",t("Evidence","数据依据"),"link")}</p>${report(data)}</div>`;
  const current=doc.logs[cursor],latest=doc.logs.at(-1);
  const question=`<h1 class="topic">${esc(current.q)}</h1>`;
  if(tab==="work")return bar+`<div class="desk ${full?"expanded":""}">${full?"":question+board(data,tab)}
    ${!latest.focus?`<div class="unresolved" role="status">${esc(latest.q)} · ${t("Check the last request in the analysis record. The chart shows the previous result.","最后一项未完成，请查看分析记录。图表保留上一次结果。")}</div>`:""}
    ${fold?btn("copilot",g("follow")+t("Explore further","继续探索"),"primary float"):followup(state)}</div>`;
  return bar+`<div class="sheet">${question}${board(data,tab)}
    <div class="between wrap underChart"><details><summary>${t("Initial insight","初始洞察")}</summary>
    <p>${esc(describe(sources,doc.logs[0].focus).join(" · "))}</p></details>
    ${btn("copilot",g("follow",16)+t("Explore further","继续探索"),"primary")}</div></div>`;
}
