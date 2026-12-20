import {$,esc,t} from "./views.js";

// Mirrored from the server-owned policy. A contract test detects drift.
import policy from "./header-policy.json" with {type:"json"};

function words(name){
  const exact=pattern=>new RegExp("^(?:"+pattern+")$");
  const code=exact(policy.compact_code), compound=exact(policy.word+'+');
  const roles=word=>compound.test(word)?word.match(new RegExp(policy.word,"g")).join(" "):word;
  return (name||"").normalize("NFKC").replace(new RegExp(policy.acronym,"g"),"$1 ").replace(/([a-z])([A-Z])/g,"$1 $2")
    .toLowerCase().replace(/[a-z]+/g,token=>{
      if(code.test(token.slice(0,3))&&compound.test(token.slice(3)))
        return token.slice(0,3)+" "+roles(token.slice(3));
      if(code.test(token.slice(-3))&&compound.test(token.slice(0,-3)))
        return roles(token.slice(0,-3))+" "+token.slice(-3);
      return roles(token);
    }).trim();
}

function header(name){
  const text=words(name);
  const keys=rules=>Object.keys(rules).filter(key=>new RegExp(rules[key]).test(text));
  const roles=keys(policy.roles),units=keys(policy.units);
  const unknown=Array.from(text.matchAll(new RegExp(policy.code,"g"))).some(
    ([,a,b])=>!policy.ordinary.includes(a||b))||
    Array.from((name||"").normalize("NFKC").matchAll(new RegExp(policy.prefix,"g")))
      .some(([,code])=>!policy.ordinary.includes(code.toLowerCase()));
  const symbol=text.includes("$")?"USD":text.includes("¥")?"CNY":"";
  let issue="";
  if(new RegExp(policy.scale).test(text))issue="scale";
  else if(new RegExp(policy.unconfirmed).test(text))issue="role";
  else if(new RegExp(policy.unsupported).test(text)||unknown)issue="unsupported";
  else if(units.length>1||(text.includes("$")&&text.includes("¥"))||
          (symbol&&units.length&&symbol!==units[0]))issue="currency";
  else if(roles.length>1)issue="role";
  return {role:roles[0],unit:units[0],symbol,issue,
    incompatible:new RegExp(policy.incompatible_amount).test(text)};
}

function conflict(fields,roles,unit){
  for(const [i,field] of fields.entries()){
    const h=header(field.name), selected=roles[i];
    if(h.issue||field.issue)return h.issue||field.issue;
    const money=["revenue","due","paid"].includes(selected);
    if((!selected||money)&&(h.incompatible||field.incompatible_amount))return "measure";
    if([field.role,h.role].some(role=>role&&selected&&role!==selected))return "role";
    if([h.symbol,field.symbol,h.unit,field.unit].some(u=>u&&((unit&&unit!==u)||(selected&&!money))))return "currency";
  }
  return "";
}

function explain(issue){
  return ({
    scale:t("Check the amount scale. Use verified base units, not cents or multiples. No conversion is performed.",
      "请核对金额量级。请提供按基础货币单位计价的原表，分币或倍数金额不会自动换算。"),
    measure:t("This measure cannot be used as sales, amount due or amount paid. Check the source column.",
      "此指标不能用作销售额、应结或实付金额。请核对原表的金额列。"),
    role:t("The role conflicts with a header. Match the header or correct the source.",
      "角色与列头含义冲突。请按列头选择，含义矛盾时请核对原表。"),
    unsupported:t("Unsupported currency or unit. Use a verified USD, CNY or EUR source. No conversion is performed.",
      "存在不支持的币种或单位。请核对原表，仅支持 USD、CNY、EUR，不会换算。"),
    currency:t("Currency and headers conflict. Check the source and select the stated currency.",
      "币种与列头冲突。请核对原表，选择列头注明的币种。")
  })[issue];
}

const roleLabels=()=>({
  date:t("Date · date","日期 · 日期型"), region:t("Region · text","地区 · 文本"),
  revenue:t("Sales · money","销售额 · 金额"),order_id:t("Order ID · text","订单号 · 文本"),
  due:t("Amount due · money","应结金额 · 金额"),paid:t("Amount paid · money","实付金额 · 金额")
});
export function mapping(fields,roles,unit) {
  if(fields.length!==roles.length||conflict(fields,roles,unit))return null;
  const key=[...roles].sort().join(",");
  if(!["date,revenue","date,region,revenue","date,due,order_id","date,order_id,paid"].includes(key)
     || !["USD","CNY","EUR"].includes(unit))return null;
  const result=[];
  for(const [i,{name}] of fields.entries()){
    const selected=roles[i], kind=({date:"date",region:"text",order_id:"text"})[selected]||"money";
    result.push({name,role:selected,kind,required:true,...(kind==="money"?{unit}:{})});
  }
  return result;
}
export function confirmMapping(dialog,file,fields,builtin,save){
  const title=t("Check columns and units","确认列和单位");
  const labels=roleLabels();
  const hint=fields.some(f=>f.issue)?"":fields.find(f=>f.unit)?.unit||(builtin?"USD":"");
  dialog(title,`<form id="upload"><p>${esc(file.name)}</p>
    <label>${t("Dataset name · reuse for another revision","数据集名称 · 同名追加修订")}
    <input class="box" id="dataset" maxlength="120" value="${esc(file.name.replace(/\.[^.]+$/,""))}" required></label>
    ${fields.map((f,i)=>`<label class="map-field"><strong>${esc(f.name)}</strong>
      <small>${t("Sample","样例")} · ${esc(f.sample||"—")}</small>
      <select id="map${i}" required><option value="">${t("Choose a role","请选择含义")}</option>
      ${Object.entries(labels).map(([r,label])=>`<option value="${r}" ${f.role===r?"selected":""}>${label}</option>`).join("")}</select></label>`).join("")}
    <label class="map-field">${t("Currency","币种")}<select id="currency" required>
    <option value="">${t("Confirm the currency","请确认币种")}</option>
    ${["USD","CNY","EUR"].map(c=>`<option ${hint===c?"selected":""}>${c}</option>`).join("")}</select></label>
    <p id="mapHelp" role="status"></p><button class="primary" id="confirm">${t("Upload","上传")}</button></form>`);
  function validate(){
    const unit=$("currency").value;
    const roles=fields.map((_,i)=>$("map"+i).value);
    const result=mapping(fields,roles,unit);
    const issue=conflict(fields,roles,unit);
    $("mapHelp").textContent=issue?explain(issue):result?"":!unit?t("Select the currency for this file.","请确认文件币种。"):
      t("Check roles and currency. Use a date with sales and optional region, or an order ID and one due or paid amount.",
        "核对列含义与币种。日期搭配销售额及可选地区，或订单号及应结、实付金额之一。");
    $("confirm").disabled=!result;
    return result;
  }
  validate();
  $("upload").onchange=validate;
  $("upload").onsubmit=e=>{
    e.preventDefault();
    const result=validate();
    if(result)save($("dataset").value,result);
  };
}
