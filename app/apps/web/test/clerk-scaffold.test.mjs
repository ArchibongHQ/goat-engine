import test from 'node:test'; import assert from 'node:assert'; import {readFileSync} from 'node:fs';
const read=p=>readFileSync(new URL(p,import.meta.url),'utf8');
test('auth controls in Suspense, secret never client',()=>{
 const l=read('../app/layout.jsx'); assert.match(l,/SignInButton/); assert.match(l,/UserButton/); assert.match(l,/Suspense/); assert.doesNotMatch(l,/CLERK_SECRET/);
 assert.match(read('../proxy.js'),/clerkMiddleware/);
 assert.match(read('../.env.example'),/CLERK_SECRET_KEY=\n/);
});
