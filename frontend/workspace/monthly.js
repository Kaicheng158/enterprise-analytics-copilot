import {watchAccess} from "./access-watch.js";
import {sessionWrite} from "./session-write.js";
import {createCopy, pair} from "/dataset-upload/copy.js";
import {mountUpload} from "/dataset-upload/app.js";

// One session owns the controller. Routes change visibility, never task lifetime.
export function mountMonthly({main, template, session, page, locale, language, expired, title, logout, manageCode}) {
  const make = (tag, id, className) => {
    const node = document.createElement(tag);
    if (id) node.id = id;
    if (className) node.className = className;
    return node;
  };
  const panel = make("div", "dataset-panel");
  const library = make("section","library-page");
  library.append(template.content.cloneNode(true));
  library.querySelector(".panel-intro").remove();
  const brief = library.querySelector("#brief");
  const analysis = make("section","analysis-page");
  const overview = make("section","overview-page");
  const settings = make("section","settings-page");
  const views = {overview,library,analysis,settings};
  panel.append(...Object.values(views));
  analysis.append(brief);
  main.append(panel);
  const copy = createCopy(panel, locale);
  const {show} = copy;
  function text(tag,en,zh,cls,id) {
    const node = make(tag,id,cls);
    show(node,pair(en,zh));
    return node;
  }
  function link(to,en,zh,id) {
    const node = text("a",en,zh,"button",id);
    node.href = "#" + to;
    return node;
  }
  const hero = make("section",null,"welcome");
  hero.append(text("p","SALES WORKSPACE","销售工作区","kicker"),
    text("h2","Start with a sales file","从销售文件开始"),
    text("p","Choose a saved version or upload a CSV or XLSX. Compare two months and check the source rows.",
      "选择已保存的版本或上传 CSV、XLSX，比较两个月的销售额并核对原始行。"),
    link("library","Open Data Library","打开资料库","open-datasets"));
  const resume = make("section","resume-card","card");
  const selected = make("p","current-version");
  resume.append(text("p","CURRENT DATA","当前数据","kicker"),selected,
    link("analysis","Continue analysis","继续分析","continue-analysis"));
  const hint = text("p","Select a version in Data Library to continue here.",
    "在资料库选择版本后，即可从这里继续。","muted","resume-hint");
  overview.append(hero,resume,hint);
  const next = link("analysis","Analyze this version","分析此版本","analyze-version");
  library.append(next);
  const empty = make("section","no-data","card");
  empty.append(text("h2","Choose data to ask a question","选择要分析的数据"),
    text("p","Select a saved version or upload a file in Data Library.","请在资料库选择版本或上传文件。"),
    link("library","Go to Data Library","前往资料库","choose-data"));
  analysis.prepend(empty);
  const error = make("p","session-error");
  error.setAttribute("role","alert");
  panel.prepend(error);
  const account = make("section","settings-account","card");
  const accountTitle = text("h2","Account","账号");
  accountTitle.tabIndex = -1;
  const name = make("p","account-name");
  name.textContent = session.user.display_name;
  const identifier = make("p","account-id");
  identifier.textContent = session.user.account;
  account.append(accountTitle,name,identifier,text("p","Signed in on this device","已在此设备登录","muted"),logout);
  if(manageCode){
    const manage=text("button","Recovery code","恢复码","quiet","workspace-code");
    manage.type="button";
    manage.onclick=manageCode;
    account.append(manage);
  }
  const preferences = make("section","settings-language","card");
  const label = text("label","Language","语言");
  label.htmlFor = language.id;
  preferences.append(label,language,text("p","Saved in this browser. Your data and questions stay as entered.",
    "语言选择保存在此浏览器中，数据和问题保留原文。","muted"));
  settings.append(preferences,account);
  const project = make("p","analysis-project","kicker");
  const change = link("library","Change version","更换版本","change-version");
  const context = make("div","analysis-context");
  context.append(project,change);
  brief.prepend(context);
  function select(revision) {
    next.hidden = resume.hidden = !revision;
    hint.hidden = empty.hidden = Boolean(revision);
    project.textContent = revision ? [library.querySelector("#project-picker").selectedOptions[0]?.textContent,
      revision.dataset_name].filter(Boolean).join(" · ") : "";
    show(selected,revision ? pair(
      revision.original_filename+" · Version "+revision.revision_number,
      revision.original_filename+" · 修订 "+revision.revision_number) : "");
  }
  select(null);
  const write = (path,init,valid) => sessionWrite(session,path,init,valid,expired);
  const options = {copy,write,onSelection:select,onError:message=>show(error,message)};
  const dispose = mountUpload(panel,session,expired,options);
  let current;
  function navigate(route) {
    const id = route==="account" ? "settings" : route;
    for (const [key,section] of Object.entries(views)) section.hidden = key !== id;
    title(id);
    if (current && current !== route) void options.check();
    current = route;
    if (route==="account") accountTitle.focus();
    else document.getElementById("page-title").focus();
  }
  navigate(page);
  return {navigate, dispose:watchAccess(session,options.accessScope,dispose), localize:copy.switchLanguage};
}
