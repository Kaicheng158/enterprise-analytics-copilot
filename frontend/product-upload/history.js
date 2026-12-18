import {pair} from "/dataset-upload/copy.js";

export const validTask = id => typeof id === "string" &&
  /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(id);

// Paging state belongs to the mounted revision (or parent), never the account.
export function historyPicker({show, request, path, project, revision, parent=null, open, failed}) {
  const id = parent ? "region-history" : "brief-history";
  const section = document.createElement("section");
  section.className = "history";
  const entries = document.createElement("ol");
  entries.id = id+"-list";
  const status = document.createElement("p");
  status.setAttribute("role","status");
  function button(key, label, action) {
    const b = document.createElement("button");
    b.id = key;
    b.type = "button";
    b.className = "quiet";
    show(b,label);
    b.onclick = action;
    return b;
  }
  const first = button(id, parent ?
    pair("Follow-ups for this brief","此月报的追问记录") :
    pair("Brief history for this version","此修订的历史月报"), () => load(null));
  first.setAttribute("aria-controls",entries.id);
  const more = button(id+"-more",pair("Show older results","显示更早的记录"),()=>load(cursor));
  more.hidden = true;
  section.append(first,status,entries,more);
  let cursor = null;
  async function load(before) {
    if (first.disabled) return;
    if (!before) entries.replaceChildren();
    first.disabled = more.disabled = true;
    show(status,pair("Checking access and receipts…","正在核验权限与回执…"));
    try {
      const page = await request(path+"/history"+(before ? "?before="+before : ""));
      if (!section.isConnected) return;
      if (page.project_id !== project || page.revision_id !== revision || page.parent_id !== parent ||
          (page.next_before && !validTask(page.next_before))) throw Error("scope");
      const offset = entries.children.length;
      for (const item of page.items) {
        if (!validTask(item.task_id)) throw Error("task");
        const when = new Date(item.created_at).toISOString().replace("T"," ").slice(0,19);
        const suffix = " · "+when+" UTC · "+item.task_id.slice(0,8);
        const b = button(id+"-"+entries.children.length, parent ?
          pair("Open regional follow-up"+suffix,"打开地区追问"+suffix) :
          pair("Open monthly brief"+suffix,"打开月报"+suffix), () => open(item.task_id));
        b.dataset.task = item.task_id;
        const li = document.createElement("li");
        li.append(b);
        entries.append(li);
      }
      cursor = page.next_before;
      more.hidden = !cursor;
      show(status,entries.children.length ? pair("Verified results · Newest first","已核验 · 最新在前") :
        pair("No completed results here yet.","这里还没有已完成的记录。"));
      if (before) entries.children[offset]?.firstChild.focus();
    } catch {
      if (!section.isConnected) return;
      entries.replaceChildren();
      more.hidden = true;
      show(status,pair("History unavailable. Check your access.","无法读取历史，请核对权限。"));
      failed();
    } finally {
      first.disabled = more.disabled = false;
    }
  }
  return section;
}
