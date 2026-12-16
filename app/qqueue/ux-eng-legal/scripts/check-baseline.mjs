import {readFileSync} from "node:fs";
import {baselineVerdict} from "../src/engineering.mjs";
const {baseline}=JSON.parse(readFileSync(new URL("../ci-baseline.json",import.meta.url)));
const current=process.argv.slice(2);
const v=baselineVerdict(baseline,current);
console.log(JSON.stringify(v,null,2));process.exit(v.pass?0:1);
