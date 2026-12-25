// Browser signals can demand revalidation, never grant access.
export const PERIOD=6000, LIMIT=4000;

export async function verifyAccess(session,scope,read){
  const [{principal:identity},catalog]=await Promise.all([
    read("/auth-api/my-workspace"),
    scope.syncProjects?read("/product-api/v2/studio/projects"):null
  ]);
  if(!identity || identity.session_id!==session.session_id || identity.user_id!==session.user.user_id)
    throw Error("Changed identity");
  if(scope.syncProjects){
    if(catalog.user_id!==identity.user_id||!Array.isArray(catalog.projects))throw Error("Changed account");
    if(scope.project){
      const entry=catalog.projects.find(p=>p.project_id===scope.project);
      if(!entry||typeof entry.trashed!=="boolean")throw Error("Changed ownership");
      // Only the account index is visible for an archived project. A caller
      // handling this signal must clear the original view before unmasking.
      if(entry.trashed)return {archived:true,catalog};
    }
  }
  if(!scope.project)return catalog?{catalog}:undefined;
  const root="/product-api/v2/projects/"+scope.project;
  // A fresh raw-only view has no monthly revisions to validate. The signed-in
  // catalog already checked active ownership. Validate an open raw file on its
  // own endpoint and keep the original checks for every monthly reference.
  if(scope.rawOnly&&scope.syncProjects&&!scope.revisions.length&&!scope.sessions?.length&&
     !scope.parent&&!scope.active&&!scope.sources?.length){
    if(scope.preview&&!(await read(root+"/tables")).ids.includes(scope.preview))throw Error("Changed upload");
    return {catalog};
  }
  const [list,uploads]=await Promise.all([
    read(root+"/datasets"),scope.preview?read(root+"/tables"):null
  ]);
  if(scope.preview&&!uploads.ids.includes(scope.preview))throw Error("Changed upload");
  if(list.project_id!==scope.project || !scope.revisions.every(id=>list.revisions.some(r=>
    r.project_id===scope.project && r.dataset_revision_id===id && r.state==="ready")))
    throw Error("Changed source");
  if(scope.sessions?.length){
    const history=await read(root+"/studio");
    if(!scope.sessions.every(id=>history.ids.includes(id)))throw Error("Changed history");
  }
  if(scope.active){
    const current=await read(root+"/studio/"+scope.active);
    if(current.doc.id!==scope.active || !scope.sources.every(id=>current.doc.refs.some(ref=>ref.id===id)))
      throw Error("Changed report");
  }
  if(scope.parent){
    const base=root+"/datasets/"+scope.revisions[0]+"/briefs/"+scope.parent;
    const path=scope.child?base+"/regions/"+scope.child:base;
    const result=await read(path);
    if(result.task_id!==(scope.child||scope.parent) || result.status!=="completed" ||
       result.report.revision_id!==scope.revisions[0] ||
       (scope.child && result.report.parent_id!==scope.parent))throw Error("Changed evidence");
  }
  if(catalog)return {catalog};
}

// An older success cannot unmask a replacement scope, resume or failed request.
export function guard({scope,verify,mask,deny,apply,clock=Date.now,timers=globalThis}){
  let last=clock(), next=last+PERIOD, active=null, stopped=false, covered=false;
  let previousKey=scope().selected;
  function cancel(){
    if(!active)return;
    const previous=active;
    active=null;
    timers.clearTimeout(previous.timeout);
    previous.abort();
  }
  function cover(){
    if(stopped)return;
    cancel();
    covered=true;
    mask(true);
  }
  function stop(){
    stopped=true;
    cancel();
  }
  function block(){
    if(stopped)return;
    if(!covered)cover();
    stop();
    deny();
  }
  async function probe(){
    if(active||stopped)return;
    const ticket=active=new AbortController();
    const start=clock();
    next=start+PERIOD;
    ticket.timeout=timers.setTimeout(()=>{if(ticket===active)block();},LIMIT);
    const snapshot=scope();
    ticket.preview=snapshot.preview;
    try{
      const verified=await verify(snapshot,ticket.signal);
      if(ticket!==active)return;
      const duration=clock()-start;
      if(duration<0 || duration>=LIMIT)return block();
      if(JSON.stringify(snapshot)!==JSON.stringify(scope())){
        cancel();
        return probe();
      }
      if(verified?.archived&&!apply)return block();
      apply?.(verified);
      cancel();
      if(covered)mask(false);
      covered=false;
    }catch{
      if(ticket!==active)return;
      if(JSON.stringify(snapshot)!==JSON.stringify(scope()) && clock()-start<LIMIT){
        cancel();
        return probe();
      }
      block();
    }
  }
  function wake(){
    last=clock();
    cover();
    return probe();
  }
  function tick(){
    const now=clock(), gap=now-last;
    last=now;
    if(gap<0 || gap>2000)return wake();
    // A newly authorized selection starts its own interval.
    const current=scope();
    // A closed preview must not make a new selection wait behind a file scan.
    // Cover the new view until a fresh check succeeds, with the same time limit.
    if(active?.preview&&current.preview!==active.preview)return wake();
    const key=current.selected;
    if(key!==previousKey){
      previousKey=key;
      if(key&&!covered)next=now+PERIOD;
    }
    if(now>=next)return probe();
  }
  return {tick,wake,cover,block,stop};
}

export function watchAccess(session,scope,dispose,sync){
  if(!document.querySelector('meta[name="access-watch"]'))return dispose;
  const listeners=new AbortController(), html=document.documentElement;
  const mask=value=>{
    html.inert=value;
    html.style.visibility=value?"hidden":"";
    html.style.opacity=value?"0":"";
  };
  const control=guard({
    scope,mask,apply:sync?.apply,
    async verify(current,signal){
      const result=await verifyAccess(session,current,async path=>{
        const response=await fetch(path,{credentials:"same-origin",cache:"no-store",redirect:"error",signal});
        if(!response.ok)throw Error("Unavailable");
        return response.json();
      });
      if(result?.catalog)return {...result,change:await sync.prepare(result.catalog)};
    },
    deny(){
      try{close();}catch{ /* A failed teardown must not retain the old view. */ }
      const zh=html.lang==="zh-CN";
      const main=document.createElement("main");
      main.id="access-stopped";
      main.setAttribute("role","alert");
      const message=document.createElement("p"), action=document.createElement("button");
      message.textContent=zh?"无法确认当前访问权限，内容已清除。请联网后重新核验。":
        "Content cleared because access could not be verified. Reconnect and check again.";
      action.id="access-retry";
      action.textContent=zh?"重新核验":"Check access again";
      action.onclick=()=>location.reload();
      main.append(message,action);
      document.body.replaceChildren(main);
      mask(false);
      action.focus();
    }
  });
  const listen=(target,event,fn)=>target.addEventListener(event,fn,{signal:listeners.signal});
  const resume=()=>document.hidden?control.cover():control.wake();
  listen(document,"visibilitychange",resume);
  listen(document,"freeze",control.cover);
  listen(document,"resume",resume);
  listen(window,"focus",resume);
  listen(window,"offline",control.block);
  listen(window,"online",resume);
  const interval=setInterval(()=>{if(!document.hidden)control.tick();},500);
  function close(){
    clearInterval(interval);
    listeners.abort();
    control.stop();
    dispose();
    mask(false);
  }
  if(document.hidden)control.cover();
  return close;
}
