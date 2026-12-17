// CP-04 shareable slip image. Stateless and offline: the card is
// built from an allowlist (title, bookmaker, code, legs) and rendered
// to a PNG in memory. Nothing is stored and no bookmaker is called.
// The code and odds are as supplied by the user, so the card says
// they are not verified here. No code is minted and no result,
// testimonial or proof claim is added.
import { deflateSync } from 'node:zlib';

export const SHARE_CARD_WIDTH = 1080;
const MAX_LEGS = 20;
const LEG_FIELDS = ['game', 'market', 'selection', 'odds'];

// Account data cannot ride inside free text: emails, links, phone
// shaped runs and account keyword values are stripped before render.
const cleanText = (value, max) => {
  if (typeof value !== 'string') return '';
  return value.normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/https?:\/\/\S+/gi, ' ')
    .replace(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, ' ')
    .replace(/\b(password|token|secret|balance|email|phone|userid|user id|account)\b\s*[:#]?\s*\S+/gi, ' ')
    .replace(/\+?\d[\d\s-]{7,}\d/g, ' ')
    .replace(/\s+/g, ' ').trim().slice(0, max).trim();
};

export function normalizeShareCard(input = {}) {
  const refuse = (reason) => ({ ok: false, reason });
  const legsIn = Array.isArray(input.legs) ? input.legs : [];
  if (!legsIn.length) return refuse('legs_required');
  if (legsIn.length > MAX_LEGS) return refuse('too_many_legs');
  const codeRaw = typeof input.code === 'string' ? input.code.trim() : '';
  if (codeRaw && !/^[A-Za-z0-9-]{3,32}$/.test(codeRaw)) return refuse('code_invalid');
  const legs = [];
  for (const leg of legsIn) {
    if (!leg || typeof leg !== 'object' || Array.isArray(leg)) return refuse('legs_required');
    if (Object.keys(leg).some((k) => !LEG_FIELDS.includes(k))) return refuse('unknown_leg_fields');
    const game = cleanText(leg.game, 64);
    const market = cleanText(leg.market, 40);
    const selection = cleanText(leg.selection, 40);
    if (!game) return refuse('game_required');
    if (!market || !selection) return refuse('selection_required');
    if (typeof leg.odds !== 'number' || !Number.isFinite(leg.odds)
      || leg.odds <= 1 || leg.odds > 1000) return refuse('odds_required');
    legs.push({ game, market, selection, odds: leg.odds });
  }
  const totalOdds = Math.round(legs.reduce((p, l) => p * l.odds, 1) * 100) / 100;
  if (input.totalOdds !== undefined
    && (typeof input.totalOdds !== 'number' || !Number.isFinite(input.totalOdds)
      || Math.abs(input.totalOdds - totalOdds) > 0.011)) {
    return refuse('total_odds_mismatch');
  }
  const title = cleanText(input.title, 48) || 'Shared slip';
  const bookmaker = cleanText(input.bookmaker, 40);
  const code = codeRaw || null;
  const codeLine = code
    ? `${bookmaker ? `${bookmaker} code` : 'Booking code'} ${code}`
    : 'No booking code supplied';
  const lines = ['DEFTER', title, codeLine,
    ...legs.flatMap((l, i) => [`${i + 1}. ${l.game}`,
      `${l.market}: ${l.selection} @ ${l.odds.toFixed(2)}`]),
    `Total odds ${totalOdds.toFixed(2)}`,
    'Code and odds as supplied. Not verified here.',
    'Check the odds on the bookmaker before you place.',
    'Analysis only. Picks can lose. 18+'];
  return { ok: true, card: { title, bookmaker, code, legs, totalOdds, lines } };
}

// 5x7 bitmap font, uppercase ASCII. No dependency and no font file
// to fetch, so the render works offline and byte for byte the same.
const GLYPHS = {
  A: '01110 10001 10001 11111 10001 10001 10001', B: '11110 10001 10001 11110 10001 10001 11110',
  C: '01110 10001 10000 10000 10000 10001 01110', D: '11100 10010 10001 10001 10001 10010 11100',
  E: '11111 10000 10000 11110 10000 10000 11111', F: '11111 10000 10000 11110 10000 10000 10000',
  G: '01110 10001 10000 10111 10001 10001 01111', H: '10001 10001 10001 11111 10001 10001 10001',
  I: '01110 00100 00100 00100 00100 00100 01110', J: '00111 00010 00010 00010 00010 10010 01100',
  K: '10001 10010 10100 11000 10100 10010 10001', L: '10000 10000 10000 10000 10000 10000 11111',
  M: '10001 11011 10101 10101 10001 10001 10001', N: '10001 11001 10101 10011 10001 10001 10001',
  O: '01110 10001 10001 10001 10001 10001 01110', P: '11110 10001 10001 11110 10000 10000 10000',
  Q: '01110 10001 10001 10001 10101 10010 01101', R: '11110 10001 10001 11110 10100 10010 10001',
  S: '01111 10000 10000 01110 00001 00001 11110', T: '11111 00100 00100 00100 00100 00100 00100',
  U: '10001 10001 10001 10001 10001 10001 01110', V: '10001 10001 10001 10001 10001 01010 00100',
  W: '10001 10001 10001 10101 10101 11011 10001', X: '10001 01010 00100 00100 00100 01010 10001',
  Y: '10001 01010 00100 00100 00100 00100 00100', Z: '11111 00001 00010 00100 01000 10000 11111',
  0: '01110 10001 10011 10101 11001 10001 01110', 1: '00100 01100 00100 00100 00100 00100 01110',
  2: '01110 10001 00001 00010 00100 01000 11111', 3: '11111 00010 00100 00010 00001 10001 01110',
  4: '00010 00110 01010 10010 11111 00010 00010', 5: '11111 10000 11110 00001 00001 10001 01110',
  6: '00110 01000 10000 11110 10001 10001 01110', 7: '11111 00001 00010 00100 01000 01000 01000',
  8: '01110 10001 10001 01110 10001 10001 01110', 9: '01110 10001 10001 01111 00001 00010 01100',
  ' ': '00000 00000 00000 00000 00000 00000 00000', '.': '00000 00000 00000 00000 00000 01100 01100',
  ',': '00000 00000 00000 00000 01100 00100 01000', ':': '00000 01100 01100 00000 01100 01100 00000',
  ';': '00000 01100 01100 00000 01100 00100 01000', "'": '00100 00100 01000 00000 00000 00000 00000',
  '-': '00000 00000 00000 01110 00000 00000 00000', '/': '00001 00010 00010 00100 01000 01000 10000',
  '(': '00010 00100 01000 01000 01000 00100 00010', ')': '01000 00100 00010 00010 00010 00100 01000',
  '@': '01110 10001 10111 10101 10110 10000 01110', '+': '00000 00100 00100 01110 00100 00100 00000',
  '%': '11001 11010 00010 00100 01000 01011 10011', '!': '00100 00100 00100 00100 00100 00000 00100',
  '?': '01110 10001 00001 00010 00100 00000 00100', '&': '01100 10010 10100 01000 10101 10010 01101',
  '=': '00000 00000 11111 00000 11111 00000 00000',
};
const BG = [5, 5, 5]; const WHITE = [255, 255, 255];
const SKY = [46, 150, 255]; const MUTED = [176, 190, 197];
const PAD = 72;

const wrap = (text, maxChars) => {
  const out = [];
  let line = '';
  for (const word of String(text).toUpperCase().split(' ')) {
    const parts = word.length > maxChars
      ? word.match(new RegExp(`.{1,${maxChars}}`, 'g')) : [word];
    for (const part of parts) {
      if (line && line.length + 1 + part.length > maxChars) { out.push(line); line = part; }
      else line = line ? `${line} ${part}` : part;
    }
  }
  if (line) out.push(line);
  return out.length ? out : [''];
};

export function renderShareCardPng(card) {
  const rows = [];
  const add = (text, scale, color, gap) => {
    const maxChars = Math.floor((SHARE_CARD_WIDTH - PAD * 2) / (6 * scale));
    for (const line of wrap(text, maxChars)) rows.push({ line, scale, color, gap: 10 });
    if (rows.length) rows[rows.length - 1].gap = gap;
  };
  add('DEFTER', 5, SKY, 28);
  add(card.title, 6, WHITE, 20);
  add(card.lines[2], 4, SKY, 36);
  rows[rows.length - 1].divider = true;
  card.legs.forEach((leg, i) => {
    add(`${i + 1}. ${leg.game}`, 4, WHITE, 8);
    add(`${leg.market}: ${leg.selection} @ ${leg.odds.toFixed(2)}`, 3, MUTED, 30);
  });
  add(`TOTAL ODDS ${card.totalOdds.toFixed(2)}`, 6, SKY, 36);
  add('CODE AND ODDS AS SUPPLIED. NOT VERIFIED HERE.', 3, MUTED, 10);
  add('CHECK THE ODDS ON THE BOOKMAKER BEFORE YOU PLACE.', 3, MUTED, 10);
  add('ANALYSIS ONLY. PICKS CAN LOSE. 18+', 3, MUTED, 0);
  const height = PAD * 2 + rows.reduce((h, r) => h + 7 * r.scale + r.gap, 0);
  const pixels = Buffer.alloc(SHARE_CARD_WIDTH * height * 3);
  const bgRow = Buffer.alloc(SHARE_CARD_WIDTH * 3);
  for (let i = 0; i < SHARE_CARD_WIDTH; i += 1) bgRow.set(BG, i * 3);
  for (let yy = 0; yy < height; yy += 1) bgRow.copy(pixels, yy * SHARE_CARD_WIDTH * 3);
  const rect = (x, y, w, h, color) => {
    for (let yy = y; yy < y + h; yy += 1) {
      for (let xx = x; xx < x + w; xx += 1) pixels.set(color, (yy * SHARE_CARD_WIDTH + xx) * 3);
    }
  };
  rect(0, 0, SHARE_CARD_WIDTH, 14, SKY);
  let y = PAD;
  for (const row of rows) {
    let x = PAD;
    for (const ch of row.line) {
      const glyph = (GLYPHS[ch] || GLYPHS[' ']).split(' ');
      glyph.forEach((bits, gy) => {
        [...bits].forEach((bit, gx) => {
          if (bit === '1') rect(x + gx * row.scale, y + gy * row.scale, row.scale, row.scale, row.color);
        });
      });
      x += 6 * row.scale;
    }
    if (row.divider) rect(PAD, y + 7 * row.scale + 16, SHARE_CARD_WIDTH - PAD * 2, 3, SKY);
    y += 7 * row.scale + row.gap;
  }
  const raw = Buffer.alloc(height * (1 + SHARE_CARD_WIDTH * 3));
  for (let yy = 0; yy < height; yy += 1) {
    pixels.copy(raw, yy * (1 + SHARE_CARD_WIDTH * 3) + 1, yy * SHARE_CARD_WIDTH * 3, (yy + 1) * SHARE_CARD_WIDTH * 3);
  }
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    return c >>> 0;
  });
  const chunk = (type, data) => {
    const out = Buffer.alloc(12 + data.length);
    out.writeUInt32BE(data.length, 0);
    out.write(type, 4, 'ascii');
    data.copy(out, 8);
    let crc = 0xffffffff;
    for (const byte of out.subarray(4, 8 + data.length)) crc = crcTable[(crc ^ byte) & 0xff] ^ (crc >>> 8);
    out.writeUInt32BE((crc ^ 0xffffffff) >>> 0, 8 + data.length);
    return out;
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(SHARE_CARD_WIDTH, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 2; // 8 bit RGB
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk('IHDR', ihdr), chunk('IDAT', deflateSync(raw, { level: 6 })), chunk('IEND', Buffer.alloc(0)),
  ]);
}
