import { SignUp } from '@clerk/nextjs';
import { clerkRouteState } from '../../../src/auth-routes.js';
export default function SignUpPage() {
  const state = clerkRouteState(process.env, 'sign-up');
  if (!state.configured) {
    return (<main><h1>Sign up unavailable</h1><p>{state.message}</p></main>);
  }
  return (<main><SignUp routing="path" path="/sign-up" signInUrl="/sign-in" /></main>);
}
