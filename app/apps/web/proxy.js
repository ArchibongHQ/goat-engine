// Request proxy. Clerk middleware runs only when both Clerk keys
// are configured; unconfigured requests pass through untouched so
// pages render and the auth routes refuse by missing slot name
// instead of the whole site failing at the middleware layer.
import { clerkMiddleware } from '@clerk/nextjs/server';
import { NextResponse } from 'next/server';

const configured = Boolean(
  process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY?.trim()
  && process.env.CLERK_SECRET_KEY?.trim());

export default configured ? clerkMiddleware() : () => NextResponse.next();
export const config = { matcher: ['/((?!_next|.*\\..*).*)', '/(api|trpc)(.*)'] };
