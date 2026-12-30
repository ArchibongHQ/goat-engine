// Root layout. Clerk wraps the tree only when its publishable key
// is configured; without it ClerkProvider would fail every page,
// including the sign-in fallback that refuses by missing slot name.
// Unconfigured renders plain children with no auth controls, and
// no key value is ever rendered or logged.
import { ClerkProvider, SignInButton, SignUpButton, Show, UserButton } from '@clerk/nextjs';
import { Suspense } from 'react';

export default function RootLayout({ children }) {
  const publishableKey = process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY?.trim();
  if (!publishableKey) {
    return (<html lang="en"><body>{children}</body></html>);
  }
  return (<html lang="en"><body><ClerkProvider
    publishableKey={publishableKey} signInUrl="/sign-in" signUpUrl="/sign-up">
    <header><Suspense>
      <Show when="signed-out"><SignInButton /><SignUpButton /></Show>
      <Show when="signed-in"><UserButton /></Show>
    </Suspense></header>{children}
  </ClerkProvider></body></html>);
}
