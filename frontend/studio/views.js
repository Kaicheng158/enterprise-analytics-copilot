import {icon} from "./art.js";

export const $ = id => document.getElementById(id);
export const esc = s => String(s).replaceAll("&","&amp;").replaceAll("<","&lt;")
  .replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
export const t = (en,cn) => document.documentElement.lang==="zh-CN" ? cn : en;
export const button = (action,content,cls="",i="",label="",disabled=false) =>
  `<button type="button" data-action="${action}" data-i="${esc(i)}" class="${cls}"
    ${label ? `title="${esc(label)}" aria-label="${esc(label)}"` : ""} ${disabled?"disabled":""}>${content}</button>`;
export const file = s => `${s.filename} · V${s.version}`;
export const title = k => ({
  trend:t("Monthly sales trend","月度销售趋势"), regions:t("Regional breakdown","地区销售构成"),
  heat:t("Sales heatmap","地区销售热力图"), rank:t("Regional ranking","地区销售排名"),
  versions:t("Revision comparison","销售额版本对比")
})[k];
export const scope = (s,f) => s.months[f.m]+" · "+(s.regions[f.r]??t("All regions","全部地区"));
export const money = x => {
  const v=BigInt(x), n=v<0n?-v:v;
  return (v<0n?"-":"")+(n/100n).toLocaleString("en-US")+"."+String(n%100n).padStart(2,"0");
};
const signed = x => (x>0?"+":"")+money(x);
const sum = xs => xs.reduce((a,b)=>a+b,0n);
const abs = x => x<0n?-x:x;
const pct = (a,b) => b>0n ? (a<0n?"-":"")+money((abs(a)*10000n+b/2n)/b)+"%" : t("N/A","不适用");
const extremes = (items,x,high=true) => {
  const best=items.reduce((a,b)=>(high?x(b)>x(a):x(b)<x(a))?b:a);
  return items.filter(a=>x(a)===x(best));
};
export const series = (s,r) => r<0?s.totals.map(BigInt):s.values.map(row=>BigInt(row[r]));
const pair = sources => [...sources].sort((a,b)=>a.version-b.version);
const ranked = (s,m) => s.regions.map((name,i)=>({name,i,x:BigInt(s.values[m][i])}))
  .sort((a,b)=>Number(b.x-a.x));
const focusEq = (a,b) => a.kind===b.kind && a.r===b.r && a.m===b.m && a.topic===b.topic;
export const pinIndex = (doc,i,f) => doc.pins.findIndex(p=>p.index===i && focusEq(p.focus,f));

export function describe(sources,f) {
  const [s]=sources, {m,r,kind}=f, ys=series(s,r), x=ys[m], y=ys[m-1];
  const unit=s.currency+" ", label=scope(s,f), months=s.months;
  if (kind==="versions") {
    const [old,now]=pair(sources), a=series(old,r), b=series(now,r);
    const changed=months.filter((d,i)=>a[i]!==b[i]);
    return [`${label} · V${old.version} ${unit}${money(a[m])} → V${now.version} ${money(b[m])} (${signed(b[m]-a[m])})`,
      t("Revised months","有修订的月份")+" · "+(changed.join(", ")||t("None","无"))+
      t(". A revision is not business growth.","。版本差额不代表业务增长。")];
  }
  let line=label+" · "+unit+money(x);
  line+=m ? ` · ${t("MoM","环比")} ${signed(x-y)} (${pct(x-y,y)})` : t(" · No previous month"," · 无前月");
  let detail=[];
  if(kind==="trend") {
    const ids=ys.map((_,i)=>i);
    const fmt=ii=>ii.map(i=>months[i]).join(", ");
    const hi=extremes(ids,i=>ys[i]), lo=extremes(ids,i=>ys[i],false);
    const swing=extremes(ids.slice(1),i=>abs(ys[i]-ys[i-1]));
    detail.push(t("Period total ","全期合计 ")+unit+money(sum(ys)),
      t("Peak ","最高 ")+fmt(hi)+" ("+money(ys[hi[0]])+")",
      t("Low ","最低 ")+fmt(lo)+" ("+money(ys[lo[0]])+")",
      t("Largest absolute movement ","最大绝对变化 ")+swing.map(i=>months[i]+" "+signed(ys[i]-ys[i-1])).join(", "));
  } else if(kind==="heat") {
    const all=s.values.flatMap((row,j)=>row.map((v,i)=>({x:BigInt(v),name:months[j]+" "+s.regions[i]})));
    detail.push(t("Peak cells ","最高单元 ")+extremes(all,d=>d.x).map(d=>d.name+" "+money(d.x)).join(", "));
  } else if(kind==="rank") {
    const sorted=ranked(s,m);
    line+=" · "+t("Leading ","领先 ")+sorted.filter(d=>d.x===sorted[0].x).map(d=>d.name).join(", ");
    detail.push(sorted.map(d=>d.name+" "+money(d.x)).join(" · "));
  }
  if(kind==="regions" || r>=0 || f.topic==="investigate"){
    const total=BigInt(s.totals[m]);
    if(r>=0) detail.push(t("Share ","占比 ")+pct(x,total));
    if(kind==="regions" && r<0) detail.push(t("Shares ","各区占比 ")+ranked(s,m).map(d=>d.name+" "+pct(d.x,total)).join(", "));
    if(m && s.regions.length){
      const changes=ranked(s,m).map(d=>({...d,x:d.x-BigInt(s.values[m-1][d.i])})).sort((a,b)=>Number(a.x-b.x));
      const down=changes.filter(d=>d.x<0n && d.x===changes[0].x);
      if(kind==="regions") line+=" · "+(down.length?t("Largest drag ","最大拖累 ")+down.map(d=>d.name+" "+signed(d.x)).join(", "):t("No negative contribution","没有负贡献"));
      detail.push(t("Total change ","总体变化 ")+signed(total-BigInt(s.totals[m-1]))+" = "+
        changes.map(d=>d.name+" "+signed(d.x)).join(" / ")+t(". Contributions do not establish cause.","。贡献不代表因果。"));
    }
  }
  if(f.topic==="formula" && m) detail.push(`(${money(x)} − ${money(y)}) ÷ ${money(y)} = ${pct(x-y,y)}`);
  if(f.topic==="investigate") detail.push(t("Check revisions and reconcile order counts, returns and price before inferring causes.",
    "先复核修订，再查订单数、退货和单价。仅凭此表不能推断原因。"));
  return [line,detail.join(" · ")];
}

const colors=["#4f79a9","#eb996c","#71b7b0","#9988c5","#d76779"];
const color=i=>colors[i]||`hsl(${i*137.51%360} 58% 48%)`;
const act=(m,r)=>`${m}:${r}`;
function heat(s,f,staticView) {
  const values=s.values.flat().map(Number), min=Math.min(...values), max=Math.max(...values);
  const header=s.months.map(d=>`<small>${d}</small>`).join("");
  const rows=s.regions.map((n,i)=>`<strong>${esc(n)}</strong>`+s.months.map((d,m)=>{
    const v=s.values[m][i], u=(Number(v)-min)/(max-min||1);
    const bg=`hsl(${175+52*u} 68% ${95-53*u}%)`;
    return `<button data-action="cell" data-i="${act(m,i)}" ${staticView?"disabled":""}
      aria-label="${esc(n)} ${d} ${money(v)}" class="${f.m===m&&f.r===i?"selected":""}"
      style="color:${u>.59?"white":"#16274a"};background:${bg}">${money(v)}</button>`;
  }).join("")).join("");
  return `<div class="heat" style="grid-template-columns:auto repeat(${s.months.length},minmax(64px,1fr))"><span></span>${header}${rows}</div>`;
}
function bars(s,f,staticView) {
  const rows=ranked(s,f.m), max=Math.max(1,...rows.map(d=>Number(abs(d.x))));
  return rows.map(d=>`<button class="rankRow" data-action="cell" data-i="${act(f.m,d.i)}" ${staticView?"disabled":""}>
    <span class="between"><span>${esc(d.name)}</span><b>${money(d.x)}</b></span>
    <span class="bar"><i style="background:${d.x<0n?"#e27a65":color(d.i)};width:${100*Number(abs(d.x))/max}%"></i></span></button>`).join("");
}

function svg(sources,f,staticView) {
  const [s]=sources, compare=f.kind==="versions", stack=f.kind==="regions";
  const [a,b]=compare?pair(sources):[null,s];
  const ys=series(b,f.r).map(Number), other=a?series(a,f.r).map(Number):[];
  const rows=s.values.map(row=>row.map(Number));
  const bounds=stack?rows.flatMap(row=>[1,-1].map(sign=>row.reduce((z,v)=>z+sign*Math.max(0,sign*v),0))):[...ys,...other];
  const lo=Math.min(0,...bounds), hi=Math.max(0,...bounds)||1;
  const n=ys.length, narrow=globalThis.innerWidth<=689;
  const w=Math.max(narrow?290:615,85+n*30), step=(w-80)/n;
  const tick=Math.ceil(58/step);
  const X=i=>70+step*(i+.5), Y=v=>42+(hi-v)*193/(hi-lo);
  const text=(x,y,label,fill="#657697",align="middle")=>
    `<text x="${x}" y="${y}" font-size="11" fill="${fill}" text-anchor="${align}">${esc(label)}</text>`;
  let marks=`<rect x="${X(f.m)-.47*step}" y="28" width="${step*.94}" height="214" fill="#eef3ff" rx="7"/>`;
  for(let i=0;i<=4;i++){
    const v=lo+(hi-lo)*i/4;
    marks+=text(63,Y(v)+4,(v/100).toLocaleString("en-US",{notation:"compact",maximumFractionDigits:2}),undefined,"end")
      +`<path d="M70 ${Y(v)}H${w}" stroke="#e6ecf7"/>`;
  }
  if(stack) rows.forEach((row,m)=>{
    let pos=0,neg=0;
    row.forEach((v,i)=>{
      const from=v<0?neg:pos;
      if(v<0) neg+=v; else pos+=v;
      marks+=`<rect x="${X(m)-step*.34}" y="${Y(from+Math.max(v,0))}" width="${step*.68}"
        height="${Math.abs(Y(from)-Y(from+v))}" rx="2" fill="${color(i)}" opacity="${f.r<0||i===f.r?1:.3}"/>`;
    });
  });
  else {
    const line=arr=>arr.map((v,i)=>(i?"L":"M")+X(i)+" "+Y(v)).join(" ");
    const avg=Y(ys.reduce((a,b)=>a+b)/n);
    marks+=`<path d="${line(ys)} L${X(n-1)} ${Y(0)} H${X(0)} Z" fill="url(#shade)"/>
      <path d="${compare?line(other):"M70 "+avg+" H"+w}" stroke="${compare?"#93a4c0":"#12a699"}" stroke-width="2" stroke-dasharray="6 5" fill="none"/>
      <path d="${line(ys)}" stroke="#527eaf" stroke-width="3" fill="none" stroke-linejoin="round"/>`;
    ys.forEach((v,i)=>{marks+=`<circle cx="${X(i)}" cy="${Y(v)}" r="${f.m===i?6:4}" fill="${f.m===i?"#527eaf":"white"}" stroke="#527eaf" stroke-width="2"/>`;});
  }
  const tag=money(series(b,f.r)[f.m]), width=tag.length*8+18, x=Math.min(w-width/2,Math.max(width/2,X(f.m)));
  marks+=`<rect x="${x-width/2}" y="4" width="${width}" height="25" rx="7" fill="#192f54"/>`+text(x,21,tag,"white");
  marks+=s.months.map((d,i)=>`<g ${staticView?"":`role="button" tabindex="0" data-action="cell" data-i="${act(i,f.r)}"`}
    aria-label="${d} ${money(series(b,f.r)[i])}">${text(X(i),257,(i-f.m)%tick===0?d:"",i===f.m?"#396998":undefined)}
    <rect x="${X(i)-step/2}" width="${step}" height="262" fill="transparent"><title>${esc(describe(sources,{...f,m:i})[0])}</title></rect></g>`).join("");
  return `<svg class="chart" viewBox="0 0 ${w} 266" style="min-width:${w}px">${marks}</svg>`;
}

export function chart(sources,f,staticView=false) {
  const [s]=sources, [old,now]=pair(sources);
  const hints={
    heat:t("Darker cells mean higher sales. Select a cell to investigate.","颜色越深销售额越高，点选色块继续追问。"),
    rank:t("Sorted by sales. Equal amounts are tied.","按当月销售额排序，同额并列。"),
    regions:s.regions.map((n,i)=>`<span><i class="dot" style="background:${color(i)}"></i>${esc(n)}</span>`).join(" "),
    trend:t("Monthly sales · Dashed line shows the full-period mean","月销售额 · 虚线为全期月均"),
    versions:now?`V${old.version} ${t("dashed","虚线")} / V${now.version} ${t("solid","实线")}`:""
  };
  const plot=f.kind==="rank"?bars(s,f,staticView):f.kind==="heat"?heat(s,f,staticView):svg(sources,f,staticView);
  return `<div class="legend">${hints[f.kind]} · ${esc(s.currency)}</div><div class="plot" data-focus="${f.m}">${plot}</div>`;
}

export function periodPanel(s,f) {
  if(f.kind!=="trend"||!s.reviews)return "";
  const review=s.reviews[String(f.r)];
  if(!review||review.revision!==s.id||review.task!==s.task||review.region!==f.r||
    review.months.join()!==s.months.join())throw Error("Evidence mismatch");
  const heading=t("Full-period review","全期调查")+" · "+s.months[0]+" → "+s.months.at(-1)+
    " · "+(s.regions[f.r]??t("All regions","全部地区"))+" · V"+s.version;
  const summary={
    short:t("Fewer than six months. Evidence is insufficient for screening.","少于六个月，证据不足以筛查异常。"),
    gap:t("Missing months. Check coverage first.","月份缺失，请先核对覆盖范围。"),
    quiet:t("No monthly change reached the threshold. Other risks may remain.","没有月变动达到筛查线，不能据此排除其他风险。"),
    repeat:t("All flagged changes have a similar calendar pattern. Check seasonality before escalating.",
      "全部候选均有跨年同月反例，先核对季节性。"),
    candidate:t("Changes worth checking","建议核查的月变动")
  }[review.status];
  const period=i=>s.months[i-1]+" → "+s.months[i];
  const names=review.hits.map(h=>s.months[h.index]).join(", ");
  const items=review.hits.map(h=>{
    const pieces=[period(h.index)+" · "+s.currency+" "+signed(BigInt(h.delta))];
    if(h.echo.length)pieces.push(t("Similar movement","相似变化")+" · "+h.echo.map(j=>
      period(j)+" "+signed(series(s,f.r)[j]-series(s,f.r)[j-1])).join(", "));
    if(h.parts)pieces.push(h.parts.map((x,i)=>s.regions[i]+" "+signed(BigInt(x))).join(" / ")+
      t(" · Check contributions and original rows. Contributions do not establish cause."," · 核对各项贡献与原行。"));
    if(h.next!==undefined)pieces.push((h.reversed?t("Direction reversed","方向反转"):t("Next change","后续变化"))+
      " · "+s.months[h.index+1]+" "+signed(BigInt(h.next)));
    if(!h.parts&&!h.echo.length&&h.next===undefined)pieces.push(t("No later observation. Check the source rows.","暂无后续观测，请核对原行。"));
    return "<li>"+esc(pieces.join(" · "))+"</li>";
  }).join("");
  const method=t("Nonzero change at least 3× median absolute change and 10% of median absolute sales. ",
    "非零月变动同时达到绝对月变动中位数的 3 倍和销售额绝对值中位数的 10%。");
  const caution=t("Same-direction changes a year apart within 20% of the larger size suggest a pattern. Seasonality and cause remain unproven.",
    "相隔一年同月同向且幅度差不超过较大值的 20% 视为反例，不能据此认定季节性或因果。");
  return `<section class="periodReview"><small>${esc(heading)}</small><p><strong>${esc(summary)}</strong>
    ${esc(names)}</p>${review.cutoff?`<details ${f.topic==="counter"?"open":""}><summary>${t("Check evidence","展开复核")} · ${esc(s.currency)} ${money(review.cutoff)}</summary>
    <p>${method}${caution}</p>${items?"<ol>"+items+"</ol>":""}</details>`:""}</section>`;
}

export function board(data,view,preview) {
  const {sources,doc}=data,[s]=sources, work=view==="work",read=view==="history";
  const i=work?doc.cursor:0, f=preview || (work?doc.focus:doc.logs[0].focus);
  const ids=doc.logs.flatMap((l,i)=>l.focus?[i]:[]), pos=ids.indexOf(i);
  const p=pinIndex(doc,i,f), [old,now]=pair(sources), compare=f.kind==="versions";
  const xs=series(s,f.r), m=f.m;
  const x=compare?series(now,f.r)[m]:xs[m], y=compare?series(old,f.r)[m]:xs[m-1];
  const tools=`<div class="row tools">${button("jump","←","",ids[pos-1],t("Previous","上一张"),pos===0)}
    ${button("rounds",`${pos+1} / ${ids.length}　⌄`,"","",t("All rounds","全部探索"))}
    ${button("jump","→","",ids[pos+1],t("Next","下一张"),pos===ids.length-1)}</div>`;
  const amount=compare?signed(x-y):money(x);
  const month=`<select id="month" aria-label="${t("Month","月份")}">${s.months.map((d,j)=>`<option value="${j}" ${j===m?"selected":""}>${d}</option>`).join("")}</select>`;
  return `<div class="surface"><div class="between wrap"><span class="stickyTitle">${work?esc(file(s)):t("Initial analysis","初始分析")}</span>
    ${work?tools:""}${read?"":button(p<0?"pin":"remove",p<0?t("＋ Pin to report","＋ 固定到报告"):t("✓ Pinned","✓ 已固定"),"link",p)}</div>
    <div class="between wrap"><h1>${title(f.kind)}</h1>${month}</div>
    <div class="row wrap"><strong class="big">${esc(s.currency)} ${amount}</strong><div><small>${esc(scope(s,f))}
    ${compare?` · V${now.version} − V${old.version}`:""}</small>
    ${y===undefined?"":`<div class="${x>=y?"good":"bad"}">${compare?t("Revision","修订"):t("MoM","环比")} ${pct(x-y,y)}</div>`}</div></div>
    ${chart(sources,f)}${periodPanel(s,f)}<div class="summary">${esc(describe(sources,f)[0])} ${button("proof",t("View evidence","查看依据"),"link")}</div></div>`;
}

export const errorText = code => ({
  time:t("Specify one month as YYYY-MM within the data.","请用 YYYY-MM 指定数据内的一个月份。"),
  scope:t("Try monthly sales, an exact region, a heatmap or a revision comparison. Other metrics and forecasts are unavailable.",
    "请问月销售额、表内地区、热力图或版本比较。无法分析其他指标或预测。"),
  region:t("This revision has no region column.","此修订没有地区列。"),
  alignment:t("Use distinct revisions of one dataset with identical months, regions and currency.","请选择月份、地区和币种对齐的同一数据集不同修订。"),
  coverage:t("Check for missing months or regions. Consecutive complete months are required.","请核对缺月或缺失地区，需要连续、完整的月份。"),
  schema:t("Use complete consecutive months with one row per region and month.","请用连续完整月份，每月每地区一行。"),
  capacity:t("Over 200 cells. No partial chart was produced.","超过 200 个单元，未截断出图。"),
  limit:t("Round limit reached. Start another analysis.","已达轮次上限，请新建分析。"),
  incomplete:t("Task incomplete. Verify the revision before retrying.","任务未完成，请先核验修订。"),
  upload:t("Check the file, name and column order. Re-select to try again.","请核对文件、名称和列顺序后重选。"),
})[code]||t("Access, state or evidence changed. Reopen from Data files or Analysis history before retrying.",
  "授权、状态或证据有变化。请先从“数据文件”或“分析记录”重新打开。");

export function conversation(data,readonly=false) {
  return data.doc.logs.map((l,i)=>{
    const [line,more]=l.focus?describe(data.sources,l.focus):[errorText(l.reason)];
    return `<div class="user">${esc(l.q)}</div><div class="bot" id="log${i}"><div class="answer">${esc(line)}</div>
      ${l.focus?periodPanel(data.sources[0],l.focus):""}
      ${more?`<details><summary>${t("Details","详细解读")}</summary>${esc(more)}</details>`:""}
      ${readonly&&l.focus?chart(data.sources,l.focus,true):""}${l.focus&&!readonly?button("jump",icon("chart",14)+title(l.focus.kind)+" ↗","jump "+(data.doc.cursor===i?"current":""),i):""}</div>`;
  }).join("");
}

export function report(data,read=false) {
  const {doc,sources}=data;
  return `<div class="reportGrid">${doc.pins.map(({index,focus},i)=>`<article class="card">
    <div class="between"><strong>${title(focus.kind)}</strong>${read?"":button("remove",t("Remove","移除"),"link",i)}</div>
    <small>${esc(doc.logs[index].q)}</small>${chart(sources,focus,true)}
    ${periodPanel(sources[0],focus)}
    <p>${esc(describe(sources,focus).join(" · "))}</p>${read?"":button("restore",t("Back to this result","回到这次探索")+" ↗","link",i)}</article>`).join("") ||
    `<div class="card">${t("Pin results from Insights or Explore to build a report.","在洞察或探索中固定结果，即可生成报告。")}</div>`}</div>`;
}

export const norm = value => String(value).toLowerCase().replace(/[\s,，$]/g,"");
export function evidence(data,words=[]) {
  const td=(v,line)=>`<td class="${words.some(w=>w&&norm(money(v)).includes(w))?"match":""}">${money(v)}${line?` <small>#${line}</small>`:""}</td>`;
  return data.sources.map(s=>`<h3>${esc(file(s))} · ${esc(s.currency)}</h3>
    <small>${t("# source row · Month change = current − previous. Rate = change / positive previous.",
    "# 原始行号 · 环比差额 = 当月 − 上月，环比率 = 差额 ÷ 正数上月值。")}</small>
    <div class="tableWrap"><table><thead><tr><th>${t("Month","月份")}</th>
    ${s.regions.map(n=>`<th>${esc(n)}</th>`).join("")}<th>${t("Total","合计")}</th></tr></thead>
    <tbody>${s.months.map((d,m)=>`<tr><th>${d}</th>${s.regions.map((n,i)=>td(s.values[m][i],s.lines[m][i])).join("")}${td(s.totals[m],s.regions.length?null:s.lines[m][0])}</tr>`).join("")}</tbody></table></div>
    <details><summary>${t("Source and receipts","来源与回执")}</summary><code>${esc(["ID "+s.id,"SHA-256 "+s.source,t("Normalized ","规范化 ")+s.normalized,t("Task ","任务 ")+s.task,...s.receipts.map((v,i)=>t("Receipt ","回执 ")+(i+1)+" "+v)].join("\n"))}</code></details>`).join("");
}
