-- 1) A separate place that n8n is allowed to see. It is not part of the public web address.
CREATE SCHEMA IF NOT EXISTS automation;

-- 2) A ready list of tickets: no customer names, messages or follow-up codes.
CREATE OR REPLACE VIEW automation.tickets AS
WITH waiting AS (
  SELECT t.id, t.priority, t.status, t.category, t.assignee, t.created_at, t.solved_at,
    CASE
      WHEN t.status = 'محلولة' THEN NULL
      WHEN a.last_answer IS NULL THEN t.created_at
      ELSE (SELECT r.created_at FROM public.replies r
            WHERE r.ticket_id = t.id AND r.internal = 0 AND r.from_customer = 1 AND r.id > a.last_answer
            ORDER BY r.id LIMIT 1)
    END::timestamp AS since
  FROM public.tickets t
  LEFT JOIN LATERAL (SELECT max(r.id) AS last_answer FROM public.replies r
    WHERE r.ticket_id = t.id AND r.internal = 0 AND r.from_customer = 0) a ON true
), allowed AS (
  SELECT d.priority, COALESCE(g.hours, d.hours) * interval '1 hour' AS wait
  FROM (VALUES ('عالية', 1), ('متوسطة', 4), ('منخفضة', 24)) AS d(priority, hours)
  LEFT JOIN public.targets g ON g.priority = d.priority
), dated AS (
  SELECT w.*, CASE WHEN b.at >= w.since
      THEN LEAST(w.since + o.wait, b.at + n.wait) ELSE w.since + n.wait END AS due
  FROM waiting w
  JOIN allowed n ON n.priority = w.priority
  LEFT JOIN LATERAL (SELECT m.created_at::timestamp AS at, m.old_priority FROM public.moves m
    WHERE m.ticket_id = w.id AND m.kind = 'return' ORDER BY m.id DESC LIMIT 1) b ON true
  LEFT JOIN allowed o ON o.priority = COALESCE(b.old_priority, w.priority)
)
SELECT d.id AS ticket, u.name AS employee, d.category, d.priority, d.status,
  d.created_at::timestamp AS created_at, d.solved_at::timestamp AS solved_at, d.due,
  COALESCE(d.due < now() AT TIME ZONE 'Asia/Riyadh', false) AS late
FROM dated d LEFT JOIN public.users u ON u.id = d.assignee;

-- 3) The n8n account: it can read this list and nothing else.
CREATE ROLE n8n_reader LOGIN NOINHERIT CONNECTION LIMIT 5;
ALTER ROLE n8n_reader SET default_transaction_read_only = on;
GRANT USAGE ON SCHEMA automation TO n8n_reader;
GRANT SELECT ON automation.tickets TO n8n_reader;

-- 4) Set your own password before n8n connects:
-- ALTER ROLE n8n_reader PASSWORD '...';
