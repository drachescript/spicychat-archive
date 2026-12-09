import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {prepare} from "../assets/takedown-admin.js";
test("local digest and canonical prefix only",async()=>{
  const id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  assert.deepEqual(await prepare(" "+id.toUpperCase()+" ","privacy request"),{digest:createHash("sha256").update(id).digest("hex"),prefix:"aa",reason:"privacy request"});
});
test("reject URLs and free-text reasons",async()=>{
  await assert.rejects(prepare("https://example.invalid"));
  await assert.rejects(prepare("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","private note"));
});
test("form has no credential entry or network submission",()=>{
  const html=readFileSync(new URL("../admin/takedowns/index.html",import.meta.url),"utf8");
  const js=readFileSync(new URL("../assets/takedown-admin.js",import.meta.url),"utf8");
  assert.match(html,/connect-src 'none'/);
  assert.match(html,/form-action 'none'/);
  assert.doesNotMatch(html,/type="password"/);
  assert.doesNotMatch(js,/\bfetch\(|localStorage|sessionStorage/);
});
