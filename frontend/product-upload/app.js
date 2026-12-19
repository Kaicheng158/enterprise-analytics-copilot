import {uploadFailure} from "/upload-failure.js";
import {mountRetention} from "/dataset-upload/retention.js";
import {mountViews} from "/dataset-upload/views.js";
import {historyPicker, validTask} from "/dataset-upload/history.js";
import {createCopy, pair, refusal} from "/dataset-upload/copy.js";
// Shared by the standalone page and the authenticated, default-off Workspace.
export function mountUpload(panel, session, onExpired, options={}) {
  const $ = id => panel.querySelector("#"+id);
  const embedded = Boolean(session);
  const state = {csrf:null, projectId:null, revisionId:null};
  const projects = "/product-api/v2/projects";
  const owner = session ? ":" + session.user.user_id : "";
  const projectKey = "pv2_project_id" + owner;
  const revisionKey = "pv2_revision_id" + owner;
  let retention, channel;
  let generation = 0, identity = session, disposed = false;
  const live = ticket => !disposed && panel.isConnected && ticket === generation;
  const guard = ticket => {
    if (!live(ticket)) throw new DOMException("Selection changed","AbortError");
  };
  const copy = options.copy || createCopy(panel, panel.lang || "zh-CN");
  const {show} = copy;
  const fileLabel = () => show($("file-name"), $("dataset-file").files[0]?.name ||
    pair("No file selected", "未选择文件"));
  fileLabel();
  const encodeMetadata = (value) => {
    const bytes = new TextEncoder().encode(JSON.stringify(value));
    let binary = "";
    bytes.forEach((byte) => { binary += String.fromCharCode(byte); });
    return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  };
  function invalidate(message) {
    sessionStorage.removeItem(pinKey);
    resetProject();
    $("project-picker").replaceChildren();
    for (const id of ["project-picker","create-project","dataset-file","upload-dataset"]) $(id).disabled = true;
    show($("project-result"),message);
    options.onError?.(message);
  }
  function expired() {
    invalidate(pair("Session expired. Sign in again.","登录已失效，请重新登录。"));
    state.csrf = null;
    if (!embedded) show($("upload-result"),{state:"unauthorized"});
    onExpired?.();
  }
  async function checkIdentity(ticket) {
    const response = await fetch("/auth-api/my-workspace",{credentials:"same-origin",cache:"no-store"});
    const body = response.ok ? await response.json() : null;
    guard(ticket);
    if (!body || body.principal.session_id !== identity.session_id ||
        body.principal.user_id !== identity.user.user_id) {
      expired();
      throw new Error("Session changed");
    }
  }
  const request = async (path, init = {}) => {
    const ticket = generation;
    guard(ticket);
    const response = init.method==="POST" && options.write ?
      await options.write(path,init,()=>live(ticket)) :
      await fetch(path,{credentials:"same-origin",cache:"no-store",...init});
    const payload = await response.json().catch(() => null);
    guard(ticket);
    if (response.status===401 || response.status===403) expired();
    if (response.status===404) invalidate(pair("Access or version no longer valid. Refresh and select again.","授权或修订已失效，请刷新重新选择。"));
    if (!response.ok || !payload) throw Object.assign(new Error("Request failed"), {
      status:response.status, code:payload?.detail?.code
    });
    if (identity && path.startsWith("/product-api/")) await checkIdentity(ticket);
    guard(ticket);
    if (state.revisionId && path.startsWith(base()+"/history")) {
      const current = await request(revisionPath());
      guard(ticket);
      if (current.dataset_revision_id !== state.revisionId || current.state !== "ready") {
        throw Error("History revision changed");
      }
    }
    if (state.revisionId && path.startsWith(revisionPath()+"/briefs") && payload.report) {
      const current = await request(revisionPath());
      guard(ticket);
      if (current.dataset_revision_id!==payload.report.revision_id ||
          current.normalized_sha256!==payload.report.normalized) throw new Error("Stale evidence");
    }
    guard(ticket);
    return payload;
  };
  let epoch = 0, choice = null, attempt = null;
  let history = null;
  const pinKey = "pv2_history" + owner;
  function pinned() {
    if (!embedded) return null;
    try {
      const pin = JSON.parse(sessionStorage.getItem(pinKey));
      return pin && pin.project === state.projectId && pin.revision === state.revisionId &&
        validTask(pin.parent) && (pin.child === null || validTask(pin.child)) ? pin : null;
    } catch { return null; }
  }
  options.pin = (parent,child=null) => {
    if (embedded) sessionStorage.setItem(pinKey,JSON.stringify({
      project:state.projectId,revision:state.revisionId,parent,child
    }));
  };
  const revisionPath = () => `/product-api/v2/projects/${state.projectId}/datasets/${state.revisionId}`;
  const base = () => revisionPath()+"/briefs";
  const busy = (active) => {
    for (const id of ["submit-brief","accept","reopen","question"]) $(id).disabled = active;
    $("submit-brief").disabled = active || !!choice;
  };
  const reset = () => {
    epoch++;
    options.views?.reset();
    options.saved = null;
    choice = null;
    busy(false);
    $("choice").hidden = $("report").hidden = true;
    $("report").removeAttribute("data-task");
    $("amounts").replaceChildren();
    for (const id of ["basis","proof","formula","source","currency","finding","coverage","brief-status"]) show($(id),"");
    $("brief-status").dataset.state = $("brief-status").dataset.reason = "";
  };
  options.clearReport = reset;
  const status = (code, text, reason = "") => {
    $("brief-status").dataset.state = code;
    $("brief-status").dataset.reason = reason;
    show($("brief-status"),text);
  };
  if (embedded) options.views = mountViews({
    report:$("report"),show,read:request,
    denied() {
      reset();
      status("error",pair("Unable to verify access or evidence. Reopen an authorized result.",
        "无法复核权限或证据，请重开已授权的结果。"));
    }
  });
  const value = (name,text) => {
    const span = document.createElement("span");
    span.dataset.field = name;
    show(span,text);
    return span;
  };
  function render(view) {
    const {report:r,task_id:task} = view;
    if (r.revision_id !== state.revisionId) throw new Error("Revision changed");
    const [a,b] = r.months;
    const label = (en,zh) => { const span=document.createElement("span"); show(span,pair(en,zh)); return span; };
    const direction = {"上升":"increased","下降":"decreased","持平":"were unchanged"}[r.direction];
    $("finding").replaceChildren(b,label(" vs "," 较 "),a,label(" · Sales "," 销售额"),
      value("direction",pair(direction,r.direction)),label(" · Monthly change "," · 环比 "),
      value("rate",r.rate==="不适用" ? pair("N/A",r.rate) : r.rate));
    show($("coverage"),pair("Only the last two months are covered. This cannot identify causes or anomalies in other months.","全期未覆盖。只比较文件末两个月，不能判断其他月份有无异常或变化原因。"));
    show($("currency"),r.currency);
    $("amounts").replaceChildren(...r.months.map((month,i) => {
      const row = document.createElement("tr");
      for (const text of [month,r.amounts[i],pair(r.source_rows[i].join(", "),r.source_rows[i].join("、"))]) show(row.insertCell(),text);
      return row;
    }));
    $("formula").replaceChildren(r.amounts[1]," − ",r.amounts[0]," = ",value("delta",r.delta),
      " ",r.currency,r.rate==="不适用" ?
      label(". No relative change for a nonpositive baseline.","。前月金额非正，不计算相对变化。") :
      label(". Change = difference ÷ previous total × 100%.","。环比 = 差额 ÷ 前月合计 × 100%。"));
    const sheet = r.sheet ? " · "+r.sheet : "";
    show($("source"),pair(`${r.filename} · Version ${r.revision}${sheet} · Row numbers include the header`,
      `${r.filename} · 修订 ${r.revision}${sheet} · 行号含表头`));
    show($("basis"),pair(`Summed ${r.measure} by ${r.period_field}. Checked ${r.coverage} months and compared the last two. Amounts and rates use two decimals.`,
      `按 ${r.period_field} 汇总 ${r.measure}，核对 ${r.coverage} 个月后只取末两期。金额与变化率保留两位小数。`));
    const taskLine = embedded ? "\n"+task : "";
    show($("proof"),pair(`Version ID ${r.revision_id}\nData digest ${r.normalized}\nAggregate receipt ${r.receipts[0]}\nSummary receipt ${r.receipts[1]}${taskLine}`,
      `修订标识 ${r.revision_id}\n数据摘要 ${r.normalized}\n聚合回执 ${r.receipts[0]}\n汇总回执 ${r.receipts[1]}${taskLine}`));
    $("report").dataset.task = task;
    if (embedded) {
      const pin = options.saved;
      if (pin) options.pin(task,pin.child);
      else sessionStorage.removeItem(pinKey);
    }
    options.views?.bind(base()+"/"+task,view);
    $("report").hidden = false;
    status("completed",r.confirmed ? pair("Verified the two months you confirmed.","已按确认范围核验末两个月") : pair("Verified the last two months of this version.","已核验此修订的末两个月"));
  }
  const post = (body, key) => ({
    method:"POST", headers:{"X-CSRF-Token":state.csrf, "Content-Type":"application/json",
      ...(key ? {"Idempotency-Key":key} : {})}, body:JSON.stringify(body),
  });
  async function follow(id, turn, reopen) {
    const path = base()+"/"+id;
    let next = Date.now() + (reopen ? 0 : 11000);
    const until = Date.now()+90000;
    while (turn===epoch && Date.now()<until) {
      const result = await request(path);
      if (turn!==epoch) return;
      if (result.task_id!==id) throw new Error("Task changed");
      if (result.status==="completed") return render(result);
      if (!["queued","running"].includes(result.status)) {
        return status(result.status,pair("Verification incomplete. Ask the local administrator to check this task.","未完成核验，请联系本地管理员检查任务。"));
      }
      status(result.status,result.status==="queued" ? pair("Queued for calculation…","已入队，等待核算…") : pair("Checking data and receipts…","正在核对数据和回执…"));
      if (Date.now()>=next) {
        await request(path+"/resume",post({}));
        next = Date.now()+11000;
      }
      await new Promise(resolve => setTimeout(resolve,700));
    }
    if (turn===epoch) status("pending",pair("Still pending. Reopen the brief later.","仍未完成，请稍后重开查看。"));
  }
  async function perform(fn) {
    reset();
    const turn = epoch;
    busy(true);
    try { await fn(turn); }
    catch (_) {
      if (turn===epoch) status("error",pair("Unable to verify. Check access and version, or reopen the brief.","未能核验，请检查登录、权限和修订，或重开查看。"));
    } finally { if (turn===epoch) busy(false); }
  }
  // Historical navigation is GET-only. Never fall through to latest or resume.
  options.openSaved = (parent,child=null) => {
    if (!embedded || !validTask(parent) || (child !== null && !validTask(child))) return;
    $("question").value = "";
    attempt = null;
    return perform(async turn => {
      status("checking",pair("Checking saved brief…","正在核对历史月报…"));
      const reply = await request(base()+"/"+parent);
      if (turn!==epoch) return;
      if (reply.task_id!==parent || reply.status!=="completed") throw Error("history");
      options.saved = {parent,child};
      render(reply);
      const heading = $("finding");
      heading.tabIndex = -1;
      if (heading.offsetWidth) heading.focus();
    });
  };
  function reopen() {
    return perform(async turn => {
      const latest = await request(base());
      if (turn!==epoch) return;
      if (latest.task_id) return follow(latest.task_id,turn,true);
      status("empty",pair("No brief yet for this version.","此修订还没有简报。"));
    });
  }
  function selectRevision(r, restore) {
    retention?.select(r);
    reset();
    attempt = null;
    $("question").value = "";
    $("brief").hidden = !(state.monthly && r?.state==="ready");
    options.onSelection?.($("brief").hidden ? null : r);
    show($("selected"),$("brief").hidden ? "" : pair(
      `${r.original_filename} · Version ${r.revision_number}`,
      `已选择 ${r.original_filename} · 修订 ${r.revision_number}`));
    history?.remove();
    if (!$("brief").hidden && embedded) {
      history = historyPicker({show,request,path:base(),project:state.projectId,revision:state.revisionId,
        open:id=>options.openSaved(id),failed:reset});
      $("ask").before(history);
      const pin = pinned();
      if (restore && pin) return options.openSaved(pin.parent,pin.child);
    }
    if (!$("brief").hidden && restore) return reopen();
  }
  function submit(confirmation) {
    const question = $("question").value;
    if (!question.trim()) return status("empty",pair("Enter a sales question.","请输入销售额问题。"));
    if (!attempt || attempt.question!==question) attempt = {question,key:crypto.randomUUID()};
    const {key} = attempt;
    return perform(async turn => {
      status("checking",pair("Checking the question and data…","正在核对问题和数据…"));
      const reply = await request(base(),post({question,confirmation},key));
      if (turn!==epoch) return;
      if (reply.status==="confirm") {
        choice = reply.confirmation;
        $("choice").hidden = false;
        const [a,b] = reply.months;
        return status("confirm",pair(`The full period is not covered. Compare total sales across all regions for ${b} and ${a} only? Other months will not be checked.`,reply.message));
      }
      if (reply.status==="unsupported") return status(reply.status,refusal(reply),reply.reason);
      return follow(reply.task_id,turn,false);
    });
  }
  $("ask").addEventListener("submit",e => { e.preventDefault(); if (!choice) submit(); });
  $("accept").onclick = () => submit(choice);
  $("cancel").onclick = () => { reset(); attempt=null; status("cancelled",pair("Cancelled. No task was created.","已取消，未创建任务。")); };
  $("question").oninput = () => { reset(); attempt=null; };
  $("reopen").onclick = reopen;
  function resetRevision() {
    generation++;
    state.revisionId = null;
    sessionStorage.removeItem(revisionKey);
    $("revision-picker").value = "";
    $("load-preview").disabled = true;
    $("upload-dataset").disabled = !state.projectId;
    show($("preview-result"),"");
    show($("upload-result"),"");
    selectRevision(null);
    return generation;
  }
  function resetProject() {
    retention?.list([]);
    state.projectId = null;
    sessionStorage.removeItem(projectKey);
    $("dataset-file").value = ""; fileLabel();
    $("dataset-file").disabled = true;
    $("revision-picker").replaceChildren();
    $("revision-picker").disabled = true;
    show($("project-result"),"");
    return resetRevision();
  }
  function fill(select, label, entries, selected) {
    const option = (name,id) => { const item=new Option("",id); show(item,name); return item; };
    select.replaceChildren(option(label,""), ...entries.map(([id,name]) => option(name,id)));
    select.value = selected || "";
    select.disabled = !entries.length;
  }
  function preview(r, data) {
    if (!data.values_redacted || data.project_id!==state.projectId ||
      data.dataset_revision_id!==r.dataset_revision_id || data.asset_id!==r.asset_id ||
      data.asset_revision_id!==r.asset_revision_id) throw new Error("Invalid preview");
    const host = $("preview-result");
    show(host,"");
    for (const source of data.tables) {
      const table = document.createElement("table");
      show(table.createCaption(),pair(`${r.original_filename} · Version ${r.revision_number} · ${source.total_rows} rows · Redacted`, `${r.original_filename} · 修订 ${r.revision_number} · ${source.total_rows} 行 · 已脱敏`));
      const head = table.createTHead().insertRow();
      for (const col of source.columns) {
        const th = document.createElement("th");
        th.scope = "col";
        show(th,col.name+(col.unit ? " · "+col.unit : ""));
        head.append(th);
      }
      const tbody = table.createTBody();
      for (const row of source.rows) {
        const tr = tbody.insertRow();
        for (const cell of row) show(tr.insertCell(),cell.value===null ? pair("Empty","空") : "•••");
      }
      host.append(table);
    }
    host.firstElementChild.dataset.revision = r.dataset_revision_id;
  }
  async function openRevision(id, restore, uploaded=null) {
    const ticket = resetRevision();
    if (!id) return;
    $("revision-picker").value = id;
    show($("preview-result"),pair("Checking version…","正在核对修订…"));
    try {
      const path = projects+"/"+state.projectId+"/datasets/"+id;
      const r = await request(path);
      guard(ticket);
      if (r.state!=="ready" || r.project_id!==state.projectId || r.dataset_revision_id!==id ||
          (uploaded && r.normalized_sha256!==uploaded.normalized_sha256)) throw new Error("Revision mismatch");
      const data = await request(path+"/preview");
      guard(ticket);
      const current = await request(path);
      guard(ticket);
      if (current.dataset_revision_id!==id || current.normalized_sha256!==r.normalized_sha256) throw new Error("Changed revision");
      preview(r,data);
      state.revisionId = id;
      sessionStorage.setItem(revisionKey,id);
      $("load-preview").disabled = false;
      if (uploaded) show($("upload-result"), embedded ? pair("Saved and verified "+r.original_filename,"已保存并核验 "+r.original_filename) : r);
      await selectRevision(r,restore);
    } catch (_) {
      if (live(ticket)) {
        resetRevision();
        show($("preview-result"),pair("Unable to verify this version. Select it again.","无法核对修订，请重新选择。"));
        if (uploaded) show($("upload-result"),pair("Could not verify the uploaded version.","未能核对已上传的修订。"));
      }
    }
  }
  const retentionPath = () => projects+"/"+state.projectId+"/retention";
  function forgetSelection() {
    sessionStorage.removeItem(pinKey);
    $("dataset-file").value = ""; fileLabel();
    $("revision-picker").replaceChildren();
    $("revision-picker").disabled = true;
    return resetRevision();
  }
  async function retire(id,action) {
    const project = state.projectId;
    const ticket = forgetSelection();
    retention.notice(pair("Checking cleanup status…","正在核对清理状态…"));
    for (const key of ["project-picker","create-project","dataset-file","upload-dataset"]) $(key).disabled=true;
    try {
      await request(retentionPath()+"/"+id,post({action,confirm_revision:id}));
      guard(ticket);
      await listRevisions(ticket,null);
    } catch {
      if (live(ticket)) retention.notice(pair("Status unconfirmed. Refresh before retrying.",
        "尚未确认状态，请刷新后再操作。"));
    } finally {
      // Other tabs only receive an invalidation hint, never data or an instruction to delete.
      if (!disposed) channel?.postMessage({project,id});
      if (live(ticket)) {
        $("project-picker").disabled=$("create-project").disabled=false;
        updateControls();
      }
    }
  }
  async function listRevisions(ticket, selected, uploaded=null) {
    if (retention) {
      const {items} = await request(retentionPath());
      guard(ticket);
      retention.list(items);
      if (items.some(row => row.id===selected)) sessionStorage.removeItem(pinKey);
    }
    const list = await request(projects+"/"+state.projectId+"/datasets");
    guard(ticket);
    if (list.project_id!==state.projectId) throw new Error("Project changed");
    const rows = list.revisions.filter(r => r.state==="ready" && r.project_id===state.projectId);
    if (uploaded && !rows.some(r => r.dataset_revision_id===selected)) rows.push(uploaded);
    fill($("revision-picker"),pair("Choose a saved version","选择一个已保存的修订"),rows.map(r => [
      r.dataset_revision_id, pair(`${r.dataset_name} · ${r.original_filename} · Version ${r.revision_number}`, `${r.dataset_name} · ${r.original_filename} · 修订 ${r.revision_number}`)
    ]),null);
    if (selected && rows.some(r => r.dataset_revision_id===selected)) {
      await openRevision(selected,!uploaded,uploaded);
    }
  }
  async function openProject(id, revision=null) {
    const ticket = resetProject();
    $("project-picker").value = id || "";
    if (!id) return;
    state.projectId = id;
    sessionStorage.setItem(projectKey,id);
    try {
      await listRevisions(ticket,revision);
    } catch (_) {
      if (live(ticket)) invalidate(pair("Could not load versions. Refresh to retry.","无法载入修订，请刷新。"));
    }
  }
  async function listProjects(ticket,id,revision) {
    const workspace = await request("/product-api/v2/workspace");
    guard(ticket);
    const entries = workspace.projects.map(p => [p.project_id,p.name]);
    fill($("project-picker"),pair("Choose a project","选择项目"),entries,null);
    $("create-project").disabled = false;
    if (id && entries.some(([key]) => id===key)) await openProject(id,revision);
  }
  function updateControls() {
    $("dataset-file").disabled = !state.projectId;
    $("upload-dataset").disabled = !state.projectId;
  }
  $("project-picker").onchange = async () => {
    const id = $("project-picker").value;
    await openProject(id);
    if (!disposed && id===state.projectId) updateControls();
  };
  $("revision-picker").onchange = () => {
    $("dataset-file").value = ""; fileLabel();
    openRevision($("revision-picker").value,true);
  };
  $("load-preview").onclick = () => openRevision(state.revisionId,true);
  $("dataset-file").onchange = () => { fileLabel(); resetRevision(); };
  $("dataset-schema").oninput = $("dataset-name").oninput = () => {
    // Draft edits cannot invalidate the outstanding list of authorized projects.
    if (state.projectId && !$("dataset-file").disabled) resetRevision();
  };
  let creation=null;
  $("create-project").onclick = async () => {
    const name = $("project-name").value;
    if (!creation || creation.name!==name) creation={name,key:crypto.randomUUID()};
    const ticket = resetProject();
    $("project-picker").disabled = $("create-project").disabled = true;
    try {
      const result = await request(projects,post({ contract_version:"create-private-project-v2", name },creation.key));
      guard(ticket);
      await listProjects(ticket,result.project_id,null);
      if (!disposed && result.project_id===state.projectId) {
        updateControls();
        show($("project-result"), embedded ? pair("Selected "+result.name,"已选择 "+result.name) : result);
      }
    } catch (_) {
      if (live(ticket)) {
        $("create-project").disabled = $("project-picker").disabled = false;
        show($("project-result"),pair("Could not create project. Check its name.","无法创建项目，请核对名称。"));
      }
    }
  };
  $("upload-dataset").onclick = async () => {
    const ticket = resetRevision();
    const file = $("dataset-file").files[0];
    if (!state.projectId || !file) return show($("upload-result"),pair("Choose a project and file first.","请先选择项目和文件。"));
    $("upload-dataset").disabled = true;
    let sent = false;
    try {
      const metadata = encodeMetadata({contract_version:"dataset-upload-v1",dataset_name:$("dataset-name").value,
        filename:file.name,columns:JSON.parse($("dataset-schema").value)});
      const bytes = await file.arrayBuffer();
      const raw = await crypto.subtle.digest("SHA-256",await new Blob([metadata,"\0",bytes]).arrayBuffer());
      const digest = Array.from(new Uint8Array(raw),b => b.toString(16).padStart(2,"0")).join("");
      guard(ticket);
      sent = true;
      const result = await request(projects+"/"+state.projectId+"/datasets",{
        method:"POST",headers:{"Content-Type":file.type || "application/octet-stream",
          "X-CSRF-Token":state.csrf,"Idempotency-Key":"upload_"+digest,"X-Dataset-Metadata":metadata},body:file,
      });
      guard(ticket);
      if (result.project_id!==state.projectId || result.state!=="ready") throw new Error("Invalid upload");
      await listRevisions(ticket,result.dataset_revision_id,result);
    } catch (error) {
      if (live(ticket)) show($("upload-result"),uploadFailure(error,sent,pair));
    } finally {
      if (live(ticket)) $("upload-dataset").disabled = false;
    }
  };
  async function initialize() {
    const project = sessionStorage.getItem(projectKey);
    const revision = sessionStorage.getItem(revisionKey);
    const ticket = resetProject();
    try {
      identity = identity || await request("/auth-api/session");
      guard(ticket);
      state.csrf = identity.csrf_token;
      const config = await request("/product-api/config");
      guard(ticket);
      state.monthly = config.monthly_brief === true;
      if (embedded && config.retention===true) {
        retention = mountRetention($("preview-result").parentElement,show,retire);
        channel = new BroadcastChannel("workspace-retention-v1"+owner);
        channel.onmessage = ({data}) => {
          if (!state.projectId || data?.project!==state.projectId) return;
          if (data.id===state.revisionId || data.id===$("revision-picker").value) forgetSelection();
          const ticket = generation;
          listRevisions(ticket,null).then(()=>{
            if (live(ticket)) $("revision-picker").value=state.revisionId || "";
          }).catch(()=>{
            if (live(ticket)) invalidate(pair("Refresh to verify access.","请刷新核对授权。"));
          });
        };
      }
      guard(ticket);
      await listProjects(ticket,project,revision);
      if (!disposed) updateControls();
    } catch (_) {
      if (live(ticket)) invalidate(pair("Sign in and refresh to load projects.","请登录后刷新以载入项目。"));
    }
  }
  options.accessScope = () => ({
    project:state.projectId, selected:state.revisionId,
    revisions:state.revisionId?[state.revisionId]:[],
    parent:$("report")?.dataset.task, child:$("region-answer")?.dataset.task
  });
  options.check = async () => {
    const ticket = generation;
    try {
      await checkIdentity(ticket);
      if (state.revisionId) {
        const current = await request(revisionPath());
        guard(ticket);
        if (current.dataset_revision_id !== state.revisionId || current.state !== "ready") throw Error("Changed");
      }
    } catch {
      if (live(ticket)) invalidate(pair("Access could not be verified. Refresh to retry.","授权或修订已失效，请刷新重新选择。"));
    }
  };
  initialize();
  return () => { disposed=true; channel?.close(); generation++; reset(); panel.replaceChildren(); };
}

const standalone = document.querySelector("main#dataset-panel");
if (standalone) {
  const dispose = mountUpload(standalone,null,null);
  if ("BroadcastChannel" in window) {
    const changes = new BroadcastChannel("eac-session-change");
    changes.onmessage = () => { dispose(); location.reload(); };
  }
  window.addEventListener("pagehide",dispose);
  window.addEventListener("pageshow",event => { if (event.persisted) location.reload(); });
}
