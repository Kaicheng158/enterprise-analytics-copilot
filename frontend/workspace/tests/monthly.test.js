import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {translate} from "../i18n.js";

const shell = readFileSync(new URL("../app.js",import.meta.url),"utf8");
const panel = readFileSync(new URL("../../product-upload/app.js",import.meta.url),"utf8");

test("monthly sidebar and compact navigation use existing labels in both catalogs",()=>{
  const keys = shell.match(/const dataNavigation = \[([^\]]+)\]/)[1].match(/[a-z]+/g);
  assert.deepEqual(keys,["overview","library","analysis","settings"]);
  for (const locale of ["en","zh-CN"]) for (const item of keys) {
    assert.ok(translate(locale,"nav."+item));
  }
  assert.match(shell,/page==='account' \? 'settings'/);
  assert.match(shell,/localeSelect\("settings-locale"\)/);
  assert.match(shell,/monthly \? `nav\.\$\{item\}` : `ui\.short/);
});

test("real panel uses text nodes, no legacy sample or external bridge",()=>{
  const routes = readFileSync(new URL("../monthly.js",import.meta.url),"utf8");
  const copy = readFileSync(new URL("../../product-upload/copy.js",import.meta.url),"utf8");
  const regions = readFileSync(new URL("../../monthly-regions/panel.js",import.meta.url),"utf8");
  assert.doesNotMatch(panel+routes+copy+regions,/innerHTML|outerHTML|insertAdjacentHTML|sampleRows|sampleReport|workspace-api|localStorage|https?:/);
  assert.match(panel,/credentials:"same-origin"/);
});
