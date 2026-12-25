// Presentation of already authorized history. No provider calls, browser storage or data joins.
import {esc,t} from "./views.js";
import {focusRange,readable} from "./report-reading.js";
import {glyph} from "./orbit.js";
import {label,unit} from "./table-labels.js";

function panels(reply) {
  const out=[];
  function append(report,step="") {
    for(const p of report?.panels||[]) {
      if(p.rows?.length)out.push({report,p,step});
    }
  }
  append(reply);
  for(const [i,s] of (reply?.sections||[]).entries()) {
    append(s.report,"#"+(i+1));
    append(s.extra?.report,"#"+(i+1)+" · "+t("Follow-up check","主动查证"));
  }
  return out;
}
const chartable=({p})=>p.rows.some(r=>r[1]!=null);
export const chartCount=reply=>panels(reply).filter(chartable).length;

function measure(p){
  const change=p.rate?t("Change (%)","变化率 (%)"):p.change?t("Change","变化"):"";
  return [label(p.metric),change].filter(Boolean).join(" · ");
}
const units=({report,p})=>p.rate?"%":unit(p.metric,report.currency||"¤");
const group=(p,name)=>["method","population"].includes(p.by)?label(String(name)):name;
function title({p,step}){
  const by=label(p.by),metric=measure(p);
  const text=t(metric+" by "+by.toLowerCase(),by+" · "+metric);
  return [step,text,p.series&&label(p.series)+" · "+p.label].filter(Boolean).join(" · ");
}
function scope({report:r,p}){
  const {group,months,base,target}=r.context||{};
  const range=xs=>xs.length>1?xs[0]+" – "+xs.at(-1):xs[0];
  const filter=r.scope?(r.scope.op==="exclude"?t("Excluded","排除"):t("Only","仅统计"))+" "+r.scope.group:group;
  const period=base?.length&&target?.length?range(base)+" → "+range(target):months?.length&&range(months);
  const partial=p.rows.length<p.groups?p.rows.length+"/"+p.groups+t(" groups"," 组"):"";
  return [focusRange(r)||filter,period,partial].filter(Boolean).join(" · ");
}

// Export the supplied decimal strings, including unavailable values and the original calculation basis.
// CSV escaping and spreadsheet safety are handled by the download boundary.
export function exportRows(reply) {
  const rows=[];
  for(const item of panels(reply)){
    const {p,step}=item;
    for(const [name,value,n,a,b] of p.rows){
      rows.push([step,measure(p),units(item),label(p.by),scope(item),p.series&&label(p.series),p.label,
        group(p,name),value,n,p.change?"Δ":b!=null?"÷":"",a,b].map(x=>String(x??"")));
    }
  }
  return rows.length?[
    [t("Step","分项"),t("Measure","指标"),t("Unit","单位"),t("Dimension","维度"),t("Scope","范围"),
      t("Series","序列"),t("Series label","序列名称"),t("Group","分组"),t("Value","数值"),"N",
      t("Operation","运算"),t("Numerator or start","分子或基期"),t("Denominator or end","分母或末期")],
    ...rows
  ]:[];
}

const paint=["#5482b7","#8eb4dc","#efaf86","#a9abd8","#68aaa1","#d38ea3"];
const color=(v,i)=>v<0?"#ba6258":paint[i%paint.length];
const magnitude=x=>x<0n?-x:x;
const percent=(v,total)=>Number(v*1000000n/(total||1n))/10000;
const fraction=(v,total)=>String(Number((v*1000n+total/2n)/total)/10)+"%";
const fmt=x=>String(x??"—").replace(/\B(?=(\d{3})+(?!\d))/g,",");
function format(x){
  if(x==null)return "—";
  const [integer,decimals]=String(x).split(".");
  return fmt(integer)+(decimals?"."+decimals:"");
}

// A share is meaningful only for complete, additive partitions with a verified denominator.
// Preserve decimal precision for ties and signs. Convert only bounded drawing coordinates to floats.
const display=(p,x)=>["units","observed_units","people","orders","active","new","repeat"].includes(p.metric)&&!p.rate?
  format(x).replace(/\.0+$/,""):format(x);
function quickValue(p,x){
  const short=readable(x);
  return /^≈/.test(short)?short:display(p,x);
}
const additive=new Set(["sales","units","observed_units","profit","gross","net","returns","cost","delivery","storage","inbound","duty","surcharge"]);
function values({p}){
  const digits=x=>String(x).split(".")[1]?.length||0;
  const scale=Math.max(digits(p.value),...p.rows.map(row=>digits(row[1])));
  const exact=x=>{
    if(x==null)return null;
    const [integer,part=""]=String(x).split(".");
    return BigInt(integer+part.padEnd(scale,"0"));
  };
  const points=p.rows.map(([key,raw,n,v,d],i)=>({name:group(p,key),raw,n,v,d,x:exact(raw),i}));
  const observed=points.filter(a=>a.x!==null);
  const max=observed.reduce((m,a)=>m>magnitude(a.x)?m:magnitude(a.x),0n);
  const total=exact(p.value);
  const share=additive.has(p.metric)&&!p.change&&!p.rate&&points.length===p.groups&&points.length>1&&total>0n&&
    points.every(a=>a.x!==null&&a.x>=0n&&a.d==null&&a.name!=="∅")&&observed.reduce((s,a)=>s+a.x,0n)===total;
  return {p,points,max,total,share,observed,signed:observed.some(a=>a.x<0n)};
}

function headline(chart,order){
  const {p,observed,points,total,share}=chart;
  const recent=["month","quarter","year","future"].includes(p.by);
  const low=order==="low"||p.change==="down"||/^(mae_|wape_)/.test(p.metric);
  const peak=observed.reduce((best,a)=>(low?a.x<best.x:a.x>best.x)?a:best);
  const key=recent?observed.at(-1):peak;
  const ties=recent?[]:observed.filter(a=>a.x===key.x);
  const only=points.length===1,tied=ties.length>1;
  const caption=only?label(p.by):recent?t("Last available","最后一期有值"):
    low?t("Lowest shown","所示最低值"):t("Highest shown","所示最高值");
  const names=tied?ties.map(a=>a.name).join(" · "):key.name;
  const bottom=share&&!tied?`<svg width="60" height="60" viewBox="0 0 68 68" aria-hidden="true">
      <circle cx="34" cy="34" r="26" stroke="#e0eaf6" fill="none" stroke-width="9"/>
      <circle cx="34" cy="34" r="26" stroke="#5685bc" fill="none" stroke-width="9" pathLength="100"
        stroke-dasharray="${percent(key.x,total)} 100" transform="rotate(-90 34 34)"/></svg>
      <span><b>${fraction(key.x,total)}</b><small>${t("of ","占总计 ")}${esc(quickValue(p,p.value))}</small></span>`:
    tied?ties.length+t(" tied groups"," 组并列"):`N · ${esc(format(key.n))}`;
  return `<section class="cvLead"><small class="cvKicker">${esc(caption)}</small>
    <b title="${esc(names)}">${esc(names)}</b>
    <div><strong title="${esc(display(p,key.raw))}">${esc(quickValue(p,key.raw))}</strong><span>${esc(measure(p))}</span></div>
    <div class="cvRatio">${bottom}</div></section>`;
}

function bars(chart,interactive=false){
  const {points,max,signed,p}=chart;
  const shown=interactive?8:6;
  const tag=interactive?"button":"span";
  const rows=points.slice(0,shown).map(({name,x,raw,i})=>{
    const size=x===null?0:percent(magnitude(x),max)/(signed?2:1);
    const left=signed?50-(x<0?size:0):0;
    const inspect=interactive?`type="button" data-cv-row="${i}"`:"";
    return `<${tag} class="cvBar" ${inspect} title="${esc(name)}">
      <span class="cvClip">${esc(name)}</span>
      <span class="cvTrack" aria-hidden="true"><span style="left:${left}%;width:${size}%;background-color:${color(x,i)}"></span></span>
      <b title="${esc(display(p,raw))}">${esc(quickValue(p,raw))}</b></${tag}>`;
  }).join("");
  const note=points.length>shown?shown+"/"+points.length+t(" shown"," 已展示"):"";
  const caption=[note,signed?t("Zero at center","中线为零"):"",interactive?t("Select a bar to see its values in the table.","点击柱形条查看对应的表格数据。"):""].filter(Boolean).join(" · ");
  return `<span class="cvBars${signed?" cvSigned":""}">${rows}${caption?`<small>${caption}</small>`:""}</span>`;
}

function donut({points,p,total}){
  let offset=0;
  const slices=points.map(({x,i})=>{
    const size=percent(x,total),start=offset;
    offset+=size;
    return `<circle cx="76" cy="76" r="60" stroke="${color(x,i)}" stroke-width="22" fill="none" pathLength="100"
      stroke-dasharray="${size} 100" stroke-dashoffset="-${start}" transform="rotate(-90 76 76)"/>`;
  }).join("");
  const keys=points.map(({name,x,i})=>`<span title="${esc(name)}"><i style="background:${color(x,i)}"></i>
    <span class="cvClip">${esc(name)}</span><b>${fraction(x,total)}</b></span>`).join("");
  return `<span class="cvShare"><span class="cvDisc">
    <svg viewBox="0 0 152 152" aria-hidden="true">${slices}</svg>
    <span title="${esc(display(p,p.value))}"><b>${esc(display(p,p.value).replace(/\.0+$/,""))}</b><small>${t("Total","合计")}</small></span></span>
    <span class="cvKeys">${keys}</span></span>`;
}

function table({p,points,share,total}){
  const headers=[label(p.by),t("Value","数值"),"N",...(share?[t("Share","占比")]:[]),t("Basis","计算依据")];
  return `<div class="cvScroll"><table><thead><tr>${headers.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>
    ${points.map(({name,raw,n,v,d,x,i})=>`<tr data-cv-index="${i}" tabindex="-1"><th scope="row">${esc(name)}</th>
      <td>${esc(format(raw))}</td><td>${esc(format(n))}</td>${share?`<td>${fraction(x,total)}</td>`:""}
      <td>${d==null?"—":esc(format(v))+(p.change?" → ":" / ")+esc(format(d))}</td></tr>`).join("")}
  </tbody></table></div>`;
}

const icons={
  grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  bars:'<path d="M4 20h16M6 16v-5m6 5V4m6 12V8" stroke-width="2"/>',
  share:'<path d="M10 3A9 9 0 1 0 21 14H10zM14 3v7h7a9 9 0 0 0-7-7Z"/>',
  search:'<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>'
};
const icon=k=>icons[k]?`<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"
  stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${icons[k]}</svg>`:glyph(k==="stack"?"layers":k,16);
function toggle(keys,active){
  const labels={chart:t("Chart","图表"),table:t("Table","表格"),bars:t("Show values","查看数值"),
    share:t("Show share","查看占比"),grid:t("Grid","并排"),stack:t("Stack","纵向")};
  return `<div class="cvSwitch">${keys.map(k=>`<button type="button" data-cv-mode="${k}" aria-pressed="${k===active}"
    title="${labels[k]}" aria-label="${labels[k]}">${icon(k)}${keys[0]==="bars"?"":labels[k]}</button>`).join("")}</div>`;
}
function setMode(button){
  for(const b of button.parentElement.children)b.setAttribute("aria-pressed",String(b===button));
  return button.dataset.cvMode;
}
function caption(item){
  const u=units(item);
  const count=item.p.rows.length+t(" groups"," 组");
  return [u===t("count","数量")||item.p.rate?"":u,scope(item)||count].filter(Boolean).join(" · ");
}

export function mountVisuals(host,reply,panelIndex=0) {
  const items=panels(reply).filter(chartable);
  if(!items.length){host.replaceChildren();return;}
  const first=items[panelIndex]?panelIndex:0;
  const selector=items.length>1?`<select class="cvPanelSelect" aria-label="${t("Choose a chart","选择图表")}">
    ${items.map((item,i)=>`<option value="${i}" ${i===first?"selected":""}>${i+1}. ${esc(title(item))}</option>`).join("")}</select>`:"";
  host.innerHTML=`<section class="cvVisual">${selector}<div class="cvBody"></div></section>`;
  const body=host.querySelector(".cvBody");
  function draw(index){
    const item=items[index],chart=values(item);
    // The primary requested ranking may target a minimum. Never change a secondary chart.
    const low=index===0&&(reply.focus?.order==="low"||reply.insights?.[0]?.[0]?.startsWith("Lowest "));
    body.innerHTML=`${headline(chart,low?"low":"")}<section class="cvPlot">
      <div class="cvLine"><div><h3>${esc(title(item))}</h3><small>${esc(caption(item))}</small></div>
        ${toggle(["chart","table"],"chart")}</div>
      <div class="cvPlotArea">${bars(chart,true)}</div></section>`;
    const plot=body.querySelector(".cvPlot");
    plot.addEventListener("click",e=>{
      const button=e.target.closest("button");
      if(!button)return;
      const row=button.dataset.cvRow;
      const mode=setMode(row==null?button:plot.querySelector('[data-cv-mode="table"]'));
      plot.querySelector(".cvPlotArea").innerHTML=mode==="chart"?bars(chart,true):table(chart);
      if(row!=null)plot.querySelector(`[data-cv-index="${row}"]`)?.focus();
    });
  }
  host.querySelector(".cvPanelSelect")?.addEventListener("change",e=>draw(e.target.selectedIndex));
  draw(first);
}

const unavailable=()=>t("Chart preview unavailable. Open the report to retry.","无法预览图表，打开报告可重试。");
function reportRow(entry,index){
  const data=panels(entry.reply).filter(chartable),first=data[0];
  const hint=first?title(first)+(data.length>1?"  +"+(data.length-1):""):
    entry.reply?t("No charts in this report","该报告暂无可用图表"):t("Open saved report","打开已保存的报告");
  let sparks="";
  if(first){
    const {points,max,signed}=values(first);
    if(!signed)sparks=points.slice(0,6).map(({x,i})=>`<i style="height:${x==null?0:percent(x,max)}%;background:${color(x,i)}"></i>`).join("");
  }
  const count=entry.reply?.rows;
  return `<button type="button" class="cvReport" data-cv-entry="${index}">
    <span class="cvDoc">${glyph("reports",21)}</span><span class="cvDesc"><small>${esc(entry.source)}
    ${count!=null?" · "+esc(format(count))+t(" rows"," 行"):""}</small>
    <b>${esc(entry.q)}</b><small>${esc([hint,focusRange(entry.reply)].filter(Boolean).join(" · "))}</small></span>
    <span class="cvSparks" aria-hidden="true">${sparks}</span>${glyph("right",17)}</button>`;
}
function card({entry,item,index,panel},num){
  const chart=item&&values(item);
  const canShare=chart?.share&&chart.points.length<=paint.length;
  const share=canShare&&num%2===1&&display(chart.p,chart.p.value).length<=9;
  const reportNo=String(entry.number??index+1).padStart(2,"0");
  const control=canShare?toggle(["bars","share"],share?"share":"bars"):"";
  return `<article class="cvCard">
    <div class="cvLine"><span class="cvKicker">${t("Report ","报告 ")+esc(reportNo)}</span>${control}</div>
    <button type="button" class="cvOpen" title="${t("Open report","打开报告")}" data-cv-entry="${index}" data-cv-panel="${panel}">
      <b>${item?esc(title(item)):unavailable()}</b>
      <small>${esc([entry.source,item&&caption(item)].filter(Boolean).join(" · "))}</small>
      <span class="cvPreview">${chart?(share?donut(chart):bars(chart)):""}</span>
      <span class="cvFooter"><span class="cvClip">${esc(entry.q)}</span>${glyph("arrow",17)}</span>
    </button></article>`;
}
export function mountCollection(host,view,entries,open){
  const reports=view==="reports";
  const hint=reports?t("Reopen a saved result or use its question for a new analysis.","查阅已保存的结果，或沿用其中的问题继续分析。"):
    t("Compare results across reports. Select a chart to open its report.","并排查看不同报告中的图表，点开即可回到原报告。");
  const placeholder=t("Search questions or files","搜索问题或文件");
  host.innerHTML=`<section class="cvShelf">
    <div class="cvHead cvLine"><div><h1>${reports?t("Reports","分析报告"):t("Charts","图表库")}</h1><p>${hint}</p></div>
    ${reports?`<label class="cvFind">${icon("search")}<input type="search" id="reportQuery"
      placeholder="${placeholder}" aria-label="${placeholder}"></label>`:toggle(["grid","stack"],"grid")}</div>
    <div class="${reports?"cvList":"cvGrid"}"></div></section>`;
  const root=host.querySelector(".cvShelf");
  const list=root.lastElementChild;
  const blank=text=>`<p role="status" class="cvEmpty">${text}</p>`;
  list.addEventListener("click",e=>{
    const button=e.target.closest("[data-cv-entry]");
    if(button)open(entries[Number(button.dataset.cvEntry)],Number(button.dataset.cvPanel||0));
  });
  if(reports){
    const search=root.querySelector("#reportQuery");
    const rows=entries.map((entry,i)=>({html:reportRow(entry,i),search:[entry.q,entry.source].join("\n").toLowerCase()}));
    const draw=()=>{
      const query=search.value.trim().toLowerCase();
      list.innerHTML=rows.filter(r=>r.search.includes(query)).map(r=>r.html).join("")||
        blank(query?t("No matching reports. Try a different question or file.","没有匹配的报告，请换个问题或文件名。"):
          t("No saved reports in this project yet.","当前项目暂无已保存的报告。"));
    };
    search.addEventListener("input",draw);
    draw();
    return;
  }
  const cards=entries.flatMap((entry,index)=>{
    const items=entry.reply?panels(entry.reply).filter(chartable):[null];
    return items.map((item,panel)=>({entry,item,index,panel}));
  });
  if(!cards.length)list.innerHTML=blank(t("No chart data in the available reports.","当前报告没有可用的图表数据。"));
  // One report can contain hundreds of panels. Keep the initial rendering bounded.
  let next=0;
  const more=document.createElement("button");
  more.type="button";more.className="cvMore border";
  function load(){
    const start=next;
    next=Math.min(cards.length,start+18);
    list.insertAdjacentHTML("beforeend",cards.slice(start,next).map((desc,i)=>card(desc,start+i)).join(""));
    if(start)list.children[start].querySelector(".cvOpen").focus();
    more.hidden=next>=cards.length;
    more.textContent=t("More charts","更多图表")+" · "+next+"/"+cards.length;
  }
  more.addEventListener("click",load);
  root.append(more);
  load();
  root.addEventListener("click",e=>{
    const button=e.target.closest("[data-cv-mode]");
    if(!button)return;
    const mode=setMode(button),node=button.closest(".cvCard");
    if(!node){list.classList.toggle("cvStack",mode==="stack");return;}
    const chart=values(cards[Array.from(list.children).indexOf(node)].item);
    node.querySelector(".cvPreview").innerHTML=mode==="share"?donut(chart):bars(chart);
  });
}
