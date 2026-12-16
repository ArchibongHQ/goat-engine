import test from "node:test";import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {SCREENS,render,toggleKill,toggleFlag,resolveModeration} from "../app.js";
test("11 admin screens render with placeholder label data",()=>{
 assert.equal(SCREENS.length,11);
 for(const s of SCREENS){const html=render(s);assert.ok(html.includes("<h2>"),s);assert.equal(html.includes("\u2014"),false,s);}
 assert.ok(render("payments").includes("Never tell a user to pay again"));
 assert.ok(render("vendors").includes("placeholder"));});
test("kill switch and flag need reason, audit grows",()=>{
 assert.throws(()=>toggleKill("chat",""));assert.equal(toggleKill("chat","test drill").tripped,true);
 toggleKill("chat","drill over");assert.throws(()=>toggleFlag("conversion-v2",""));
 assert.ok(render("audit").includes("test drill"));});
test("moderation resolve is local and audited",()=>{
 assert.equal(resolveModeration("mod-1").state,"resolved");assert.ok(render("audit").includes("mod-1"));});
test("html shell: lang, skip link, no secrets, WCAG basics",()=>{
 const html=readFileSync(new URL("../index.html",import.meta.url),"utf8");
 assert.ok(html.includes('lang="en"'));assert.ok(html.includes("Skip to content"));
 assert.ok(html.includes("Placeholder data"));
 assert.equal(/sk-|api[_-]?key|password/i.test(html),false);});
