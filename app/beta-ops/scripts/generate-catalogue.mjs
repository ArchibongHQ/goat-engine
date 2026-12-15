import { writeFileSync } from "node:fs";
import { buildCatalogue } from "../src/catalogue.mjs";

const out = new URL("../openapi.json", import.meta.url);
writeFileSync(out, JSON.stringify(buildCatalogue(), null, 2) + "\n");
console.log("wrote openapi.json");
