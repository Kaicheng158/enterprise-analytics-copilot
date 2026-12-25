import {esc,t} from "./views.js";
import {pricingField} from "./table-labels.js";

const families={
  lines:["Order lines","订单明细"],amount:["Sales","销售金额"],list:["Pricing and costs","价格与成本"],
  audience:["Volume drivers","销量因素"],declared:["Product values","商品申报价值"],
  delivery:["Delivery","配送"],storage:["Storage","仓储"],inbound:["Shipping","运输"]
};
const kinds={
  recommended:["Suggested","推荐"],reference:["Notes or summary","说明或汇总"],
  ambiguous:["Check scope","请核对范围"],unknown:["Unrecognized","待确认"]
};
const fields={
  client:["Customer ID","客户编号"],order:["Order ID","订单号"],date:["Date","日期"],
  price:["Unit price","单价"],amount:["Sales","销售额"],units:["Quantity","数量"],
  group:["Region","地区"],item:["Product","商品"],segment:["Segment","客群"],category:["Category","品类"],
  list:["List price","标价"],audience:["Users","用户数"],basket:["Items per order","每单件数"],
  frequency:["Frequency","频次"],conversion:["Conversion","转化率"],age:["Age","年龄"],
  score:["Rating","评分"],carrier:["Carrier","承运商"],shipment:["Shipment","运单"],
  mode:["Transport","运输方式"],dispatch:["Delivery ID","配送编号"],stock:["Stock ID","库存编号"],
  reported_unit_cost:["Unit cost","单位成本"],discount:["Discount","折扣"],expense:["Cost","成本"],
  ...Object.fromEntries(Object.entries(families).filter(([key])=>!["amount","list","audience"].includes(key)))
};
const field=k=>{
  const name=k.replace(/\d+$/,"");
  return fields[name]?t(...fields[name]):pricingField(k)||k;
};
const count=n=>Number(n).toLocaleString(document.documentElement.lang);
const intent=[
  [/客户|顾客|复购|留存|会员|customer|buyer|retention|repeat purchas/i,"client"],
  [/订单|客单价|order|basket|\baov\b/i,"order"],
  [/运费|运输|关税|shipping|freight|tariff/i,"inbound"],
  [/库存|仓储|warehouse|storage|inventory/i,"storage"],
  [/配送|承运|delivery|carrier/i,"delivery"],
  [/折扣|成本|利润|discount|profit|cost/i,"list"],
  [/转化|流量|访客|conversion|traffic|visitor/i,"audience"]
];

// A question may narrow an ambiguous choice. It never changes a checkbox.
export function hintIndex(s,question){
  const q=question.trim().normalize("NFKC").toLowerCase();
  if(!q||!s.suggestions)return -1;
  const options=s.suggestions.map((p,i)=>({...p,i})).filter(p=>p.kind==="ambiguous");
  const named=options.filter(p=>{
    const name=s.sheets[p.i].trim().normalize("NFKC").toLowerCase();
    return name.length>=2&&q.includes(name);
  });
  if(named.length)return named.length===1?named[0].i:-1;
  const keys=intent.filter(([regex])=>regex.test(q)).map(([,k])=>k);
  const matches=options.filter(p=>keys.length&&keys.every(k=>p.fields.includes(k)));
  return matches.length===1?matches[0].i:-1;
}

export function overlap(s,indexes){
  const groups=indexes.map(i=>s.suggestions?.[i].family).filter(k=>k&&k!=="unknown")
    .map(k=>["amount","list","lines"].includes(k)?"sales":k);
  return groups.length!==new Set(groups).size;
}

export function picker(s){
  const list=s.sheets.map((name,i)=>{
    const p=s.suggestions?.[i]||{kind:"unknown",fields:[]};
    const family=families[p.family];
    const why=family?[t(...family),...p.fields.slice(0,3).map(field)].join(" · "):"";
    return `<label><input type="checkbox" value="${i}" ${p.kind==="recommended"?"checked":""}>
      <span><b>${esc(name)}</b>${why?`<small>${esc(why)}</small>`:""}</span>
      <em class="${p.kind}">${t(...kinds[p.kind])}</em></label>`;
  });
  const suggested=s.suggestions?.filter(p=>p.kind==="recommended").length||0;
  return `<details id="sheetPicker" ${suggested?"":"open"}>
    <summary><span id="sheetCount"></span><span>${t("Review","查看详情")}</span></summary>
    <p>${t("Choose up to 8 source sheets. Check that their rows do not overlap.","最多选择 8 张原始表，请确认数据范围没有重叠。")}</p>
    <div class="sheetOptions">${list.join("")}</div></details>
    <small id="sheetHint" role="status"></small>
    <button type="button" class="primary" id="readTables" aria-describedby="sheetHint">${t("Import selected sheets","导入所选表")}</button>`;
}

export function review(s){
  const q=s.quality;
  return `<section class="qualityReview" aria-labelledby="reviewTitle">
    <h3 id="reviewTitle">${t("Review before analysis","分析前请确认")}</h3>
    <p>${t("Your original file stays unchanged.","仅应用于本次分析，原文件保持不变。")}</p>
    ${q.incomplete?`<label><input type="checkbox" id="excludeIncomplete">
      <span>${t(`Exclude ${count(q.incomplete)} ${q.incomplete===1?"row":"rows"} missing required values`,`排除 ${count(q.incomplete)} 行缺少必填值的记录`)}
      <small>${t("These rows cannot be calculated. You can also upload a corrected file.","这些行无法计算，也可以补齐后重新上传。")}</small></span></label>`:""}
    ${q.duplicates?`<label><input type="checkbox" id="removeCopies">
      <span>${t(`Remove ${count(q.duplicates)} extra ${q.duplicates===1?"copy":"copies"}`,`移除 ${count(q.duplicates)} 行完全重复的副本`)}
      <small>${t("All columns match. Leave unchecked to keep every occurrence, including repeated purchases.","所有列均相同。若可能是多次真实购买，请保持未勾选，保留全部记录。")}</small></span></label>`:""}
    <small id="retained" role="status"></small>
    <button id="applyCleaning" class="primary" type="button"></button></section>`;
}

export function qualitySummary(s,label,expanded=false){
  const q=s.quality;
  if(!q)return "";
  const excluded=s.excluded||[];
  const rows=[
    [t("Rows scanned","检查的数据行"),q.total],
    [t("Blank rows skipped","跳过空白行"),q.blanks],
    [t("Cells trimmed","去除首尾空格的单元格"),q.trimmed],
    [t("Rows with missing values","含缺失值的行"),q.missingRows],
    ...Object.entries(q.fields).map(([k,n])=>[t("Missing · ","缺失 · ")+field(k),n]),
    [t("Required values missing","必填值缺失行"),q.incomplete],
    [t("Extra copies","完全重复的副本"),q.duplicates]
  ];
  if(s.stage==="ready")rows.push([t("Rows excluded by choice","经确认排除的行"),excluded.reduce((n,k)=>n+q[k],0)],
    [t("Rows used","用于分析的行"),s.rows,true]);
  const issues=Object.entries(s.issues||{}).filter(([,n])=>n>0);
  return `<details class="qualitySummary" ${expanded?"open":""}>
    <summary>${t("Data checks","数据检查")}<span>${q.missingRows||q.duplicates||issues.length?t("View findings","查看发现"):t("Checked","已检查")}</span></summary>
    <small>${s.selected.map(esc).join(" · ")}</small>
    <dl>${rows.map(([key,n,used])=>`<div><dt${used?' class="usedRows"':""}>${esc(key)}</dt><dd>${count(n)}</dd></div>`).join("")}</dl>
    ${issues.map(([k,n])=>`<p>${esc(label(k))} (${count(n)})</p>`).join("")}
    <small>${t("Missing values cover recognized fields. Duplicate checks compare complete rows within each sheet, excluding formulas.","缺失值按识别的字段统计。仅在同一张表中比对完整行，含公式的行不参与去重。")}</small></details>`;
}

export function scopeWarning(s,question){
  const q=s.quality;
  if(!q?.idGaps)return "";
  const gaps=k=>q.idGaps[k]-(s.excluded.includes("duplicates")?q.duplicateGaps[k]:0);
  const customer=intent[0][0].test(question),order=intent[1][0].test(question);
  const affected=[];
  if((customer||order)&&gaps("client"))affected.push([field("client"),gaps("client")]);
  if((customer||order)&&gaps("order"))affected.push([field("order"),gaps("order")]);
  if(!affected.length)return "";
  return `<section id="scopeReview" class="qualityReview" role="status">
    <h3>${t("Check the counting method","确认统计范围")}</h3>
    ${affected.map(([name,n])=>`<p>${t(`${name} is missing in ${count(n)} of ${count(s.rows)} rows.`,`${count(s.rows)} 行中有 ${count(n)} 行缺少${name}。`)}</p>`).join("")}
    <p>${t("Totals retain eligible sales. Customer and order calculations require identifiable records, so some metrics may be unavailable.","销售总额仍包含符合条件的销售记录。客户和订单计算依赖可识别的记录，部分指标可能无法提供。")}</p>
    <button type="button" id="scopeContinue" class="primary">${t("Continue with this scope","按此范围继续")}</button>
    <button type="button" id="scopeCancel">${t("Edit question","修改问题")}</button></section>`;
}
