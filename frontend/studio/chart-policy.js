// Presentation only. All decisions operate on one authorized panel at a time.
// Never parse user text as a value, join panels, or mutate the calculation order.
import {t} from "./views.js";

const periods=new Set(["month","quarter","year","future"]);
const parts=/占比|比重|构成|份额|环形图|饼图|\b(?:share(?:s)?|breakdown|composition|proportion(?:s)?|pie chart|doughnut|donut)\b/i;
const ranking=/排名|排行|最高|最低|最多|最少|\b(?:rank\w*|top|lowest|highest|best|worst)\b/i;
const magnitude=x=>x<0n?-x:x;
const additive=new Set(["sales","units","observed_units","profit","gross","net","returns","cost","delivery","storage","inbound","duty","surcharge"]);

// A ranked window is a display slice of a server-side comparison. Never infer
// the population, ranking direction or number tied from the visible rows.
export function itemRanking(p){
  const rank=p?.ranking;
  if(!rank||p.by!=="item"||!["high","low"].includes(rank.order)||
    ![rank.total,rank.shown,rank.ties].every(Number.isSafeInteger)||
    rank.total!==p.groups||rank.shown!==p.rows?.length||rank.shown<1||rank.shown>=rank.total||
    rank.ties<0||rank.ties>rank.total)return null;
  return rank;
}

export function rankingScope(p,limit=Infinity){
  const rank=itemRanking(p);
  if(!rank)return "";
  const {total,order,ties}=rank,shown=Math.min(rank.shown,limit);
  // The server pads a short result with nulls. These are unranked, never zero.
  const observed=p.rows.filter(row=>row[1]!=null).length;
  const low=order==="low";
  const scope=observed<rank.shown?
    t(`${total} products in scope · ${observed} with values · Showing ${shown}`,
      `范围内共 ${total} 款商品 · ${observed} 款有数值 · 展示 ${shown} 款`):
    t(`Compared all ${total} products in scope · Showing ${low?"bottom":"top"} ${shown}`,
      `已比较范围内全部 ${total} 款商品 · 展示${low?"后":"前"} ${shown} 款`);
  return scope+(ties>1?t(` · ${ties} tied for ${low?"lowest":"highest"}`,` · ${ties} 款并列${low?"最低":"最高"}`):"");
}

// Coordinates use bounded ratios only. Calendar spacing is measured in the
// reported period units. An absent period must break the line.
function period(by,key){
  if(by==="year")return /^\d{4}$/.test(key)?Number(key):null;
  if(by==="quarter"){
    const m=/^(\d{4})[ -]Q([1-4])$/.exec(key);
    return m?4*Number(m[1])+Number(m[2])-1:null;
  }
  const m=/^(\d{4})-(0[1-9]|1[0-2])$/.exec(key);
  return m?12*Number(m[1])+Number(m[2])-1:null;
}

export function recommend(p,question="",order="",labelFor=(_,key)=>key){
  const digits=x=>String(x).split(".")[1]?.length||0;
  const scale=Math.max(digits(p.value),...p.rows.map(row=>digits(row[1])));
  const exact=x=>{
    if(x==null)return null;
    const [integer,part=""]=String(x).split(".");
    return BigInt(integer+part.padEnd(scale,"0"));
  };
  const time=periods.has(p.by);
  const points=p.rows.map(([key,raw,n,v,d],i)=>({name:labelFor(p,key),raw,n,v,d,
    x:exact(raw),i,slot:time?period(p.by,key):null}));
  const complete=points.length===p.groups&&new Set(points.map(a=>a.name)).size===points.length;
  const dated=time&&complete&&points.every(a=>a.slot!==null)&&
    new Set(points.map(a=>a.slot)).size===points.length;
  const rank=itemRanking(p);
  const low=rank?rank.order==="low":order==="low"||p.change==="down"||/^(mae_|wape_)/.test(p.metric);
  if(dated)points.sort((a,b)=>a.slot-b.slot);
  else if(!time&&p.by!=="band"){
    points.sort((a,b)=>a.x===b.x?a.i-b.i:a.x===null?1:b.x===null?-1:(a.x<b.x)===low?-1:1);
  }
  const observed=points.filter(a=>a.x!==null);
  const max=observed.reduce((m,a)=>m>magnitude(a.x)?m:magnitude(a.x),0n);
  const total=exact(p.value);
  const share=!time&&additive.has(p.metric)&&!p.change&&!p.rate&&complete&&points.length>1&&total>0n&&
    points.every(a=>a.x!==null&&a.x>=0n&&a.d==null&&a.name!=="∅")&&observed.reduce((s,a)=>s+a.x,0n)===total;
  const canShare=share&&points.length<=6&&points.every(a=>a.x>0n&&1000n*a.x>=total);
  const canLine=dated&&observed.length>=2;
  const gaps=canLine&&(points.length!==observed.length||points.at(-1).slot-points[0].slot+1!==points.length);
  const signed=observed.some(a=>a.x<0n);
  const shareRequested=parts.test(question)&&!ranking.test(question);
  const kind=points.length===1?"value":canLine?"line":canShare&&shareRequested?"share":"bars";
  const reason=kind==="value"?t("One result. No comparison is available.","仅有一个结果，无法比较。"):
    kind==="line"?gaps?t("Breaks mark missing periods or values.","缺失的时期或数值以断点表示。"):
      t("Periods are spaced in calendar order.","按日历间隔展示各期变化。"):
    kind==="share"?t("These groups add up to the verified total.","各组数值相加与总计一致。"):
    time?t("The available periods do not support a continuous trend.","现有时间记录不足以绘制可靠趋势。"):
    shareRequested&&rank?t("Only part of the ranking is shown. Bars compare values.","图表只展示部分商品，条形表示数值。"):
    shareRequested&&!share?t("A valid total for shares could not be verified.","无法核实占比所需的合计，改用条形图。"):
    signed?t("Values extend from zero in both directions.","从零点向两侧比较正负值。"):
    low?t("Compare groups from the smallest value.","从最低值开始比较各组。"):
    t("Compare the values across groups.","按数值大小对比各组。");
  return {p,points,observed,max,total,share,signed,low,kind,reason,gaps,dated,
    choices:[...(canLine?["line"]:[]),points.length===1?"value":"bars",...(canShare?["share"]:[])]};
}

export function geometry({points,observed}){
  const lo=observed.reduce((a,b)=>b.x<a.x?b:a);
  const hi=observed.reduce((a,b)=>b.x>a.x?b:a);
  const span=hi.x-lo.x,first=points[0].slot,last=points.at(-1).slot;
  const y=x=>span?100-Number(100000n*(x-lo.x)/span)/1000:50;
  let previous=null;
  const coordinates=observed.map(point=>{
    const left=100*(point.slot-first)/(last-first);
    const top=y(point.x),move=previous===null||point.slot!==previous+1;
    previous=point.slot;
    return {point,left,top,move};
  });
  return {lo,hi,coordinates,zero:lo.x<0n&&hi.x>0n?y(0n):null};
}
