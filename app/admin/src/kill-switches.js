// Kill-switch registry (P1-26). Engaged = surface stopped. Names and
// defaults come from the one shared store the public app reads, so
// the two registries cannot drift again. Built surfaces default open.
import { KILL_SWITCH_DEFAULTS } from '../../support/src/kill-switches.mjs';
const NAME_RE = /^(bundle|feature|provider|bookmaker):[a-z0-9][a-z0-9-]{0,40}$/;
const DEFAULTS = KILL_SWITCH_DEFAULTS;
export function createKillSwitchRegistry({ audit = { record() {} } } = {}) {
  const state = new Map(Object.entries(DEFAULTS));
  const check = (name) => { if (!NAME_RE.test(name ?? '')) throw new Error(`invalid switch name: ${name}`); };
  return {
    list() { return [...state].map(([name, engaged]) => ({ name, engaged })); },
    known(name) { return state.has(name); },
    isEngaged(name) { check(name); return state.get(name) ?? true; }, // unknown = engaged
    set(name, engaged, { actor, reason } = {}) {
      check(name);
      if (!state.has(name)) throw new Error(`unknown switch: ${name}`);
      if (typeof engaged !== 'boolean') throw new Error('engaged must be boolean');
      if (!actor || !reason?.trim()) throw new Error('actor and reason required');
      state.set(name, engaged);
      audit.record({ type: 'kill_switch_toggle', switch: name, engaged, actor, reason: reason.trim() });
      return { name, engaged };
    },
    // Slice A publisher reads killSwitch.enabled at publish time; live getter keeps it current.
    publisherKillSwitch() {
      return { get enabled() { return state.get('bundle:publish') ?? true; } };
    },
    bundleServingAllowed() { return !(state.get('bundle:serve') ?? true); },
  };
}
