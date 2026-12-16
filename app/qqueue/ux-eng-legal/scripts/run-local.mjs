// Q105 one-command local: node scripts/run-local.mjs
import {createServer} from "node:http";import {readFile} from "node:fs/promises";import {extname,join,normalize} from "node:path";
const root=new URL("../../",import.meta.url).pathname; // app/qqueue/
const types={".html":"text/html",".js":"text/javascript",".mjs":"text/javascript",".css":"text/css",".json":"application/json",".md":"text/plain",".svg":"image/svg+xml",".webmanifest":"application/manifest+json"};
createServer(async(req,res)=>{try{let p=decodeURIComponent(new URL(req.url,"http://x").pathname);
 if(p==="/")p="/admin-ui/index.html";const file=join(root,normalize(p).replace(/^\.\./,""));
 const body=await readFile(file);res.writeHead(200,{"content-type":types[extname(file)]??"text/plain"});res.end(body);}
 catch{res.writeHead(404);res.end("not found");}}).listen(8791,"127.0.0.1",()=>console.log("Local only: http://127.0.0.1:8791/ (admin UI, placeholder data)"));
