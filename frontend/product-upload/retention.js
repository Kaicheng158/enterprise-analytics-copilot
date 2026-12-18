import {pair} from "/dataset-upload/copy.js";

// All actions bind to a single, server-issued revision. Never store tombstones locally.
export function mountRetention(anchor, show, submit) {
  const panel = document.createElement("section");
  panel.id = "retention";
  panel.className = "card";
  panel.style.overflowWrap = "anywhere";
  anchor.after(panel);
  const labels = {
    expire:pair("Expire now", "立即过期"),
    delete:pair("Delete files", "删除文件"),
    retry:pair("Retry cleanup", "重试清理"),
  };
  const states = {
    expired:pair("Expired · Access blocked. Files still use quota.", "已过期 · 已禁止读取，文件仍占用配额。"),
    deleting:pair("Cleanup pending · Access blocked. Quota still in use. Retry after the current attempt ends.",
      "待清理 · 已禁止读取，仍占用配额。请在当前清理结束后重试。"),
    deleted:pair("Cleaned up · Both stored files removed. Quota released.", "已清理 · 两份存储文件均已删除，配额已释放。"),
  };
  let items = [], current = null;
  function add(parent, tag, label, id) {
    const node = document.createElement(tag);
    if (id) node.id = id;
    if (label) show(node,label);
    parent.append(node);
    return node;
  }
  function button(parent, label, id, fn) {
    const node = add(parent,"button",label,id);
    node.type = "button";
    node.className = "quiet";
    node.onclick = fn;
    return node;
  }
  function render(pending=null, notice=null) {
    panel.replaceChildren();
    panel.hidden = !current && !items.length && !notice;
    if (panel.hidden) return;
    add(panel,"h2",pair("Version retention", "修订保留与清理"));
    add(panel,"p",pair("Only this version is affected. Expiry immediately blocks preview, reports, follow-ups and evidence. It cannot be undone. Files and quota remain until you delete them.",
      "只影响本修订。过期后立即禁止读取预览、报告、追问和证据，不可恢复。文件仍保留并占用配额，直至确认删除。"));
    add(panel,"p",pair("Deletion blocks access first, then removes the stored upload and normalized copy. Quota is released only when both are gone. Audit, deduplication and restricted task records may retain metadata and derived values. Originals on your device, exports and backups are unaffected.",
      "删除先禁读，再清理已上传原件和规范化副本，两份均清除后才释放配额。审计、去重和受限任务记录可能保留元数据和衍生值。设备原件、导出及备份不受影响。"));
    if (notice) {
      const msg = add(panel,"p",notice);
      msg.setAttribute("role","status");
      return;
    }
    for (const row of current ? [current,...items] : items) {
      const group = add(panel,"section");
      group.dataset.state = row.state;
      group.dataset.revision = row.id;
      const prefix = row.name ? row.name+" · " : "";
      add(group,"h3",pair(prefix+"Version "+row.version+" · "+row.id, prefix+"修订 "+row.version+" · "+row.id));
      if (states[row.state]) add(group,"p",states[row.state]);
      if (pending) {
        if (row !== pending.row) { group.hidden=true; continue; }
        const action = pending.action;
        add(group,"p",action==="expire" ?
          pair("Permanently block access to this version now?", "确认立即永久禁止读取此修订？") :
          pair("Permanently remove both stored files for this version?", "确认永久删除此修订的两份存储文件？"));
        button(group,pair("Cancel","取消"),"retention-cancel",()=>render()).focus();
        button(group,action==="expire" ? pair("Confirm expiry","确认过期") : pair("Confirm deletion","确认删除"),
          "retention-confirm",()=>submit(row.id,action));
      } else {
        const actions = {ready:["expire","delete"],expired:["delete"],deleting:["retry"],deleted:[]};
        for (const action of actions[row.state] || []) {
          const control = button(group,labels[action],null,()=>action==="retry" ?
            submit(row.id,action) : render({row,action}));
          control.dataset.action = action;
        }
      }
    }
  }
  return {
    select(r) {
      current = r ? {id:r.dataset_revision_id,version:r.revision_number,name:r.original_filename,state:"ready"} : null;
      render();
    },
    list(rows) { items=rows; render(); },
    notice(message) { current=null; items=[]; render(null,message); },
  };
}
