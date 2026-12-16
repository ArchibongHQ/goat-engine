// Drizzle schema v1 — mirrors migrations/0001_schema_v1.sql (source of truth
// for RLS; Drizzle does not manage policies). Pins per PLAN.md Slice B:
// drizzle-orm 0.45.4 (re-verify at scaffold install; no RC).
import { pgTable, pgEnum, uuid, text, timestamptz, integer, date, jsonb, bigint, index, uniqueIndex } from 'drizzle-orm/pg-core';
import { sql } from 'drizzle-orm';

export const tierEnum = pgEnum('tier', ['free_trial', 'jjc', 'obong_owo', 'odogwu']);
export const subscriptionStatusEnum = pgEnum('subscription_status', ['active', 'expired', 'cancelled', 'suspended']);

export const users = pgTable('users', {
  id: uuid('id').primaryKey().defaultRandom(),
  clerkId: text('clerk_id').notNull().unique(),
  email: text('email').notNull().unique(),
  ageDeclaredAt: timestamptz('age_declared_at', { withTimezone: true }),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
  deletedAt: timestamptz('deleted_at', { withTimezone: true }),
});

export const subscriptions = pgTable('subscriptions', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  tier: tierEnum('tier').notNull(),
  status: subscriptionStatusEnum('status').notNull().default('active'),
  periodStart: timestamptz('period_start', { withTimezone: true }).notNull(),
  periodEnd: timestamptz('period_end', { withTimezone: true }).notNull(),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
}, (t) => [
  index('subscriptions_user_idx').on(t.userId, t.status),
  uniqueIndex('subscriptions_one_active').on(t.userId).where(sql`status = 'active'`),
]);

export const bundles = pgTable('bundles', {
  id: uuid('id').primaryKey().defaultRandom(),
  schemaVersion: integer('schema_version').notNull(),
  generatedAt: timestamptz('generated_at', { withTimezone: true }).notNull(),
  validFor: date('valid_for').notNull(),
  payload: jsonb('payload').notNull(),
  payloadSha256: text('payload_sha256').notNull(),
  signature: text('signature').notNull(),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const auditLog = pgTable('audit_log', {
  id: bigint('id', { mode: 'number' }).primaryKey().generatedAlwaysAsIdentity(),
  actorUserId: uuid('actor_user_id').references(() => users.id, { onDelete: 'set null' }),
  action: text('action').notNull(),
  detail: jsonb('detail').notNull().default({}),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
});

// Migration 0002 (auth and data expand) mirror. RLS, grants, the column
// guard trigger and quota_spend/fixture_lookup functions live in SQL only.
export const quotaLedger = pgTable('quota_ledger', {
  id: uuid('id').primaryKey().defaultRandom(),
  idempotencyKey: text('idempotency_key').notNull().unique(),
  userId: uuid('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  quota: text('quota').notNull(),
  delta: bigint('delta', { mode: 'number' }).notNull(),
  reason: text('reason').notNull().default(''),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const fixtures = pgTable('fixtures', {
  eventId: text('event_id').primaryKey(),
  home: text('home').notNull(),
  away: text('away').notNull(),
  league: text('league').notNull().default(''),
  level: text('level').notNull().default('senior'),
  source: text('source').notNull().default('sportybet_ng'),
  kickoffAt: timestamptz('kickoff_at', { withTimezone: true }).notNull(),
});

export const fixtureAliases = pgTable('fixture_aliases', {
  alias: text('alias').notNull(),
  eventId: text('event_id').notNull().references(() => fixtures.eventId, { onDelete: 'cascade' }),
});

export const telegramLinkTokens = pgTable('telegram_link_tokens', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id').notNull().references(() => users.id, { onDelete: 'cascade' }),
  tokenHash: text('token_hash').notNull().unique(),
  expiresAt: timestamptz('expires_at', { withTimezone: true }).notNull(),
  usedAt: timestamptz('used_at', { withTimezone: true }),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const dsrRequests = pgTable('dsr_requests', {
  id: uuid('id').primaryKey().defaultRandom(),
  userId: uuid('user_id').references(() => users.id, { onDelete: 'set null' }),
  kind: text('kind').notNull(),
  status: text('status').notNull().default('open'),
  dueAt: timestamptz('due_at', { withTimezone: true }).notNull(),
  completedAt: timestamptz('completed_at', { withTimezone: true }),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
});

export const exclusionHashes = pgTable('exclusion_hashes', {
  emailHash: text('email_hash').primaryKey(),
  reason: text('reason').notNull().default('self_excluded'),
  createdAt: timestamptz('created_at', { withTimezone: true }).notNull().defaultNow(),
});
