import {esc,t} from "./views.js";
import {glyph} from "./orbit.js";

const colors={
  peach:["Peach","杏橙"],sky:["Sky","天蓝"],mint:["Mint","薄荷绿"],
  lilac:["Lilac","丁香紫"],rose:["Rose","玫瑰粉"],slate:["Slate","雾蓝灰"]
};
const validColor=color=>Object.hasOwn(colors,color)?color:"peach";
export const initial=name=>Array.from(name.trim())[0]?.toUpperCase()||"";

// Only the palette token is persisted on this device. Keep login details out of storage.
export async function avatarPreference(uid){
  let key,color="peach";
  try{
    const bytes=new TextEncoder().encode("studio.avatar."+uid);
    const digest=await crypto.subtle.digest("SHA-256",bytes);
    key="studio.avatar."+Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,"0")).join("");
    color=validColor(localStorage.getItem(key));
  }catch{/* Storage may be unavailable. The editor can still save a name. */}
  return {color,set(value){
    this.color=validColor(value);
    if(!key)return false;
    try{localStorage.setItem(key,this.color);return true;}catch{return false;}
  }};
}

export function profileForm(user,color){
  const radios=Object.entries(colors).map(([value,label])=>`<label title="${t(...label)}">
      <input type="radio" name="avatarColor" value="${value}" aria-label="${t(...label)}" ${color===value?"checked":""}>
      <span data-tone="${value}">${glyph("check",17)}</span></label>`).join("");
  return `<form id="profileForm" novalidate>
    <div class="between"><label for="profileName">${t("Display name","显示名称")}</label>
      <small id="nameLength"></small></div>
    <input id="profileName" type="text" class="box" autocomplete="off" value="${esc(user.display_name)}"
      aria-describedby="nameLength nameNote" required>
    <small id="nameNote">${t("Shown on Home and in the sidebar.","用于首页问候和左侧账户菜单。")}</small>
    <fieldset><legend>${t("Avatar color","头像颜色")}</legend>
      <div class="profileSwatches">${radios}</div>
      <small>${t("Saved in this browser for your account.","仅保存在当前浏览器，按账户区分。")}</small>
    </fieldset>
    <div role="alert" id="profileError"></div>
    <div class="profileActions row">
      <button type="button" data-action="close">${t("Cancel","取消")}</button>
      <button class="primary" id="profileSave" type="submit" disabled>${t("Save changes","保存更改")}</button>
    </div>
  </form>`;
}

export function nameDraft(text){
  const name=text.normalize("NFKC").trim().replace(/\s+/gu," ");
  const length=Array.from(name).length;
  return {name,length,valid:length>0&&length<=80&&!/[\u0000-\u001f]/u.test(name)};
}

export function bindProfile(dialog,user,color,save){
  const form=dialog.querySelector("#profileForm"),input=form.querySelector("#profileName");
  const button=form.querySelector("#profileSave"),error=form.querySelector("#profileError");
  const avatar=dialog.querySelector(".avatar"),title=dialog.querySelector(".profileSummary strong");
  let pending=false,stale=false;
  const preview=()=>{
    const {name,length,valid}=nameDraft(input.value);
    const tone=form.elements.avatarColor.value;
    title.textContent=valid?name:user.display_name;
    avatar.textContent=initial(title.textContent);
    avatar.dataset.tone=tone;
    input.setAttribute("aria-invalid",String(!valid));
    form.querySelector("#nameLength").textContent=length+" / 80";
    if(!stale)error.textContent=valid?"":t("Enter a name with 1 to 80 characters.","请输入 1 至 80 个字符的名称。");
    button.disabled=pending||stale||!valid||(name===user.display_name&&tone===color);
    return {name,tone};
  };
  form.oninput=preview;
  form.onsubmit=async event=>{
    event.preventDefault();
    const {name,tone}=preview();
    if(!form.isConnected||button.disabled)return;
    pending=true;
    const controls=[...dialog.querySelectorAll("button,input")];
    controls.forEach(el=>{el.disabled=true;});
    button.textContent=t("Saving…","正在保存…");
    const hold=e=>e.preventDefault();
    dialog.addEventListener("cancel",hold);
    try{
      await save(name,tone);
    }catch(e){
      if(!form.isConnected)return;
      controls.forEach(el=>{el.disabled=false;});
      stale=e.status===409;
      button.disabled=stale;
      button.textContent=t("Save changes","保存更改");
      error.textContent=stale?t("Your name changed in another tab. Reopen My profile to review it.","其他页面已修改名称，请重新打开个人资料核对。"):
        e.status===422?t("Check the name and try again.","请检查显示名称后再试。"):
          t("Couldn’t confirm the change. Reopen My profile to check.","暂时无法确认更改，请重新打开个人资料核对。");
    }finally{
      pending=false;
      dialog.removeEventListener("cancel",hold);
    }
  };
  preview();
}
