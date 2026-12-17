// Local status shape (Q81 Q106). Honest placeholder: no live monitor
// feeds this yet, so every component says not monitored and DORA
// lines say not measured. Deploy wires external monitors to it.
import { doraMetrics } from "../src/ops-security.mjs";

export function localStatus(now = new Date()) {
  const dora = doraMetrics({ days: 0 })  // no measured window supplied;
  return {
    generatedAtWat: new Intl.DateTimeFormat("en-GB", {
      timeZone: "Africa/Lagos", dateStyle: "medium", timeStyle: "short",
    }).format(now) + " WAT",
    source: "local placeholder, no live monitor connected",
    components: ["web app", "telegram bot", "payments", "daily board", "code conversion"]
      .map((name) => ({ name, state: "not monitored yet" })),
    dora: {
      deployFrequencyPerWeek: dora.deployFrequencyPerWeek ?? "not measured",
      changeFailureRate: dora.changeFailureRate ?? "not measured",
      leadTimeHoursAvg: dora.leadTimeHoursAvg ?? "not measured",
      restoreHoursAvg: dora.restoreHoursAvg ?? "not measured",
    },
  };
}
if (import.meta.url === `file://${process.argv[1]}`) {
  console.log(JSON.stringify(localStatus(), null, 2));
}
