import test from 'node:test'; import assert from 'node:assert'; import {readFileSync} from 'node:fs';
const read=p=>readFileSync(new URL(p,import.meta.url),'utf8').replace(/\r\n/g,'\n');
test('auth controls in Suspense, secret never client',()=>{
 const l=read('../app/layout.jsx'); assert.match(l,/SignInButton/); assert.match(l,/UserButton/); assert.match(l,/Suspense/); assert.doesNotMatch(l,/CLERK_SECRET/);
 assert.match(read('../proxy.js'),/clerkMiddleware/);
 assert.match(read('../.env.example'),/CLERK_SECRET_KEY=\n/);
});

test('dedicated sign-in and sign-up routes for browser proof',()=>{
 assert.match(read('../app/layout.jsx'),/signInUrl="\/sign-in"/);
 assert.match(read('../app/layout.jsx'),/signUpUrl="\/sign-up"/);
 assert.match(read('../app/sign-in/[[...sign-in]]/page.jsx'),/<SignIn routing="path" path="\/sign-in"/);
 assert.match(read('../app/sign-up/[[...sign-up]]/page.jsx'),/<SignUp routing="path" path="\/sign-up"/);
 assert.match(read('../.env.example'),/CLERK_AUTHORIZED_PARTIES=/);
 assert.match(read('../.env.example'),/NEXT_PUBLIC_CLERK_SIGN_IN_URL=\/sign-in/);
});
