# Q97 One implementation, enforced
Shared package owns entitlement, quota and policy. Web and bot packages must not import the
database or provider SDKs directly. src/boundary.mjs is the CI check; a violation fails the build.
Parity is only as strong as this enforcement.
