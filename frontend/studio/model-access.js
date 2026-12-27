// Credentials are write-only. A version belongs to the current authenticated session.
import {t,esc} from "./views.js";
import {glyph} from "./orbit.js";

const states={
  ready:["Available","可用"],
  live_quota:["Daily limit reached","今日次数已用完"],
  site_quota:["Platform limit reached","平台额度已用完"],
  live_off:["Unavailable","暂不可用"],
  live_review:["Pending review","等待核对"],
  live_busy:["Busy","处理中"]
};

const validVersion=value=>typeof value==="string"&&/^[a-f0-9]{64}$/.test(value);
const validPlatform=value=>typeof value?.status==="string"&&Object.hasOwn(states,value.status)&&Number.isInteger(value.remaining)&&
  value.remaining>=0&&value.remaining<=5;

// The legacy single-account selector has no payer. On a hybrid page an absent
// or invalid session binding must block a model request, even after a refresh.
export function analysisAccess(info){
  if(validVersion(info?.version)){
    const {mode,version,status,remaining}=info;
    if((mode==="platform"&&validPlatform(info))||
       (mode==="byok"&&status==="ready"&&remaining===null))return {mode,version,status,remaining};
  }
  return {status:"live_off",remaining:0};
}

// Only these public fields can reach the view or the analysis workspace.
export function publicAccess({mode,platform,has_key,expires_at,version}){
  if(!["platform","byok"].includes(mode)||has_key!==(mode==="byok")||
    !validVersion(version)||!validPlatform(platform)||
    (has_key?!(Number.isFinite(expires_at)&&expires_at>0):expires_at!==null))throw Error("Invalid model status");
  return {mode,platform:{remaining:platform.remaining,status:platform.status},has_key,expires_at,version};
}

export function accessPanel({platform,has_key,expires_at}){
  const active=`<span class="modelActive">${glyph("check",14)}${t("In use","使用中")}</span>`;
  const left=platform.status==="ready"?
    t(`${platform.remaining} of 5 left today`,`今日剩余 ${platform.remaining} / 5 次`):t(...states[platform.status]);
  const expiry=has_key?new Date(expires_at*1000).toLocaleTimeString(
    document.documentElement.lang==="zh-CN"?"zh-CN":"en-AU",{hour:"2-digit",minute:"2-digit"}):"";
  return `<div class="prefRow">
    <div><strong>${t("Analysis model","分析模型")}</strong>
    <small>${t("Only questions you submit in DeepSeek mode and available analysis options go to the model. Files, history and calculations stay on this Mac.",
      "选择 DeepSeek 并提交后，模型只接收本次问题和可用分析选项。原表、历史和计算均留在本机。")}</small></div>
    <span class="modelName">DeepSeek Flash</span></div>
    <div class="prefRow">
    <div><div class="row wrap"><strong>${t("Platform allowance","平台免费额度")}</strong>${has_key?"":active}</div>
    <small>${t("Up to 5 free analyses per account each day, subject to the platform limit. A sent request counts even if it fails. Resets at midnight in Melbourne.",
      "每个账号每天最多免费分析 5 次，受平台总额度限制。请求一旦发出，即使失败也计次。墨尔本时间午夜重置。")}</small></div>
    <span class="modelName">${left}</span></div>
    <div class="modelOwn">
      <div class="between wrap"><div class="row wrap"><strong>${t("Your own API key (BYOK)","自带 API 密钥（BYOK）")}</strong>${has_key?active:""}</div>
        ${has_key?`<small>${t("Expires at ","到期时间 ")}${esc(expiry)} · ${t("local time","本地时间")}</small>`:""}
      </div>
      <p id="modelHelp">${t("Use only a DeepSeek key you’re authorized to use. DeepSeek bills your account. Failed requests won’t switch to the platform key.",
         "请仅填写本人获授权使用的 DeepSeek 密钥。费用由你的 DeepSeek 账号承担，调用失败时不会自动改用平台密钥。")}</p>
      <div class="row wrap">
        <input class="box" id="modelKey" type="password" autocomplete="off" spellcheck="false" autocapitalize="off"
          data-1p-ignore data-lpignore="true" aria-describedby="modelHelp modelStorage"
          aria-label="${t("DeepSeek API key","DeepSeek API 密钥")}" placeholder="${t("Paste a DeepSeek API key","粘贴 DeepSeek API 密钥")}">
        <button class="primary" type="button" id="modelSave" disabled>${has_key?t("Replace key","替换密钥"):t("Use my key","使用我的密钥")}</button>
        ${has_key?`<button class="border" type="button" id="modelRemove">${t("Remove & use platform","移除并切回平台")}</button>`:""}
      </div>
      <small id="modelStorage">${t("The local server checks the format and keeps the key in memory for this session for up to one hour. It uses the key only to authenticate with DeepSeek. Saving makes no model call.",
       "本机服务仅检查格式，密钥只在本次会话的服务器内存中保留，最长一小时。仅用于向 DeepSeek 官方接口认证，保存时不会调用模型。")}</small>
      <p id="modelNotice" role="status"></p>
    </div>`;
}

function failure(code){
  switch(code){
    case "live_key":return t("Check the key format and paste it again.","请核对密钥格式后重新粘贴。");
    case "live_changed":return t("Your settings changed. Reopen this tab to check them.","设置已变化，请重新打开此标签页核对。");
    case "live_busy":return t("An analysis is in progress. Wait for it to finish.","有分析正在进行，请等待完成。");
    default:return t("The change could not be verified. Reopen this tab to check it.","暂时无法确认更改，请重新打开此标签页核对。");
  }
}

export async function bindModelAccess(host,{read,write,updated,refreshed}){
  const current=()=>host.isConnected;
  function paint(info,message=""){
    host.innerHTML=accessPanel(info);
    const key=host.querySelector("#modelKey"),save=host.querySelector("#modelSave"),
      remove=host.querySelector("#modelRemove"),notice=host.querySelector("#modelNotice");
    notice.textContent=message;
    key.oninput=()=>{save.disabled=!key.value.trim();};
    key.onkeydown=e=>{
      if(e.key==="Enter"&&!e.isComposing){e.preventDefault();save.click();}
    };
    async function submit(action){
      if(!current()||key.disabled)return;
      if(action==="save"&&!/^sk-[a-zA-Z0-9_-]{16,125}$/.test(key.value.trim())){
        key.value="";
        save.disabled=true;
        notice.textContent=failure("live_key");
        key.focus();
        return;
      }
      key.disabled=save.disabled=true;
      if(remove)remove.disabled=true;
      notice.textContent=t("Updating…","正在更新…");
      try{
        const pending=write(action==="save"?{action,version:info.version,key:key.value.trim()}:{action,version:info.version});
        key.value="";
        const next=publicAccess(await pending);
        updated(next);
        if(current())paint(next,next.has_key?t("Your key is set for this session.","本次会话已使用你的密钥。"):
          t("Key removed. Platform mode selected.","已移除密钥并切回平台模式。"));
      }catch(e){
        key.value="";
        if(!current())return;
        notice.textContent=failure(e.code);
        if(["live_key","live_busy"].includes(e.code)){
          key.disabled=false;
          if(remove)remove.disabled=false;
        }
      }
    }
    save.onclick=()=>submit("save");
    if(remove)remove.onclick=()=>submit("remove");
  }
  try{
    const info=publicAccess(await read());
    if(current()){
      paint(info);
      refreshed?.(info);
    }
  }catch{
    if(current())host.textContent=t("Unable to load model access. Reopen this tab to try again.","无法读取模型设置，请重新打开此标签页。");
  }
}
