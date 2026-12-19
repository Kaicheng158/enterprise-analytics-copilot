import {$,esc,t} from "./views.js";

const roleLabels=()=>({
  date:t("Date · date","日期 · 日期型"), region:t("Region · text","地区 · 文本"),
  revenue:t("Sales · money","销售额 · 金额"),order_id:t("Order ID · text","订单号 · 文本"),
  due:t("Amount due · money","应结金额 · 金额"),paid:t("Amount paid · money","实付金额 · 金额")
});
export function mapping(fields,roles,unit) {
  const key=[...roles].sort().join(",");
  if(!["date,revenue","date,region,revenue","date,due,order_id","date,order_id,paid"].includes(key)
     || !["USD","CNY","EUR"].includes(unit))return null;
  const result=[];
  for(const [i,{name,role,unit:hint}] of fields.entries()){
    const selected=roles[i], kind=({date:"date",region:"text",order_id:"text"})[selected]||"money";
    if((hint&&(unit!==hint||kind!=="money"))||(role==="region"&&selected!==role))return null;
    result.push({name,role:selected,kind,required:true,...(kind==="money"?{unit}:{})});
  }
  return result;
}
export function confirmMapping(dialog,file,fields,builtin,save){
  const title=t("Check columns and units","确认列和单位");
  const labels=roleLabels();
  const hint=fields.find(f=>f.unit)?.unit||(builtin?"USD":"");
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
    const result=mapping(fields,fields.map((_,i)=>$("map"+i).value),unit);
    $("mapHelp").textContent=result?"":!unit?t("Select the currency for this file.","请确认文件币种。"):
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
