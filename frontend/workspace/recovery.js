import {sessionWrite} from './session-write.js';

function element(tag, text, id) {
  const node=document.createElement(tag);
  if (text) node.textContent=text;
  if (id) node.id=id;
  return node;
}

// Never put a proof in application state, browser storage, a URL or a retry queue.
export function recoveryDialog({session=null, notify=()=>{}, changed=()=>location.reload()}={}) {
  if (document.querySelector('#code-dialog')) return;
  const manage=!!session;
  const t=(en,zh)=>document.documentElement.lang==='zh-CN'?zh:en;
  const dialog=element('dialog',null,'code-dialog');
  const sheet=element('link');
  sheet.rel='stylesheet';
  sheet.href='/recovery.css';
  document.head.append(sheet);
  document.body.append(dialog);
  const heading=element('h2',manage?t('Recovery code','恢复码'):t('Reset password','重设密码'),'code-heading');
  dialog.setAttribute('aria-labelledby',heading.id);
  const info=element('p',manage?
    t('Confirm your current password to issue a one-time code valid for 30 days. A new code replaces the old one.',
      '请用当前密码确认。新码有效期 30 天，只能使用一次，签发后旧码失效。'):
    t('Use the code saved in Settings. Email identifies your account only. No email will be sent.',
      '请输入在设置中保存的恢复码。邮箱仅用于定位账号，不会发送邮件。'));
  const form=element('form');
  form.noValidate=true;
  form.autocomplete='off';
  const status=element('p',null,'code-status');
  status.setAttribute('role','alert');
  function field(id,label,type='password',auto='off') {
    const input=element('input',null,id);
    const wrapper=element('label',label);
    input.type=type;
    input.autocomplete=auto;
    input.spellcheck=false;
    input.autocapitalize='none';
    input.required=true;
    if(type==='password'){
      const reveal=element('button',t('Show','显示'));
      reveal.type='button';
      reveal.setAttribute('aria-controls',id);
      const draw=()=>{
        reveal.textContent=input.type==='password'?t('Show','显示'):t('Hide','隐藏');
        reveal.setAttribute('aria-label',reveal.textContent+' '+label);
      };
      reveal.onclick=()=>{input.type=input.type==='text'?'password':'text';draw();};
      draw();
      const line=element('div');
      line.append(input,reveal);
      wrapper.htmlFor=id;
      form.append(wrapper,line);
    } else {
      wrapper.append(input);
      form.append(wrapper);
    }
    return input;
  }
  const account=!manage&&field('code-account',t('Email','邮箱'),'text','username');
  if (account) {account.inputMode='email';account.placeholder='you@gmail.com';}
  const proof=field('code-proof',manage?t('Current password','当前密码'):t('One-time recovery code','一次性恢复码'),
    'password',manage?'current-password':'off');
  const first=!manage&&field('code-new',t('New password · 12–128 characters','新密码 · 12 至 128 个字符'),'password','new-password');
  const second=!manage&&field('code-confirm',t('Confirm new password','确认新密码'),'password','new-password');
  const submit=element('button',manage?t('Issue new code','签发新码'):t('Reset password','重设密码'),'code-submit');
  submit.type='submit';
  const revoke=element('button',t('Revoke code','撤销恢复码'),'code-revoke');
  revoke.type='submit';
  form.append(status,submit);
  if(manage) form.append(revoke);
  else form.append(element('p',t('No code? If you know your password, sign in and open Settings → Recovery code. Without either proof this account cannot be reset. Your data stays in place.',
    '没有恢复码？若记得密码，请登录后前往设置 → 恢复码。两种凭证都已丢失时无法重设此账号，原数据会保留。')));
  const close=element('button',t('Cancel','取消'),'code-close');
  close.type='button';
  let busy=false, timer;
  function dispose(){
    clearTimeout(timer);
    window.removeEventListener('pagehide',dispose);
    window.removeEventListener('hashchange',dispose);
    document.removeEventListener('visibilitychange',hide);
    dialog.close();
    form.reset();
    dialog.replaceChildren();
    dialog.remove();
    sheet.remove();
  }
  function hide(){if(document.hidden)dispose();}
  close.onclick=dispose;
  dialog.oncancel=e=>{e.preventDefault();dispose();};
  window.addEventListener('pagehide',dispose);
  window.addEventListener('hashchange',dispose);
  document.addEventListener('visibilitychange',hide);
  dialog.append(heading,info,form,close);
  dialog.showModal();
  timer=setTimeout(dispose,300000);
  function success(data,remove){
    form.reset();
    form.remove();
    heading.textContent=remove?t('Code revoked','恢复码已撤销'):
      manage?t('Save your code','请保存恢复码'):t('Password reset','密码已重设');
    info.textContent=remove?t('No active recovery code.','当前没有有效的恢复码。'):
      (manage?'':t('All sessions ended. Sign in with your new password. ','所有会话已失效，请使用新密码登录。'))+
      t('Store this replacement offline. It appears once and clears after 90 seconds or when you leave. Expires ',
        '请离线保管新码。只显示一次，90 秒后或离开页面即清除。到期时间 ')+new Date(data.expires_at).toLocaleString(document.documentElement.lang);
    if(!remove){
      const output=element('output',data.code,'saved-code');
      output.tabIndex=0;
      close.before(output);
    }
    close.textContent=manage?t('Done','完成'):t('Back to sign in','返回登录');
    close.focus();
    clearTimeout(timer);
    timer=setTimeout(dispose,90000);
  }
  const messages={
    auth_rate_limited:t('Too many attempts. Try later.','尝试次数过多，请稍后再试。'),
    auth_recovery_invalid:t('Cannot verify this email and code. Check both or use a current code.','无法核验邮箱与恢复码，请检查输入及有效期。'),
    auth_invalid_credentials:t('Current password is incorrect.','当前密码不正确。'),
    auth_request_invalid:t('Check the fields and try again.','请检查输入。'),
    auth_recovery_reuse:t('Choose a password different from the current one.','请使用与当前密码不同的新密码。')
  };
  form.onsubmit=async event=>{
    event.preventDefault();
    if(busy)return;
    if(!proof.value || (!manage&&!account.value.trim())){
      status.textContent=t('Complete all fields.','请填写所有字段。');return;
    }
    if(!manage&&(Array.from(first.value).length<12||Array.from(first.value).length>128)){
      status.textContent=t('Use 12–128 characters.','请使用 12 至 128 个字符。');return;
    }
    if(!manage&&first.value!==second.value){
      status.textContent=t('Passwords do not match.','两次密码不一致。');return;
    }
    busy=submit.disabled=revoke.disabled=true;
    status.textContent=t('Checking…','核验中…');
    const remove=manage&&event.submitter===revoke;
    const init={method:'POST',cache:'no-store',credentials:'same-origin',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(manage?{action:remove?'revoke':'issue',current_password:proof.value}:
        {account:account.value.trim(),code:proof.value.trim(),new_password:first.value})};
    try{
      const res=manage?await sessionWrite(session,'/auth-api/recovery/manage',init,()=>dialog.open,changed):
        await fetch('/auth-api/recovery/reset',init);
      const result=await res.json();
      if(!res.ok){
        const key=result.detail?.code;
        if(manage&&(key==='auth_required'||key==='auth_csrf_invalid')){dispose();changed();return;}
        if(!Object.hasOwn(messages,key))throw Error();
        status.textContent=messages[key];
        return;
      }
      if(remove?result.revoked!==true:!(/^[\w-]{32}$/.test(result.code)&&Number.isFinite(Date.parse(result.expires_at))))throw Error();
      if(!manage)notify();
      if(dialog.open)success(result,remove);
    }catch{
      status.textContent=t('Outcome unknown. Do not repeat automatically. Verify by signing in before issuing another code.',
        '结果未知，请勿自动重试。请先尝试登录核对结果，再重新领码。');
    }finally{
      init.body='';
      busy=submit.disabled=revoke.disabled=false;
    }
  };
  return dispose;
}
