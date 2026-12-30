import { ClerkProvider, SignInButton, SignUpButton, Show, UserButton } from '@clerk/nextjs';
import { Suspense } from 'react';
export default function RootLayout({ children }) {
  return (<html lang="en"><body><ClerkProvider signInUrl="/sign-in" signUpUrl="/sign-up">
    <header><Suspense>
      <Show when="signed-out"><SignInButton /><SignUpButton /></Show>
      <Show when="signed-in"><UserButton /></Show>
    </Suspense></header>{children}
  </ClerkProvider></body></html>);
}
