import {esc,t,money,file} from "./views.js";

export const pairTitle=()=>t("Order reconciliation","订单与结算核对");
export const heading=doc=>doc.kind==="reconcile"?pairTitle():doc.start.question;
export function pairDialog(dialog,revisions,submit){
  const options=revisions.map(r=>`<option value="${esc(r.dataset_revision_id)}">${esc(r.dataset_name)} · ${esc(r.original_filename)} · V${r.revision_number}</option>`).join("");
  const select=(name,label)=>`<label class="map-field">${label}<select id="${name}" required><option value="">${t("Select a revision","选择修订")}</option>${options}</select></label>`;
  dialog(pairTitle(),`<form id="pair"><p>${t("Two different datasets. One closed month, same currency and one row per order ID. Exact to the cent.",
    "请选择两份不同的数据集。限同一已结束月份和币种，每单一行，精确到分。")}</p>
    ${select("orders",t("Orders · amount due","订单明细 · 应结金额"))}
    ${select("settlements",t("Settlements · amount paid","结算表 · 实付金额"))}
    <p role="status" id="pairMessage"></p><button id="match" class="primary">${t("Check and reconcile","预检并核对")}</button></form>`);
  const form=document.getElementById("pair");
  form.onsubmit=e=>{
    e.preventDefault();
    const {orders,settlements}=Object.fromEntries([...form.querySelectorAll("select")].map(s=>[s.id,s.value]));
    if(revisions.find(r=>r.dataset_revision_id===orders)?.asset_id===
       revisions.find(r=>r.dataset_revision_id===settlements)?.asset_id){
      document.getElementById("pairMessage").textContent=pairError("distinct");
      return;
    }
    submit({orders,settlements});
  };
}
export function pairError(code){
  return ({
    distinct:t("Use two different datasets, not two versions.","请选择不同数据集，不能用同一数据集的两个版本。"),
    period:t("Use the same single closed month.","两份表须属于同一个已结束月份。"),
    currency:t("Currencies differ. No conversion applied.","币种不一致，未进行换算。"),
    duplicate:t("Duplicate order ID. Resolve it in the source first.","订单号重复，请先核查原表。"),
    key:t("Check identifiers. Use 1–48 letters A–Z, digits, underscores or hyphens.","核对订单号，限 1–48 位英文字母、数字、下划线或短横线。"),
    precision:t("Use nonnegative amounts with at most two decimals.","金额须非负，最多两位小数。"),
    capacity:t("Use 1–200 rows per file.","每份限 1–200 行。"),
    side:t("Check the order ID, date and due or paid mappings.","请核对订单号、日期和应结或实付列的映射。")
  })[code];
}
export function pairReport({sources,reconciliation:r}){
  const labels={changed:t("Different","金额不同"),orders:t("Orders only","仅订单"),
    settlements:t("Settlements only","仅结算"),equal:t("Equal","一致")};
  const due=t("Due","应结"), paid=t("Paid","实付"),delta=t("Paid − due","实付 − 应结");
  const cell=x=>x?`${money(x.cents)}<br><small>${esc(x.day)} · ${t("row","原行")} ${x.line}</small>`:"—";
  return `<section class="card pairReport"><small>${esc(sources[0].period)} · ${esc(sources[0].currency)}</small>
    <h1>${pairTitle()}</h1><h2>${delta} · ${money(r.paid)} − ${money(r.due)} = ${money(r.delta)}</h2>
    <p>${Object.keys(labels).map(k=>`${labels[k]} × ${r.counts[k]} (${money(r.parts[k])})`).join(" · ")}</p>
    <p>${t("A dash means missing. Unmatched rows contribute their signed amount to the total. Zero tolerance.",
      "横线表示缺行。仅订单计负、仅结算计正，差额零容差。")}</p>
    <div class="pairRows" tabindex="0"><table><thead><tr><th>${t("Order ID","订单号")}</th><th>${due}</th><th>${paid}</th>
    <th>${delta}</th><th>${t("Status","状态")}</th></tr></thead><tbody>${r.rows.map(row=>`<tr><th>${esc(row.key)}</th>
    <td>${cell(row.due)}</td><td>${cell(row.paid)}</td><td>${money(row.delta)}</td><td>${labels[row.status]}</td></tr>`).join("")}</tbody></table></div>
    ${sources.map((s,i)=>`<details><summary>${i?paid:due} · ${esc(s.name)} · ${esc(file(s))}</summary>
      <code>${esc(s.id)} · ${esc(s.source)} · ${esc(s.task)} · ${esc(s.receipts.join(" / "))}</code></details>`).join("")}</section>`;
}
