// Lane807: Date.parse rolls overflow timestamps forward, so
// 2026-02-30T10:00:00Z reads as 2 March and 24:00 as the next
// day. Inside a signed bundle that extends expiry validity the
// signature never granted. Strict parse instead: full ISO shape
// with an explicit zone, every component range-checked, the
// offset bounded to real zones from minus 12:00 to plus 14:00,
// and the instant shifted back by its offset must reproduce the
// written components exactly. Anything else is NaN, and each caller
// refuses by its existing named shape without echoing the value.
const SHAPE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?(Z|[+-]\d{2}:\d{2})$/;

export function parseStrictTimestampMs(value) {
  if (typeof value !== 'string') return NaN;
  const m = SHAPE.exec(value);
  if (!m) return NaN;
  const [year, month, day, hour, minute] = m.slice(1, 6).map(Number);
  const second = m[6] === undefined ? 0 : Number(m[6]);
  const fraction = m[7] ?? '';
  // Millisecond precision is all an instant here can carry. Extra
  // fraction digits must be zeros, never silently truncated.
  if (/[^0]/.test(fraction.slice(3))) return NaN;
  const milli = Number((fraction + '000').slice(0, 3));
  if (month < 1 || month > 12 || day < 1 || day > 31
    || hour > 23 || minute > 59 || second > 59) return NaN;
  let offsetMs = 0;
  if (m[8] !== 'Z') {
    const sign = m[8][0] === '-' ? -1 : 1;
    const offHour = Number(m[8].slice(1, 3));
    const offMinute = Number(m[8].slice(4, 6));
    // Real zones run minus 12:00 to plus 14:00, so the bound is
    // not symmetric. Lane821 coordinator decision.
    const maxOffHour = sign < 0 ? 12 : 14;
    if (offHour > maxOffHour || offMinute > 59
      || (offHour === maxOffHour && offMinute !== 0)) return NaN;
    offsetMs = sign * (offHour * 60 + offMinute) * 60000;
  }
  const written = new Date(0);
  written.setUTCFullYear(year, month - 1, day);
  written.setUTCHours(hour, minute, second, milli);
  // Round-trip: an overflow day or time rolls the components
  // forward, so exact component equality is the calendar check.
  if (written.getUTCFullYear() !== year
    || written.getUTCMonth() !== month - 1
    || written.getUTCDate() !== day
    || written.getUTCHours() !== hour
    || written.getUTCMinutes() !== minute
    || written.getUTCSeconds() !== second
    || written.getUTCMilliseconds() !== milli) return NaN;
  return written.getTime() - offsetMs;
}
