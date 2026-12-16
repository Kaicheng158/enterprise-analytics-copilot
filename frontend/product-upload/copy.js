// Bind only application-owned text. Names, cell values and drafts are never searched.
const marker = Symbol("message");
export const pair = (en, zh) => ({[marker]:true, en, "zh-CN":zh});

export function createCopy(panel, locale) {
  const bindings = new WeakMap();
  const pick = value => value?.[marker] ? value[locale] : value;
  function show(target, value, property="textContent") {
    const localized = Boolean(value?.[marker]);
    if (localized) bindings.set(target, {value, property});
    else bindings.delete(target);
    target[property] = localized ? pick(value) :
      typeof value === "string" ? value : JSON.stringify(value, null, 2);
  }
  function switchLanguage(next) {
    locale = next;
    panel.lang = next;
    for (const item of panel.querySelectorAll("*")) {
      const binding = bindings.get(item);
      if (binding) item[binding.property] = pick(binding.value);
    }
  }
  panel.lang = locale;
  for (const item of panel.querySelectorAll("[data-en]")) {
    show(item, pair(item.dataset.en, item.textContent));
  }
  for (const [id, en] of [["project-name","Monthly sales analysis"],["dataset-name","Monthly sales"]]) {
    const input = panel.querySelector("#"+id);
    show(input, pair(en, input.value), "value");
    input.addEventListener("input", () => bindings.delete(input));
  }
  const question = panel.querySelector("#question");
  show(question, pair("How did sales change month over month?",question.placeholder), "placeholder");
  return {show, switchLanguage, pick};
}

export function refusal(reply) {
  const messages = {
    metric:"Only sales revenue is available. This metric cannot be verified.",
    scope:"Compare monthly sales across all regions. Remove other filters or time ranges.",
    missing_month:"A month or region is missing. Upload a complete version.",
    grain:"Use closed months dated on the first, with one row per region per month.",
    schema:"Check the date and sales columns and currency. The region column is optional.",
    amount:"A sales amount is missing or has unsupported precision."
  };
  return pair(messages[reply.reason] || "This question cannot be verified.", reply.message);
}
