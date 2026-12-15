# Q94 Feature flags and staged rollout
Same mechanism as kill switches (src/flags.mjs). Every flag has an owner and an expiry date.
Expired flags fail closed and appear in the audit list for removal or renewal. Rollout stages:
dark, founding cohort, all. Conversion and payment changes always stage this way.
Admin screen: admin-ui flags and kill switches, local placeholder data.
