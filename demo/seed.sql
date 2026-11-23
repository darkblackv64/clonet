-- Fake demo data. Every name, company and address is invented (example.com).
-- Applied by run_demo.sh to a THROWAWAY database after the migrations.

INSERT INTO auth.users (id, email) VALUES
  ('11111111-1111-4111-8111-111111111111', 'demo@example.com'),
  ('22222222-2222-4222-8222-222222222222', 'sam.rivera@example.com');

INSERT INTO organizations (id, name, created_by) VALUES
  ('aaaaaaaa-0000-4000-8000-000000000001', 'Acme Demo Team', '11111111-1111-4111-8111-111111111111');
INSERT INTO org_members (org_id, user_id, permission, function) VALUES
  ('aaaaaaaa-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111', 'admin', 'founder'),
  ('aaaaaaaa-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222', 'member', 'ae');

-- Projects (deals): leads that became real conversations
INSERT INTO deals (id, user_id, name, company_name, external_crm, org_id, data_sources, memory, memory_updated_at, created_at, updated_at) VALUES
  ('d0000000-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111', 'Northwind Traders: pilot', 'Northwind Traders', 'hubspot',
   'aaaaaaaa-0000-4000-8000-000000000001', '["gmail","hubspot"]',
   '{"hubspot":{"deals":[{"name":"Northwind pilot","stage_label":"Proposal sent","amount":"12000"}]}}', now() - interval '1 day', now() - interval '9 days', now() - interval '4 days'),
  ('d0000000-0000-4000-8000-000000000002', '11111111-1111-4111-8111-111111111111', 'Contoso: intro call', 'Contoso Ltd', NULL,
   'aaaaaaaa-0000-4000-8000-000000000001', '["gmail"]', NULL, NULL, now() - interval '3 days', now() - interval '1 day');

-- Backlog (leads) in every state of the pipeline
INSERT INTO leads (id, user_id, name, company_name, email, source, raw_data, status, verification, research, research_updated_at, priority_score, last_contacted_at, deal_id, created_at, updated_at) VALUES
  ('e0000000-0000-4000-8000-000000000001','11111111-1111-4111-8111-111111111111','Maria Lopez','Northwind Traders','maria.lopez@example.com','csv','{"title":"Head of Sales"}','converted','{"valid":true,"reason":"passed_free_checks","provider":"free"}',NULL,NULL,92,now()-interval '5 days','d0000000-0000-4000-8000-000000000001',now()-interval '12 days',now()-interval '4 days'),
  ('e0000000-0000-4000-8000-000000000002','11111111-1111-4111-8111-111111111111','James Carter','Contoso Ltd','james.carter@example.com','csv','{"title":"VP Growth"}','converted','{"valid":true,"reason":"passed_free_checks","provider":"free"}',NULL,NULL,88,now()-interval '3 days','d0000000-0000-4000-8000-000000000002',now()-interval '12 days',now()-interval '1 day'),
  ('e0000000-0000-4000-8000-000000000003','11111111-1111-4111-8111-111111111111','Priya Nair','Adventure Works','priya.nair@example.com','csv','{"title":"CEO"}','pending_approval','{"valid":true,"reason":"passed_free_checks","provider":"free"}',
     '{"summary":"Adventure Works sells outdoor gear to small retailers. Priya became CEO in March after the company opened a second warehouse. Recent hiring is focused on sales ops, which suggests they are building a repeatable outbound process.","generated_at":"2026-11-20T10:00:00Z"}', now()-interval '2 days', 81, NULL, NULL, now()-interval '12 days', now()-interval '1 hour'),
  ('e0000000-0000-4000-8000-000000000004','11111111-1111-4111-8111-111111111111','Aiko Tanaka','Fabrikam KK','aiko.tanaka@example.com','csv','{"title":"Operations Manager"}','sent','{"valid":true,"reason":"passed_free_checks","provider":"free"}',NULL,NULL,64,now()-interval '4 days',NULL,now()-interval '12 days',now()-interval '4 days'),
  ('e0000000-0000-4000-8000-000000000005','11111111-1111-4111-8111-111111111111','Omar Haddad','Margie''s Travel','omar.haddad@example.com','csv','{"title":"Owner"}','awaiting_decision','{"valid":true,"reason":"passed_free_checks","provider":"free"}',NULL,NULL,58,now()-interval '6 days',NULL,now()-interval '12 days',now()-interval '1 day'),
  ('e0000000-0000-4000-8000-000000000006','11111111-1111-4111-8111-111111111111','Nina Ortiz','Proseware','nina.ortiz@example.com','csv','{"title":"Director"}','ready','{"valid":true,"reason":"passed_free_checks","provider":"free"}',NULL,NULL,71,NULL,NULL,now()-interval '12 days',now()-interval '2 days'),
  ('e0000000-0000-4000-8000-000000000007','11111111-1111-4111-8111-111111111111','Tom Becker','Litware Inc','tom.becker@example.com','csv','{"title":"CTO"}','invalid_email','{"valid":false,"reason":"domain_does_not_resolve","provider":"free"}',NULL,NULL,NULL,NULL,NULL,now()-interval '12 days',now()-interval '2 days'),
  ('e0000000-0000-4000-8000-000000000008','11111111-1111-4111-8111-111111111111','Lena Fischer','Wingtip Toys','lena.fischer@example.com','csv','{"title":"COO"}','new',NULL,NULL,NULL,NULL,NULL,NULL,now()-interval '1 day',now()-interval '1 day'),
  ('e0000000-0000-4000-8000-000000000009','11111111-1111-4111-8111-111111111111','Diego Herrera','Tailspin Air','diego.herrera@example.com','csv','{"title":"Head of Partnerships"}','new',NULL,NULL,NULL,NULL,NULL,NULL,now()-interval '1 day',now()-interval '1 day'),
  ('e0000000-0000-4000-8000-000000000010','11111111-1111-4111-8111-111111111111','Hana Kim','Lucerne Publishing','hana.kim@example.com','csv','{"title":"VP Sales"}','do_not_contact','{"valid":true,"reason":"passed_free_checks","provider":"free"}',NULL,NULL,NULL,now()-interval '8 days',NULL,now()-interval '12 days',now()-interval '7 days');

-- Approval gate: one drafted email waiting for a human decision
INSERT INTO crm_audit_log (id, user_id, lead_id, org_id, provider, action, payload, status, created_at, updated_at) VALUES
  ('f0000000-0000-4000-8000-000000000001','11111111-1111-4111-8111-111111111111','e0000000-0000-4000-8000-000000000003','aaaaaaaa-0000-4000-8000-000000000001','gmail','send_email',
   '{"to":"priya.nair@example.com","subject":"Second warehouse, same outbound playbook?","body":"Hi Priya,\n\nCongrats on the second warehouse. I saw Adventure Works is hiring in sales ops, which usually means outbound is about to get its first real process.\n\nWe help small sales teams work a large backlog without hiring: we research each lead, draft the email, and you approve every send.\n\nWould a 15-minute call next week be useful?\n\nBest,\nDemo User"}','pending', now()-interval '1 hour', now()-interval '1 hour');

INSERT INTO lead_messages (user_id, lead_id, direction, kind, subject, body, status, crm_audit_id, created_at, updated_at) VALUES
  ('11111111-1111-4111-8111-111111111111','e0000000-0000-4000-8000-000000000003','outbound','initial','Second warehouse, same outbound playbook?',
   E'Hi Priya,\n\nCongrats on the second warehouse. I saw Adventure Works is hiring in sales ops, which usually means outbound is about to get its first real process.\n\nWe help small sales teams work a large backlog without hiring: we research each lead, draft the email, and you approve every send.\n\nWould a 15-minute call next week be useful?\n\nBest,\nDemo User','pending_approval','f0000000-0000-4000-8000-000000000001', now()-interval '1 hour', now()-interval '1 hour'),
  ('11111111-1111-4111-8111-111111111111','e0000000-0000-4000-8000-000000000004','outbound','initial','Quick question about Fabrikam''s ops stack',E'Hi Aiko,\n\nHow does your team decide who to contact next when the list gets long?\n\nBest,\nDemo User','sent',NULL, now()-interval '4 days', now()-interval '4 days'),
  ('11111111-1111-4111-8111-111111111111','e0000000-0000-4000-8000-000000000005','outbound','initial','Margie''s Travel and outbound',E'Hi Omar,\n\nWould it help to cut the time you spend on cold outreach?\n\nBest,\nDemo User','sent',NULL, now()-interval '6 days', now()-interval '6 days'),
  ('11111111-1111-4111-8111-111111111111','e0000000-0000-4000-8000-000000000005','inbound','reply','Re: Margie''s Travel and outbound',E'Thanks, but we are not interested right now.\n\nOmar','received',NULL, now()-interval '1 day', now()-interval '1 day');

-- A past conversation in the chat
INSERT INTO chat_sessions (id, user_id, title, type, created_at, updated_at) VALUES
  ('c0000000-0000-4000-8000-000000000001','11111111-1111-4111-8111-111111111111','Who should I contact this week?','general', now()-interval '2 hours', now()-interval '2 hours');
INSERT INTO chat_messages (session_id, role, content, created_at) VALUES
  ('c0000000-0000-4000-8000-000000000001','user','Who should I contact this week?', now()-interval '2 hours'),
  ('c0000000-0000-4000-8000-000000000001','assistant',E'Based on your backlog, here is where I would start:\n\n1. **Priya Nair (Adventure Works)**: highest priority score (81). Her company is hiring in sales ops, so the timing fits. I drafted an email for you to review.\n2. **Nina Ortiz (Proseware)**: verified and ready, no draft yet.\n3. **Omar Haddad (Margie''s Travel)**: replied "not interested". I paused him. You decide in the Inbox whether to stop or continue.\n\nNothing is sent until you approve it.', now()-interval '2 hours');

-- Who works each project (the Projects page lists deals through this table)
INSERT INTO deal_members (deal_id, user_id, role, added_by) VALUES
  ('d0000000-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111', 'owner', '11111111-1111-4111-8111-111111111111'),
  ('d0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222', 'collaborator', '11111111-1111-4111-8111-111111111111'),
  ('d0000000-0000-4000-8000-000000000002', '11111111-1111-4111-8111-111111111111', 'owner', '11111111-1111-4111-8111-111111111111');
