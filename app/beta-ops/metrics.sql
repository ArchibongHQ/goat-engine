-- Metrics as code (Q42). Versioned views feeding Metabase. Apply at deploy;
-- definitions in src/ops-security.mjs METRIC_DEFINITIONS mirror these.
create or replace view metric_board_on_time as
  select count(*) filter (where delivered_at::time <= time '07:00')::float
         / nullif(count(*), 0) as board_on_time_rate from boards;
create or replace view metric_checkout_funnel as
  select percentile_cont(0.95) within group
    (order by extract(epoch from activated_at - paid_at)) as checkout_to_activation_p95_s,
    percentile_cont(0.95) within group
    (order by extract(epoch from activated_at - webhook_at)) as webhook_to_activation_p95_s
  from entitlements;
create or replace view metric_conversion as
  select avg(success::int) as conversion_success_rate from conversion_attempts;
create or replace view metric_cost_per_user as
  select sum(cost_minor) / nullif(count(distinct user_id), 0) as cost_per_active_user_minor
  from vendor_costs;
