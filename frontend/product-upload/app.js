(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const state = {
    csrf: null,
    projectId: sessionStorage.getItem("pv2_project_id"),
    revisionId: sessionStorage.getItem("pv2_dataset_revision_id"),
  };
  const show = (target, value) => { target.textContent = typeof value === "string" ? value : JSON.stringify(value, null, 2); };
  const encodeMetadata = (value) => {
    const bytes = new TextEncoder().encode(JSON.stringify(value));
    let binary = "";
    bytes.forEach((byte) => { binary += String.fromCharCode(byte); });
    return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  };
  const request = async (path, options = {}) => {
    const response = await fetch(path, { credentials:"same-origin", cache:"no-store", ...options });
    const payload = await response.json().catch(() => ({ detail:{ code:"invalid_response", message:"Invalid local response" } }));
    if (response.status===401) {
      state.csrf = state.projectId = state.revisionId = null;
      for (const key of ["pv2_project_id","pv2_dataset_revision_id","pv2_project_idempotency_key"]) sessionStorage.removeItem(key);
      selectRevision(null);
      for (const id of ["preview-result","upload-result"]) show($(id),"");
      show($("project-result"),"登录已失效，请重新登录并选择修订。");
    }
    if (!response.ok) {
      const error = new Error(`${payload.detail?.code || "request_failed"}: ${payload.detail?.message || "Request failed"}`);
      error.payload = payload;
      throw error;
    }
    return payload;
  };
  let epoch = 0, choice = null, attempt = null;
  const revisionPath = () => `/product-api/v2/projects/${state.projectId}/datasets/${state.revisionId}`;
  const base = () => revisionPath()+"/briefs";
  const busy = (active) => {
    for (const id of ["submit-brief","accept","reopen","question"]) $(id).disabled = active;
    $("submit-brief").disabled = active || !!choice;
  };
  const reset = () => {
    epoch++;
    choice = null;
    busy(false);
    $("choice").hidden = $("report").hidden = true;
    $("report").removeAttribute("data-task");
    $("amounts").replaceChildren();
    for (const id of ["basis","proof","formula","source","currency","finding","coverage","brief-status"]) show($(id),"");
    $("brief-status").dataset.state = $("brief-status").dataset.reason = "";
  };
  const status = (code, text, reason = "") => {
    $("brief-status").dataset.state = code;
    $("brief-status").dataset.reason = reason;
    show($("brief-status"),text);
  };
  const value = (name,text) => {
    const span = document.createElement("span");
    span.dataset.field = name;
    show(span,text);
    return span;
  };
  function render({report:r,task_id:task}) {
    if (r.revision_id !== state.revisionId) throw new Error("Revision changed");
    const [a,b] = r.months;
    $("finding").replaceChildren(b," 较 ",a," 销售额",value("direction",r.direction),
      " · 环比 ",value("rate",r.rate));
    show($("coverage"),"全期未覆盖。只比较文件末两个月，不能判断其他月份有无异常或变化原因。");
    show($("currency"),r.currency);
    $("amounts").replaceChildren(...r.months.map((month,i) => {
      const row = document.createElement("tr");
      for (const text of [month,r.amounts[i],r.source_rows[i].join("、")]) show(row.insertCell(),text);
      return row;
    }));
    $("formula").replaceChildren(r.amounts[1]," − ",r.amounts[0]," = ",value("delta",r.delta),
      " ",r.currency,"。",r.rate==="不适用" ? "前月金额非正，不计算相对变化。" : "环比 = 差额 ÷ 前月合计 × 100%。");
    show($("source"),`${r.filename} · 修订 ${r.revision}${r.sheet ? " · "+r.sheet : ""} · 行号含表头`);
    show($("basis"),`按 ${r.period_field} 汇总 ${r.measure}，核对 ${r.coverage} 个月后只取末两期。金额与变化率保留两位小数。`);
    show($("proof"),`修订标识 ${r.revision_id}\n数据摘要 ${r.normalized}\n聚合回执 ${r.receipts[0]}\n汇总回执 ${r.receipts[1]}`);
    $("report").dataset.task = task;
    $("report").hidden = false;
    status("completed",r.confirmed ? "已按确认范围核验末两个月" : "已核验此修订的末两个月");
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
      if (result.status==="completed") return render(result);
      if (!["queued","running"].includes(result.status)) {
        return status(result.status,"未完成核验，请联系本地管理员检查任务。");
      }
      status(result.status,result.status==="queued" ? "已入队，等待核算…" : "正在核对数据和回执…");
      if (Date.now()>=next) {
        await request(path+"/resume",post({}));
        next = Date.now()+11000;
      }
      await new Promise(resolve => setTimeout(resolve,700));
    }
    if (turn===epoch) status("pending","仍未完成，请稍后重开查看。");
  }
  async function perform(fn) {
    reset();
    const turn = epoch;
    busy(true);
    try { await fn(turn); }
    catch (_) {
      if (turn===epoch) status("error","未能核验，请检查登录、权限和修订，或重开查看。");
    } finally { if (turn===epoch) busy(false); }
  }
  function reopen() {
    return perform(async turn => {
      const latest = await request(base());
      if (turn!==epoch) return;
      if (latest.task_id) return follow(latest.task_id,turn,true);
      status("empty","此修订还没有简报。");
    });
  }
  function selectRevision(r, restore) {
    reset();
    attempt = null;
    $("question").value = "";
    $("brief").hidden = !(state.monthly && r?.state==="ready");
    show($("selected"),$("brief").hidden ? "" : `已选择 ${r.original_filename} · 修订 ${r.revision_number}`);
    if (!$("brief").hidden && restore) return reopen();
  }
  function submit(confirmation) {
    const question = $("question").value;
    if (!attempt || attempt.question!==question) attempt = {question,key:crypto.randomUUID()};
    const {key} = attempt;
    return perform(async turn => {
      status("checking","正在核对问题和数据…");
      const reply = await request(base(),post({question,confirmation},key));
      if (turn!==epoch) return;
      if (reply.status==="confirm") {
        choice = reply.confirmation;
        $("choice").hidden = false;
        return status("confirm",reply.message);
      }
      if (reply.status==="unsupported") return status(reply.status,reply.message,reply.reason);
      return follow(reply.task_id,turn,false);
    });
  }
  $("ask").addEventListener("submit",e => { e.preventDefault(); if (!choice) submit(); });
  $("accept").onclick = () => submit(choice);
  $("cancel").onclick = () => { reset(); attempt=null; status("cancelled","已取消，未创建任务。"); };
  $("question").oninput = () => { reset(); attempt=null; };
  $("reopen").onclick = reopen;
  $("dataset-file").addEventListener("change",() => selectRevision(null));
  window.addEventListener("pageshow",event => { if (event.persisted) location.reload(); });
  window.addEventListener("pagehide",reset);
  const initialize = async () => {
    try {
      const session = await request("/auth-api/session");
      state.csrf = session.csrf_token;
      state.monthly = (await request("/product-api/config")).monthly_brief === true;
      if (state.monthly && state.projectId && state.revisionId) {
        const revision = await request(revisionPath()).catch(() => null);
        if (revision?.dataset_revision_id===state.revisionId) selectRevision(revision,true);
      }
      if (state.projectId) show($("project-result"), { project_id: state.projectId, resumed_from_session: true });
    } catch (_) {
      show($("project-result"), "Sign in through the local Workspace first, then return to /dataset-upload/.");
    }
  };
  $("create-project").addEventListener("click", async () => {
    const button = $("create-project"); button.disabled = true;
    const keyName = "pv2_project_idempotency_key";
    const key = sessionStorage.getItem(keyName) || crypto.randomUUID();
    sessionStorage.setItem(keyName, key);
    try {
      const result = await request("/product-api/v2/projects", {
        method:"POST",
        headers:{ "Content-Type":"application/json", "X-CSRF-Token":state.csrf, "Idempotency-Key":key },
        body:JSON.stringify({ contract_version:"create-private-project-v2", name:$("project-name").value }),
      });
      if (result.project_id!==state.projectId) {
        state.revisionId = null;
        sessionStorage.removeItem("pv2_dataset_revision_id");
        selectRevision(null);
      }
      state.projectId = result.project_id;
      sessionStorage.setItem("pv2_project_id", state.projectId);
      show($("project-result"), result);
    } catch (error) { show($("project-result"), error.payload || error.message); }
    finally { button.disabled = false; }
  });
  $("upload-dataset").addEventListener("click", async () => {
    const button = $("upload-dataset"); button.disabled = true;
    try {
      if (!state.projectId) throw new Error("Create or resume a Project first.");
      const file = $("dataset-file").files[0];
      if (!file) throw new Error("Choose one synthetic CSV or XLSX file.");
      selectRevision(null);
      const columns = JSON.parse($("dataset-schema").value);
      const bytes = await file.arrayBuffer();
      const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (byte) => byte.toString(16).padStart(2,"0")).join("");
      const keyName = `pv2_upload_key_${state.projectId}_${digest}`;
      const key = sessionStorage.getItem(keyName) || crypto.randomUUID();
      sessionStorage.setItem(keyName, key);
      const metadata = encodeMetadata({ contract_version:"dataset-upload-v1", dataset_name:$("dataset-name").value, filename:file.name, columns });
      const result = await request(`/product-api/v2/projects/${state.projectId}/datasets`, {
        method:"POST",
        headers:{ "Content-Type":file.type || "application/octet-stream", "X-CSRF-Token":state.csrf, "Idempotency-Key":key, "X-Dataset-Metadata":metadata },
        body:file,
      });
      state.revisionId = result.dataset_revision_id;
      sessionStorage.setItem("pv2_dataset_revision_id", state.revisionId);
      show($("upload-result"), result);
      selectRevision(result,false);
    } catch (error) { show($("upload-result"), error.payload || error.message); }
    finally { button.disabled = false; }
  });
  $("load-preview").addEventListener("click", async () => {
    try {
      if (!state.projectId || !state.revisionId) throw new Error("Store a validated Dataset first.");
      show($("preview-result"), await request(`/product-api/v2/projects/${state.projectId}/datasets/${state.revisionId}/preview`));
    } catch (error) { show($("preview-result"), error.payload || error.message); }
  });
  initialize();
})();
