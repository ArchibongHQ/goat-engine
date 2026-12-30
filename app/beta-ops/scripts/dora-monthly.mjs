// DORA-lite monthly report (Q106). Reads a JSON file of measured inputs,
// prints a dated Markdown report. Missing inputs print as not measured.
// It never invents a number. Usage: node scripts/dora-monthly.mjs inputs.json
import { readFileSync } from 'node:fs';
import { doraMetrics } from '../src/ops-security.mjs';

const path = process.argv[2];
if (!path) { console.error('usage: node scripts/dora-monthly.mjs <inputs.json>'); process.exit(2); }
const parsed = JSON.parse(readFileSync(path, 'utf8'));
const input = parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
const m = doraMetrics(input);
const show = (v, unit) => (v === null || v === undefined ? 'not measured' : `${v}${unit}`);
const month = input.month || 'unspecified month';
console.log(`# DORA-lite, ${month}`);
console.log('');
// Absence is not a measurement; doraMetrics reads it as null.
const hasDeploys = Number.isFinite(input.deploys);
console.log(`- Deploy frequency: ${hasDeploys ? show(m.deployFrequencyPerWeek, ' per week') : 'not measured'}`);
console.log(`- Lead time for changes: ${show(m.leadTimeHoursAvg, ' hours average')}`);
console.log(`- Change failure rate: ${hasDeploys && input.deploys > 0 ? show(m.changeFailureRate, '') : 'not measured'}`);
console.log(`- Time to restore: ${show(m.restoreHoursAvg, ' hours average')}`);
console.log('');
console.log('Inputs are measured values only. A line that says not measured');
console.log('means no data was supplied for that metric this month.');
