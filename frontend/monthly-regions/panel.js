import {historyPicker} from "/dataset-upload/history.js";
import {pair} from "/dataset-upload/copy.js";
// Installed only on the opt-in regional instance. The existing shell owns revision selection.
import {mountUpload as mountBase} from "/monthly-regions/base.js";

function node(tag, id, text) {
  const el = document.createElement(tag);
  if (id) el.id = id;
  if (text !== undefined) el.textContent = text;
  return el;
}

function render(target, task, report, show) {
  const r = report;
  const leaders = r.leaders.length
    ? r.leaders.join("、") + (r.leaders.length > 1 ? "并列" : "") +
      "负贡献最大" + (r.leaders.length > 1 ? "，各" : "，") + r.rows[0][3] + " " + r.currency
    : "没有地区产生负贡献";
  const direction = r.delta === "0.00" ? "持平" : r.delta.startsWith("-") ? "下降" : "上升";
  const summary = node("h4", "region-finding");
  const enDirection = {"下降":"fell","上升":"rose","持平":"were flat"}[direction];
  const enLeaders = r.leaders.length
    ? r.leaders.join(", ") + (r.leaders.length > 1 ? " tied for the largest drag at " : " had the largest drag at ") +
      r.rows[0][3] + " " + r.currency + (r.leaders.length > 1 ? " each." : ".")
    : "No region made a negative contribution.";
  show(summary, pair("Total sales " + enDirection + ". " + enLeaders,
    "销售额整体" + direction + "。" + leaders + "。"));
  const formula = node("p", "region-equation", r.equation + " " + r.currency);
  const scroll = node("div", "region-scroll");
  const table = node("table", "region-table");
  show(table.createCaption(), pair("Sales · " + r.currency + " · Later minus earlier",
    "销售额 · " + r.currency + " · 后期减前期"));
  const head = table.createTHead().insertRow();
  for (const title of [pair("Region","地区"), ...r.months, pair("Change","差额"), pair("Rows (earlier / later)","来源行（前 / 后）")]) {
    const th = node("th"); show(th, title);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  for (const [name, a, b, delta, x, y] of r.rows) {
    const row = body.insertRow();
    for (const text of [name, a, b, delta, x+" / "+y]) row.insertCell().textContent = text;
    if (r.leaders.includes(name)) row.className = "largest-drop";
  }
  scroll.append(table);
  const citations = node("details");
  const title = node("summary"), proof = node("pre", "region-proof");
  show(title, pair("Check regional calculation and receipts","核对地区口径与回执"));
  const details = (basis,version,digest,brief,question) => [
    basis, version+" "+r.revision_id, digest+" "+r.normalized, brief+" "+r.parent_id,
    ...r.parent_receipts, question+" "+task, ...r.receipts
  ].join("\n");
  show(proof, pair(
    details(`Same version and months. Grouped ${r.measure} by ${r.region_field}. Row numbers include the header.`,
      "Version","Data digest","Monthly brief","Follow-up"),
    details(`沿用上方修订与两期，按 ${r.region_field} 拆分 ${r.measure}，行号含表头。`,
      "修订","数据摘要","月报","追问")));
  citations.append(title, proof);
  const limit = node("p", "region-limit");
  show(limit, pair("Negative changes reduce the total. Both monthly totals reconcile. Contributions do not establish cause.",
    "负值表示对总差额的负贡献。金额已与两期合计核对，不能推断因果。"));
  target.replaceChildren(summary, formula, scroll, limit, citations);
  target.dataset.task = task;
}

export function mountUpload(panel, session, onExpired, options) {
  const dispose = mountBase(panel, session, onExpired, options);
  const {show} = options.copy;
  const get = id => panel.querySelector("#" + id);
  const report = get("report");
  let clear = () => {};
  function attach() {
    clear();
    if (report.hidden || !report.dataset.task) return;
    const parent = report.dataset.task;
    const revision = get("revision-picker").value;
    const project = get("project-picker").value;
    const base = "/product-api/v2/projects/" + project + "/datasets/" + revision;
    const root = base + "/briefs/" + parent + "/regions";
    const box = node("section", "regions");
    const form = node("form");
    form.noValidate = true;
    const label = node("label");
    const caption = node("span");
    show(caption,pair("Ask about regional contributions for these months","追问这两个月的地区贡献"));
    label.append(caption);
    const field = node("input", "region-question");
    field.required = true;
    field.maxLength = 400;
    field.autocomplete = "off";
    show(field,pair("Which region dragged down sales?","例如，哪个地区拖累了销售？"), "placeholder");
    label.append(field);
    const submit = node("button", "region-submit");
    show(submit,pair("Check regions","核对地区"));
    form.append(label, submit);
    const status = node("p", "region-status");
    status.setAttribute("role", "status");
    const answer = node("div", "region-answer");
    box.append(form, status, answer);
    report.append(box);
    const abort = new AbortController();
    clear = () => { abort.abort(); box.remove(); };
    const current = () => box.isConnected && !abort.signal.aborted && !report.hidden &&
      report.dataset.task === parent && revision === get("revision-picker").value &&
      project === get("project-picker").value;

    async function request(url, body, key) {
      if (!current()) throw Error("changed");
      const init = {signal:abort.signal, credentials:"same-origin", cache:"no-store"};
      if (body) Object.assign(init, {method:"POST", body:JSON.stringify(body),
        headers:{"Content-Type":"application/json","X-CSRF-Token":session.csrf_token,
          ...(key ? {"Idempotency-Key":key} : {})}});
      const response = body && options.write ?
        await options.write(url,init,current) : await fetch(url,init);
      if (!current()) throw Error("changed");
      if ([401,403].includes(response.status)) onExpired();
      if ([404,409].includes(response.status)) {
        options.clearReport();
        show(get("brief-status"),pair("Cannot verify access or receipts. Reopen an authorized brief.","无法核验授权或回执，请重开已授权的月报。"));
        options.check();
      }
      if (!response.ok) throw Error("unavailable");
      const result = await response.json();
      if (!current()) throw Error("changed");
      return result;
    }
    async function identity() {
      const {principal} = await request("/auth-api/my-workspace");
      if (principal.session_id !== session.session_id || principal.user_id !== session.user.user_id) {
        clear();
        onExpired();
        throw Error("changed");
      }
    }
    async function lookup(question, savedId=null) {
      if (submit.disabled) return;
      field.disabled = submit.disabled = true;
      options.views?.regional(null);
      answer.replaceChildren();
      delete answer.dataset.task;
      show(status, question ? pair("Checking all regions…","正在核对全部地区…") : pair("Looking for a previous follow-up…","正在检查已有追问…"));
      try {
        await identity();
        const start = savedId ? {task_id:savedId} : question ? await request(root, {question}, crypto.randomUUID()) : await request(root);
        if (!current()) return;
        if (!start.task_id) {
          const message = start.reason==="no_region" ? "No region column. Upload monthly totals by region." :
            start.reason==="too_many" ? "More than 100 regions. A complete check is unavailable." :
            "Ask about sales changes across all regions in this brief. Causes cannot be inferred.";
          show(status, start.message ? pair(message,start.message) : "");
          return;
        }
        const path = root + "/" + start.task_id;
        const until = Date.now() + 90000;
        let resume = Date.now() + (question ? 11000 : 0);
        while (current() && Date.now() < until) {
          const view = await request(path);
          if (view.task_id !== start.task_id) throw Error("changed");
          if (view.status === "completed") {
            const r = view.report;
            const source = await request(base);
            await identity();
            if (!current() || source.dataset_revision_id !== revision || r.revision_id !== revision ||
                r.normalized !== source.normalized_sha256 || r.parent_id !== parent ||
                !r.parent_receipts.every(hash => get("proof").textContent.includes(hash))) throw Error("changed");
            render(answer, view.task_id, r, show);
            options.views?.regional(view);
            if (session) options.pin(parent,view.task_id);
            if (savedId && answer.offsetWidth) {
              answer.tabIndex = -1;
              answer.focus();
            }
            show(status,"");
            return;
          }
          if (savedId) throw Error("history");
          if (!["queued","running","pending"].includes(view.status)) {
            show(status,pair("Follow-up incomplete. Check task status manually.","追问未完成，请人工核验任务状态。"));
            return;
          }
          if (Date.now() >= resume) {
            await request(path + "/resume", {});
            resume = Date.now() + 11000;
          }
          await new Promise(resolve => setTimeout(resolve, 600));
        }
        throw Error("timeout");
      } catch {
        if (current()) show(status,pair("Status unknown. Reopen the brief to check the existing task.","追问状态未确认，请重开月报检查已有任务。"));
      } finally {
        if (current()) field.disabled = submit.disabled = false;
      }
    }
    form.onsubmit = event => {
      event.preventDefault();
      if (field.value.trim()) lookup(field.value.trim());
      else show(status,pair("Enter a regional question.","请输入地区问题。"));
    };
    if (session) {
      box.insertBefore(historyPicker({show,path:root,project,revision,parent,
        request:async url=>{
          const page = await request(url);
          await identity();
          if (!current()) throw Error("changed");
          return page;
        },
        open:id=>options.openSaved(parent,id),failed:options.clearReport}),form);
    }
    const saved = options.saved;
    if (!saved) lookup();
    else if (saved.parent === parent && saved.child) lookup(null,saved.child);
  }
  const observer = new MutationObserver(attach);
  observer.observe(report, {attributes:true, attributeFilter:["hidden","data-task"]});
  return () => { observer.disconnect(); clear(); dispose(); };
}
