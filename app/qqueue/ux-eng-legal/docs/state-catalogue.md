# Q92 State catalogue
src/states.mjs is the catalogue: quota, stale bundle, no board, bookmaker down, provider
outage, payment pending and failed, paused, void leg, postponed, code expired, thin fixtures,
empty and loading. Each state has plain copy, a reference ID slot and the best free next action.
Void and postponed legs in issued slips are detected and notified. Codes show issue time and
expiry with a refresh action. Stale odds are never shown as current. Thin-fixture periods are
forecast honestly; pause or credit is considered, slips are never padded.
