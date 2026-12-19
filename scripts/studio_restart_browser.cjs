// P1. Reopen a synthetic deep link in an empty, isolated Chrome profile.
module.exports=async ({send,dom,wait,origin,pwd,studio,listen})=>{
  let bad=false;
  listen(({method,params})=>{
    if(method==="Runtime.exceptionThrown")bad=true;
    if(method==="Network.requestWillBeSent" && /^https?:/.test(params.request.url)
       && new URL(params.request.url).origin!==origin)bad=true;
  });
  for(const name of ["Runtime","Page","Network"])await send(name+".enable");
  const query=s=>"document.querySelector("+JSON.stringify(s)+")";
  const ready=async(s,test="true")=>wait('!document.body.classList.contains("loading") && '+
    query(s)+" && ("+test+")","ready");
  const click=async s=>{await ready(s);await dom(query(s)+".click()");};
  console.log("login");
  await send("Page.navigate",{url:origin+"/studio/#"+studio.pid+"/"+studio.id+"/work"});
  await ready("#demo-email");
  await dom(query("#demo-email")+'.value="owner@example.com";'+query("#demo-password")+
    ".value="+JSON.stringify(pwd));
  await click(".auth-pane>.wide");
  console.log("focus");
  await ready("#entry",'document.querySelector(".big")?.innerText.includes("+300.15")');
  await click('[data-action="tab"][data-i="report"]');
  console.log("report");
  await ready("article",'document.querySelector("article").innerText.includes("300.15")');
  await click('[data-action="history"]');
  console.log("history");
  await ready("#reader article");
  await click('[data-action="section"][data-i="2"]');
  console.log("logs");
  await ready("#reader #log2",'document.querySelectorAll("#reader .bot").length===3');
  if(bad)throw Error("Chrome");
  console.log("reopened");
};
