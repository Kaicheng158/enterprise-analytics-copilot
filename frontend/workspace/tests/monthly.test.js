import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {translate} from "../i18n.js";

const shell = readFileSync(new URL("../app.js",import.meta.url),"utf8");
const panel = readFileSync(new URL("../../product-upload/app.js",import.meta.url),"utf8");

test("monthly sidebar and compact navigation use existing labels in both catalogs",()=>{
  const keys = shell.match(/const dataNavigation = \[([^\]]+)\]/)[1].match(/[a-z]+/g);
  assert.deepEqual(keys,["overview","analysis","library","account"]);
  for (const locale of ["en","zh-CN"]) for (const item of keys) {
    assert.ok(translate(locale,"nav."+item));
  }
  assert.match(shell,/monthly \? `nav\.\$\{item\}` : `ui\.short/);
});

test("real panel uses text nodes, no legacy sample or external bridge",()=>{
  assert.doesNotMatch(panel,/innerHTML|outerHTML|insertAdjacentHTML|sampleRows|sampleReport|workspace-api|localStorage|https?:/);
  assert.match(panel,/credentials:"same-origin"/);
});
