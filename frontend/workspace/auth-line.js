import {animateScene,echoLogo,svg} from './auth-scene.js';

function validEmail(email) {
  return Array.from(email).length<=254 && /^[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+$/u.test(email.normalize('NFKC'));
}

// Only the API's strict request fields cross the browser boundary.
export function credentials(join, account, password, username, confirmation, practice=false) {
  const errors = {};
  // The short reserved domain is only a sign-in convenience in the local practice profile.
  const typed = account.trim();
  const email = practice && !join && /^[^@\s]{1,64}@example$/i.test(typed) ? typed+".com" : typed;
  if (join && !username.normalize('NFKC').trim()) errors.name = 'name';
  else if (join && Array.from(username.trim()).length > 80) errors.name = 'nameLength';
  if (!validEmail(email)) errors.email = 'email';
  if (!password) errors.password = 'empty';
  else if (Array.from(password).length > 128) errors.password = 'maxLength';
  else if (join && Array.from(password).length < 12) errors.password = 'length';
  if (join && (!confirmation || password !== confirmation)) errors.confirm = 'pair';
  if (Object.keys(errors).length) return {errors};
  const body = {account:email,password};
  if (join) body.display_name = username.trim();
  return {body};
}

function node(tag, cl='', text='') {
  const el = document.createElement(tag);
  el.className=cl;
  if (text) el.textContent=text;
  return el;
}
function button(cl, label, click) {
  const el=node('button',cl,label);
  el.type='button';
  el.onclick=click;
  return el;
}

function artwork(main, copy) {
  const left=node('section','visual');
  left.setAttribute('aria-label','Analytics Copilot');
  const brand=node('div','echo');
  brand.append(echoLogo(),'Analytics Copilot');
  const lead=node('div','copy');
  const title=node('h1');
  title.setAttribute('aria-live','off');
  const lines=copy([
    ['Read between','the numbers.'],['Spot patterns','in your data.'],['Turn insights','into action.']
  ],[
    ['读懂数字','背后的故事。'],['从数据中','发现规律。'],['让洞察','变成行动。']
  ]);
  lines.forEach(([a,b],i)=>{
    const line=node('span',i?'phrase':'phrase current');
    line.setAttribute('aria-hidden', String(i!==0));
    line.append(node('span','',a),' ',node('em','',b));
    title.append(line);
  });
  lead.append(title,node('p','',copy('Ask questions, explore trends, and turn your findings into clear reports.',
    '提出问题，探索趋势，把发现写成清晰的报告。')));
  const art=node('div','landscape');
  const canvas=node('canvas');
  canvas.setAttribute('aria-hidden','true');
  art.append(canvas);
  const toggle=button('motion');
  left.append(brand,lead,art,toggle);
  main.append(left);
  return animateScene(canvas,title,toggle,copy);
}

function visibility(input, label, copy) {
  const toggle=button('password-toggle');
  const draw=()=>{
    const hidden=input.type==='password';
    toggle.setAttribute('aria-pressed',String(!hidden));
    toggle.setAttribute('aria-label',copy(hidden?'Show ':'Hide ',hidden?'显示':'隐藏')+label);
    const paths=[
      ['path',{d:'M2 12C7 2.6 17 2.6 22 12C17 21.4 7 21.4 2 12Z'}],
      ['circle',{cx:12,cy:12,r:3.2}]
    ];
    if (!hidden) paths.push(['path',{d:'M4 4L20 20'}]);
    toggle.replaceChildren(svg(24,paths));
  };
  toggle.setAttribute('aria-controls',input.id);
  toggle.onclick=()=>{input.type=input.type==='password'?'text':'password'; draw();};
  draw();
  return toggle;
}

function emailCheck({account, code, verification, registrationCode, copy, feedback, t, errors}) {
  const local=verification==='local';
  const lang=copy('en','zh');
  const original=copy('Send code','获取验证码');
  const resend=copy('Resend','重新获取');
  const send=button('link send-code',original,issue);
  send.id='demo-send-code';
  code.inputMode='numeric';
  code.maxLength=6;
  code.pattern='[0-9]{6}';
  code.parentNode.classList.add('verify-email');
  code.parentNode.append(send);
  const info=node('p','code-info');
  info.id='demo-code-info';
  info.setAttribute('role','status');
  code.setAttribute('aria-describedby',info.id+' '+code.id+'-note');
  code.parentNode.after(info);
  let serial=0, timer, challenge, busy=false;
  function reset() {
    serial++;
    clearInterval(timer);
    challenge=null;
    code.value='';
    busy=send.disabled=false;
    send.textContent=original;
    feedback('code');
    info.textContent=local?copy('Local preview only. Use a fictional email address.',
      '本地演示，请使用虚构邮箱。不会对外发信。'):copy('We’ll email you a code valid for 10 minutes.',
      '我们会将验证码发送到你的邮箱，10 分钟内有效。');
  }
  async function issue() {
    if (send.disabled) return;
    const email=account.value.trim();
    if (!validEmail(email)) {
      feedback('email',errors.email);
      account.focus();
      return;
    }
    const request=++serial;
    busy=send.disabled=true;
    send.textContent=copy('Sending…','发送中…');
    feedback('code');
    const result=await registrationCode(email,lang);
    if (!code.isConnected || request!==serial) return;
    if (email!==account.value.trim()) return reset();
    busy=false;
    if (result.errorKey) {
      // A reissue may already have superseded the previous challenge.
      reset();
      feedback('code',t(result.errorKey));
      return;
    }
    challenge={email,id:result.id};
    code.value='';
    info.textContent=copy('Check your inbox. The code expires in 10 minutes.','请查收邮件，验证码 10 分钟内有效。');
    if (local) {
      const digits=node('strong','',result.preview);
      digits.id='demo-preview-code';
      info.replaceChildren(copy('Local test inbox · ','本地测试收件箱 · '),digits,copy(' · 10 min',' · 10 分钟内有效'));
    }
    code.focus();
    const readyAt=Date.now()+60000;
    function countdown() {
      const seconds=Math.ceil((readyAt-Date.now())/1000);
      if (seconds<=0) {
        clearInterval(timer);
        send.disabled=false;
        send.textContent=resend;
      } else send.textContent=resend+' ('+seconds+'s)';
    }
    timer=setInterval(countdown,1000);
    countdown();
  }
  account.addEventListener('input',reset);
  reset();
  return {
    reset,
    attach(body) {
      if (busy) return false;
      if (!challenge || challenge.email!==body.account) {
        feedback('code',copy('Request a code for this email first.','请先获取该邮箱的验证码。'));
        send.focus();
        return false;
      }
      if (!/^[0-9]{6}$/.test(code.value)) {
        feedback('code',copy('Enter the six-digit code.','请输入六位验证码。'));
        code.focus();
        return false;
      }
      body.verification_id=challenge.id;
      body.verification_code=code.value;
      return true;
    },
    error(key) {
      feedback('code',t(key));
      code.select();
    }
  };
}

export function signIn(main, {join, locale, t, announce, go, snapshot, enterWorkspace, forgot,
                               verification, registrationCode}) {
  const copy=(en,zh)=>locale==='zh-CN'?zh:en;
  main.classList.add('d23');
  main.dataset.view=join?'signup':'signin';
  const stop=artwork(main,copy);
  const access=node('section','access');
  const box=node('div','box');
  const create=copy('Create account','创建账号');
  const login=copy('Sign in','登录');
  const title=node('h2','',join?create:copy('Welcome back','欢迎回来'));
  title.id='welcome';
  title.tabIndex=-1;
  access.setAttribute('aria-labelledby',title.id);
  const form=node('form','auth-pane');
  form.noValidate=true;
  const errors={
    name:copy('Enter a username.','请输入用户名。'),
    nameLength:copy('Use up to 80 characters.','用户名最多 80 个字符。'),
    maxLength:copy('Use up to 128 characters.','密码最多 128 个字符。'),
    email:copy('Enter a valid email address.','请输入有效的邮箱地址。'),
    empty:copy('Enter your password.','请输入密码。'),
    length:copy('Use 12–128 characters.','请使用 12 至 128 个字符。'),
    pair:t('errors.authConfirm')
  };
  const fields={};
  function field(key, label, hint, autocomplete, secret=false) {
    const wrap=node('div','field');
    const caption=node('div','caption');
    const name=node('label','',label);
    const area=node('div','input');
    const input=node('input',secret?'secret':'');
    input.id='demo-'+key;
    input.type=secret?'password':'text';
    input.required=true;
    input.placeholder=hint;
    input.autocomplete=autocomplete;
    input.autocapitalize='none';
    input.spellcheck=false;
    if (key==='email') input.inputMode='email';
    name.htmlFor=input.id;
    caption.append(name);
    if (!join && secret) caption.append(button('link forgot',copy('Forgot password?','忘记密码？'),forgot));
    area.append(input);
    if (secret) area.append(visibility(input,label.toLowerCase(),copy));
    const note=node('span','feedback');
    note.id=input.id+'-note';
    note.setAttribute('aria-live','polite');
    input.setAttribute('aria-describedby',note.id);
    wrap.append(caption,area);
    (key==='confirm'?caption:wrap).append(note);
    form.append(wrap);
    fields[key]={input,note};
    input.oninput=()=>feedback(key);
    return input;
  }
  function feedback(key, message='', ok=false) {
    const {note,input}=fields[key];
    note.textContent=message;
    note.classList.toggle('ok',ok);
    input.classList.toggle('match',ok);
    input.setAttribute('aria-invalid',String(Boolean(message)&&!ok));
  }
  const username=join && field('name',copy('Username','用户名'),copy('Your username','你的用户名'),'nickname');
  const practice=!!document.querySelector?.('meta[name="studio-practice"]');
  const emailHint=practice || (join && verification==='local')?'analyst@example.com':'you@gmail.com';
  const account=field('email',copy('Email','邮箱'),emailHint,'username');
  const check=join && verification ? emailCheck({
    account, verification, registrationCode, copy, feedback, t, errors,
    code:field('code',copy('Email verification code','邮箱验证码'),copy('6 digits','6 位数字'),'one-time-code')
  }) : null;
  const password=field('password',copy('Password','密码'),join?copy('12–128 characters','12 至 128 个字符'):'',
    join?'new-password':'current-password',true);
  const confirmation=join && field('confirm',copy('Confirm password','确认密码'),'','new-password',true);
  if (join) {
    form.addEventListener('input',event=>{
      if (event.target===password || event.target===confirmation) document.getElementById('notice')?.replaceChildren();
    });
    let touched=false;
    const compare=()=>{
      const a=password.value,b=confirmation.value;
      if (!b) touched=false;
      if (b && a===b) feedback('confirm',copy('Passwords match','两次密码一致'),true);
      else feedback('confirm',b&&(touched||b.length>=a.length)?errors.pair:'');
    };
    confirmation.onblur=()=>{touched=true; compare();};
    confirmation.oninput=compare;
    password.oninput=()=>{feedback('password'); compare();};
  }
  const submit=node('button','wide',join?create:login);
  submit.type='submit';
  submit.disabled=snapshot.busy;
  submit.append(svg(24,[['path',{d:'M4 12h15m-6-6 6 6-6 6'}]]));
  const initialError=snapshot.errorKey && !snapshot.errorKey.startsWith('errors.code');
  const error=node('p','field-error',initialError?t(snapshot.errorKey):'');
  error.setAttribute('role','alert');
  form.append(error,submit);
  // Submit on keydown even when the input method emits no keypress.
  form.addEventListener('keydown',event=>{
    if (event.key!=='Enter' || event.isComposing || event.target.tagName!=='INPUT') return;
    event.preventDefault();
    if (!event.repeat && !submit.disabled) form.requestSubmit(submit);
  });
  form.onsubmit=async event=>{
    event.preventDefault();
    if (submit.disabled || !form.isConnected) return;
    error.textContent='';
    const result=credentials(join,account.value,password.value,username?.value,confirmation?.value,practice);
    if (result.errors) {
      for (const [key,code] of Object.entries(result.errors)) feedback(key,errors[code]);
      fields[Object.keys(result.errors)[0]].input.focus();
      if (result.errors.confirm) announce('errors.authConfirm');
      return;
    }
    if (check && !check.attach(result.body)) return;
    submit.disabled=form.inert=true;
    let failure;
    try {
      failure=await enterWorkspace(result.body);
    } finally {
      result.body.password='';
      delete result.body.verification_code;
      if (form.isConnected) submit.disabled=form.inert=false;
    }
    if (form.isConnected && failure) {
      if (failure.startsWith('errors.code') && check) check.error(failure);
      else error.textContent=t(failure);
    }
  };
  const foot=node('div','auth-foot');
  foot.append(node('span','',join?copy('Already have an account?','已有账号？'):copy('Don’t have an account?','还没有账号？')),
    button('link',join?login:create,()=>go(join?'login':'register')));
  box.append(title,form,foot);
  access.append(box);
  main.append(access);
  const clear=()=>{form.reset(); check?.reset(); for(const input of form.querySelectorAll('.secret')) input.type='password';};
  window.addEventListener('pagehide',clear);
  return ()=>{stop();clear();window.removeEventListener('pagehide',clear);};
}
