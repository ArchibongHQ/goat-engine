# Q87 Chat UX
Streaming with resume, tool cards as an explicit state machine (src/chat-ux.mjs), no optimistic
UI on quota or money actions, quick-reply chips, cost preview before heavy jobs, degraded banner
kept distinct from quota banner. Build on assistant-ui primitives bound to the AI SDK at app
integration time; this slice ships the rules and state machine the UI must obey, tested locally.
Gate: assistant-ui package install happens in the public app slice, not duplicated here.
