import {animateScene,echoLogo,svg} from './auth-scene.js';

// Only the API's strict request fields cross the browser boundary.
export function credentials(join, account, password, username, confirmation) {
  const errors = {};
  const email = account.trim();
  if (join && !username.normalize('NFKC').trim()) errors.name = 'name';
  else if (join && Array.from(username.trim()).length > 80) errors.name = 'nameLength';
  if (Array.from(email).length > 254 || !/^[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+$/u.test(email.normalize('NFKC'))) {
    errors.email = 'email';
  }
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

export function signIn(main, {join, locale, t, announce, go, snapshot, enterWorkspace}) {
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
    if (!join && secret) caption.append(button('link forgot',copy('Forgot password?','忘记密码？'),()=>announce('auth.reset')));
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
  const account=field('email',copy('Email','邮箱'),'you@example.com','username');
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
  if (snapshot.errorKey) {
    const error=node('p','field-error',t(snapshot.errorKey));
    error.setAttribute('role','alert');
    form.append(error);
  }
  form.append(submit);
  // Submit on keydown even when the input method emits no keypress.
  form.addEventListener('keydown',event=>{
    if (event.key!=='Enter' || event.isComposing || event.target.tagName!=='INPUT') return;
    event.preventDefault();
    if (!event.repeat && !submit.disabled) form.requestSubmit(submit);
  });
  form.onsubmit=async event=>{
    event.preventDefault();
    if (submit.disabled || !form.isConnected) return;
    const result=credentials(join,account.value,password.value,username?.value,confirmation?.value);
    if (result.errors) {
      for (const [key,code] of Object.entries(result.errors)) feedback(key,errors[code]);
      fields[Object.keys(result.errors)[0]].input.focus();
      if (result.errors.confirm) announce('errors.authConfirm');
      return;
    }
    submit.disabled=true;
    try {
      await enterWorkspace(result.body);
    } finally {
      result.body.password='';
      if (form.isConnected) submit.disabled=false;
    }
  };
  const foot=node('div','auth-foot');
  foot.append(node('span','',join?copy('Already have an account?','已有账号？'):copy('Don’t have an account?','还没有账号？')),
    button('link',join?login:create,()=>go(join?'login':'register')));
  box.append(title,form,foot,node('p','local-note',t('auth.localNotice')));
  access.append(box);
  main.append(access);
  const clear=()=>{form.reset(); for(const input of form.querySelectorAll('.secret')) input.type='password';};
  window.addEventListener('pagehide',clear);
  return ()=>{stop();clear();window.removeEventListener('pagehide',clear);};
}
