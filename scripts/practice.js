// Only served by the isolated synthetic fixture. All checks still need explicit consent.
import {t} from "./views.js";

export function practice(){
  const el=id=>document.getElementById(id);
  const area=el("weekly");
  // This isolated page has no general analysis workflow.
  el("analysisModes").hidden=true;
  el("modeWeekly").click();
  const practice=el("practice");
  practice.innerHTML=`<div>
    <small>${t("ISOLATED STUDIO   /   SYNTHETIC DATA","隔离工作台   /   合成数据")}</small>
    <h1>${t("Which products need a closer look?","哪些商品值得优先核查？")}</h1>
    <p>${t("6 products · 14 days · CNY. Load the example, verify the scope, then check both weeks.",
      "6 个商品 · 14 天 · 人民币。载入两周明细，核对口径后即可检查，无需提问。")}</p>
    <p>${t("Only the generated files work here. Clear the check to discard this session.",
      "仅支持本次生成的合成文件，点击“清除本次检查”可清空结果。")}</p>
  </div>
  <button class="primary" type="button" id="loadPractice">${t("Load two weeks","载入两周数据")}</button>`;
  async function load(field,name){
    const res=await fetch("/"+name,{credentials:"omit",cache:"no-store"});
    if(!res.ok||!field.isConnected||!area.open||field.disabled)return;
    const transfer=new DataTransfer();
    transfer.items.add(new File([await res.blob()],name,{type:"text/csv"}));
    field.files=transfer.files;
    field.dispatchEvent(new Event("change",{bubbles:true}));
  }
  function fill(id,value){
    el(id).value=value;
    el(id).dispatchEvent(new Event("input",{bubbles:true}));
  }
  let usingPractice=false;
  el("weeklyFile").addEventListener("change",event=>{
    usingPractice=event.target.files[0]?.name==="practice.csv";
  },true);
  const first=el("loadPractice");
  first.onclick=async()=>{
    el("modeWeekly").click();
    await load(el("weeklyFile"),"practice.csv");
  };
  const view=el("weeklyView");
  new MutationObserver(()=>{
    first.disabled=!!view.childElementCount;
    const initial=el("weeklyScope");
    if(initial&&usingPractice&&!initial.dataset.ready){
      initial.dataset.ready="1";
      fill("weeklyBasis","gross");fill("weeklyZone","Asia/Shanghai");fill("weeklyAsOf","2026-03-09T10:00");
    }
    const field=el("nextFile");
    if(field&&!el("loadNext")&&usingPractice){
      const next=document.createElement("button");
      next.id="loadNext";next.type="button";next.className="border";
      next.textContent=t("Load week three · 42 rows","载入第三周数据 · 42 行");
      next.onclick=async()=>{
        await load(field,"next.csv");
        if(field.isConnected)fill("nextAsOf","2026-03-16T10:00");
      };
      field.closest("label").before(next);
    }
  }).observe(view,{childList:true,subtree:true});
}
