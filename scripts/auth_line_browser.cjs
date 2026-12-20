// Only synthetic sign-in screens. Emit check names, never request bodies or DOM.
module.exports=({send,dom,wait,delay,lang,narrow,click,check,ready,pwd})=>{
  const zh=lang==="zh-CN";
  let registers=0,logins=0,writes=0,fault=false;
  const line=name=>{
    if(fault) throw Error("wire");
    console.log(JSON.stringify({line:name}));
  };
  const request=req=>{
    if(req.method!=="POST")return;
    writes++;
    const route=new URL(req.url).pathname;
    if(!["/auth-api/login","/auth-api/register"].includes(route))return;
    try{
      const data=JSON.parse(req.postData);
      const register=route.endsWith("/register");
      const fields=Object.keys(data).sort().join(",");
      if(fields!==(register?"account,display_name,password":"account,password"))fault=true;
      if(register){
        registers++;
        if(data.display_name!=="Test Analyst"||data.account!=="second@example.com"||data.password!==pwd)fault=true;
      }else logins++;
    }catch{fault=true;}
  };
  const media=value=>send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value}]});
  const selector='.auth-pane>.wide';
  const layout=async register=>{
    const ok=await dom(`(()=>{
      const q=s=>document.querySelector(s), style=s=>getComputedStyle(q(s));
      const visual=q(".d23 .visual").getBoundingClientRect();
      const pane=q(".d23 .access").getBoundingClientRect();
      const labels=Array.from(document.querySelectorAll(".d23 label"),e=>e.innerText);
      const fields=${JSON.stringify(zh?["用户名","邮箱","密码","确认密码"]:["Username","Email","Password","Confirm password"])};
      const canvas=q(".landscape canvas");
      const pixels=canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data;
      const title=q("#welcome").textContent;
      return [(${narrow}?visual.bottom<=pane.top+1&&visual.height>140:Math.abs(visual.width-innerWidth*.525)<=1&&visual.right===pane.left)
        , JSON.stringify(labels)===JSON.stringify(${register}?fields:fields.slice(1,3))
        , title===${JSON.stringify(register?(zh?"创建账号":"Create account"):(zh?"欢迎回来":"Welcome back"))}
        , !/Preview only|Open Studio|Back to preview/.test(document.body.innerText)
        , !q(".local-note") && q("#demo-email").placeholder==="you@gmail.com"
          && q(".box").lastElementChild===q(".auth-foot")
          && !/synthetic|合成数据/i.test(q(".box").innerText)
          && Math.abs(q(".box").getBoundingClientRect().bottom-q(".auth-foot").getBoundingClientRect().bottom)<1
        , q(".echo").querySelectorAll("path").length===3 && q(".echo circle").getAttribute("fill")==="#f2aa7d"
        , q("h1").children.length===3 && !!q(".phrase.current em")
        , style(".visual").backgroundImage.includes("255, 239, 230")
        , style(".access").backgroundColor==="rgb(255, 254, 250)"
        , style("#welcome").fontFamily.includes("serif")
        , style("#demo-email").borderBottomWidth==="1px" && style("#demo-email").borderTopWidth==="0px"
        , style(".wide").backgroundColor==="rgb(32, 57, 85)"
        , pixels.some((v,i)=>i%4===3&&v>160)
        , [...document.querySelectorAll(".auth-pane input,.auth-pane button")].every(e=>e.offsetWidth&&e.getBoundingClientRect().right<=innerWidth+1)];
    })()`);
    if(!ok.every(Boolean))throw Error("layout "+["grid","labels","title","preview","warning","echo","copy","gradient","paper","serif","border","button","canvas","viewport"][ok.indexOf(false)]);
    line(register?"register":"login");
  };
  const motion=async()=>{
    const state='document.querySelector(".phrase.current").innerText+document.querySelector("canvas").toDataURL()';
    const hold=async()=>{
      const a=await dom(state);
      await delay(600);
      if(a!==await dom(state))throw Error("motion");
    };
    await hold();
    await media("no-preference");
    const index=i=>'document.querySelectorAll(".phrase")['+i+'].classList.contains("current")';
    const frame=await dom(state);
    await wait('document.querySelector(".cycling")!==null',"play");
    await delay(350);
    if(await dom(state)===frame)throw Error("static");
    for(const i of [1,2,0])await wait(index(i),"cycle");
    await click(".motion");
    await hold();
    await click(".motion");
    await wait('!!document.querySelector(".cycling")',"resume");
    await media("reduce");
    await wait('!document.querySelector(".cycling")',"reduce");
    await hold();
    line("motion");
  };
  const privacy=async()=>{
    await check('!document.querySelector("#demo-password").value && document.querySelector("#demo-password").type==="password"');
    await click('[aria-controls="demo-confirm"]');
    await check('document.querySelector("#demo-confirm").type==="text" && document.querySelector("#demo-password").type==="password"');
    await click('[aria-controls="demo-password"]');
    await click('[aria-controls="demo-confirm"]');
    await check('document.querySelector("#demo-confirm").type==="password" && document.querySelector("#demo-password").type==="text"');
    await click('[aria-controls="demo-password"]');
    if(writes)throw Error("unexpected");
    line("privacy");
  };
  const invalid=async()=>{
    await check('document.getElementById("demo-confirm").getAttribute("aria-invalid")==="true"');
    await click("#notice button");
    await dom('document.getElementById("demo-confirm").value="different";void 0');
    await click(selector);
    await ready("#notice button");
    await click("#notice button");
    await dom('document.getElementById("demo-name").value="   ";document.getElementById("demo-confirm").value=document.getElementById("demo-password").value;void 0');
    await click(selector);
    await check('document.activeElement.id==="demo-name"&&!!document.getElementById("demo-name-note").textContent');
    if(writes)throw Error("unexpected");
    line("invalid");
  };
  const created=async()=>{
    if(registers!==1||logins!==0)throw Error("count");
    await check('fetch("/auth-api/session").then(r=>r.json()).then(s=>s.user.display_name==="Test Analyst")');
    line("wire");
  };
  const reenter=async(account,credentials,logout,go,library)=>{
    await credentials(account);
    await dom('document.querySelector("#demo-password").value+="!";void 0');
    await click(selector);
    await ready('.field-error');
    await check('!document.querySelector("[data-action=create]")&&/incorrect|不正确|错误/.test(document.querySelector(".field-error").innerText)');
    await credentials(account);
    await click(selector);
    await ready(library);
    await go("/studio/");
    await ready(library);
    await check('fetch("/auth-api/session").then(r=>r.json()).then(s=>s.user.display_name==="Test Analyst")');
    if(logins!==2||registers!==1)throw Error("count");
    line("relogin");
    await logout();
  };
  const cleanup=async()=>{
    await check(`(async()=>{
      const s=await fetch("/auth-api/session").then(r=>r.json());
      const values=[location.href,JSON.stringify(localStorage),JSON.stringify(sessionStorage)].join(" ");
      return !document.querySelector(".d23,.auth-main canvas")&&
        ![s.csrf_token,s.session_id,s.user.account,${JSON.stringify(pwd)}].some(v=>v&&values.includes(v));
    })()`);
    line("cleanup");
  };
  return {request,media,layout,motion,privacy,invalid,created,reenter,cleanup};
};
