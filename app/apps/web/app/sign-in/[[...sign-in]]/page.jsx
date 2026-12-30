import { SignIn } from '@clerk/nextjs';
import { clerkRouteState } from '../../../src/auth-routes.js';
export default function SignInPage() {
  const state = clerkRouteState(process.env, 'sign-in');
  if (!state.configured) {
    return (<main><h1>Sign in unavailable</h1><p>{state.message}</p></main>);
  }
  return (<main><SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" /></main>);
}
