import {pair} from "./copy.js";

// Visual scale only. The server's decimal strings remain the displayed values.
export function bars(values) {
  const cents = values.map(value => {
    if (!/^-?\d+\.\d{2}$/.test(value)) throw Error("Invalid amount");
    return BigInt(value.replace(".", ""));
  });
  const negative = cents.some(n => n < 0n);
  const magnitude = cents.map(n => n < 0n ? -n : n);
  const scale = magnitude.reduce((a,b) => a > b ? a : b, 1n);
  return cents.map((n,i) => ({
    value: values[i], negative: n < 0n, origin: negative ? 50 : 0,
    width: Number(magnitude[i] * (negative ? 5000n : 10000n) / scale) / 100
  }));
}

export function chartLimit(count, supported) {
  if (count > 32) return "capacity";
  return supported ? null : "unsupported";
}

// Compare complete JSON records, including row order, exact strings and both receipts.
export function matches(a,b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" ||
      Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length &&
    keys.every(key => Object.hasOwn(b,key) && matches(a[key],b[key]));
}

export function mountViews({report, show, read, denied}) {
  const get = id => report.querySelector("#"+id);
  function element(tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) show(node,text);
    return node;
  }
  const controls = element("section");
  controls.id = "result-views";
  controls.hidden = true;
  const buttons = element("div");
  buttons.setAttribute("role","group");
  show(buttons,pair("Result format","结果格式"),"ariaLabel");
  const status = element("p");
  status.id = "view-status";
  status.setAttribute("role","status");
  controls.append(buttons,status);
  report.before(controls);

  let parent, child, root, sequence = 0, busy = false;
  for (const [key,name] of [
    ["short",pair("Short answer","简答")],
    ["chart",pair("Chart","图表")],
    ["report",pair("Page report","页面报告")]
  ]) {
    const b = element("button",name);
    b.type = "button";
    b.id = "view-"+key;
    b.dataset.mode = key;
    b.setAttribute("aria-controls","report");
    b.onclick = () => verify(() => present(key));
    buttons.append(b);
  }

  function figure(id, caption, labels, amounts, sources) {
    const chart = element("figure");
    chart.id = id;
    chart.className = "verified-bars";
    chart.append(element("figcaption",caption));
    const list = element("ul");
    bars(amounts).forEach(({value,negative,origin,width},i) => {
      const line = element("li");
      const track = element("span");
      track.className = "scale";
      track.setAttribute("aria-hidden","true");
      track.style.setProperty("--origin",origin+"%");
      const bar = element("span");
      bar.className = negative ? "loss" : "gain";
      bar.style.width = width+"%";
      bar.style.left = (negative ? origin-width : origin)+"%";
      track.append(bar);
      line.append(element("span",labels[i]),element("strong",value+" "+parent.report.currency),
        track,element("small",sources[i]));
      list.append(line);
    });
    chart.append(list);
    return chart;
  }

  function present(mode) {
    for (const fig of report.querySelectorAll(".verified-bars")) fig.remove();
    const m = parent.report, r = child?.report;
    const limit = mode === "chart" && chartLimit(r?.rows.length || 0,
      typeof BigInt === "function" && globalThis.CSS?.supports("width","50%"));
    if (limit) {
      mode = "report";
      show(status,limit==="capacity" ?
        pair("More than 32 regions. Showing the complete report instead of a partial chart.",
          "超过 32 个地区，无法完整绘图，已显示全部明细报告。") :
        pair("Charts are unavailable. Showing the complete report.","无法绘图，已显示完整报告。"));
    } else show(status,"");

    // Move the original tables into the disclosures. Never copy or shorten the evidence.
    const table = get("amounts").closest("table");
    const proof = get("proof").parentElement;
    proof.open = false;
    if (mode==="report") get("formula").before(table);
    else proof.querySelector("summary").after(table);
    if (mode==="chart") {
      get("formula").before(figure("monthly-chart",pair("Monthly sales","月销售额"),
        m.months,m.amounts,m.source_rows.map(rows=>pair("Source rows "+rows.join(", "),"来源行 "+rows.join("、")))));
    }
    if (r) {
      const evidence = get("region-proof").parentElement;
      const scroll = get("region-scroll"), formula = get("region-equation");
      evidence.open = false;
      scroll.tabIndex = 0;
      if (mode==="report") get("region-limit").before(formula,scroll);
      else evidence.querySelector("summary").after(formula,scroll);
      if (mode==="chart") {
        const window = m.months[1]+" − "+m.months[0];
        get("region-finding").after(figure("regional-chart",
          pair("Regional change · "+window,"地区差额 · "+window),
          r.rows.map(row=>row[0]),r.rows.map(row=>row[3]),
          r.rows.map(([,a,b,,x,y])=>pair(a+" → "+b+" · Rows "+x+" / "+y,
            a+" → "+b+" · 来源行 "+x+" / "+y))));
      }
    }
    report.dataset.mode = mode;
    for (const b of buttons.children) b.setAttribute("aria-pressed",String(b.dataset.mode===mode));
  }

  function pending(value) {
    busy = value;
    controls.setAttribute("aria-busy",String(value));
    for (const b of buttons.children) b.setAttribute("aria-disabled",String(value));
    report.classList.toggle("checking-view",value);
  }

  async function verify(publish) {
    if (busy || !parent) return;
    const ticket = ++sequence;
    const current = () => ticket===sequence && report.isConnected && !report.hidden;
    pending(true);
    show(status,pair("Verifying access and sources…","正在复核权限与来源…"));
    try {
      const fresh = await read(root);
      if (!current()) return;
      if (!matches(fresh,parent)) throw Error("Brief changed");
      if (child) {
        const linked = await read(root+"/regions/"+child.task_id);
        if (!current()) return;
        if (!matches(linked,child)) throw Error("Follow-up changed");
      }
      show(status,"");
      pending(false);
      publish();
    } catch {
      if (current()) denied();
    }
  }

  report.addEventListener("click",event=>{
    const summary = event.target.closest("summary");
    if (!summary || summary.parentElement.open || !parent) return;
    event.preventDefault();
    verify(()=>{
      summary.parentElement.open = true;
      summary.focus();
    });
  });

  function reset() {
    sequence++;
    pending(false);
    controls.hidden = true;
    show(status,"");
    if (parent) {
      child = null;
      present("report");
    }
    parent = root = null;
    delete report.dataset.mode;
  }

  return {
    reset,
    bind(path,view) {
      reset();
      root = path;
      parent = view;
      controls.hidden = false;
      present("report");
    },
    regional(view) {
      if (!parent) return;
      sequence++;
      pending(false);
      child = view;
      present(report.dataset.mode);
    }
  };
}
