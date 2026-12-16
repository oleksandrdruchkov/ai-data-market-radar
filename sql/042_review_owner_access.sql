-- 042: доступ до сторінки перевірки лише для одного користувача Supabase Auth (власник).
-- Уже застосовано до бази 16.12.2026. Файл - для історії. Номер 041 зарезервовано за верифікатором.
-- UID власника: 94fc0f08-6d4d-44e1-8062-b3526faeddbb
BEGIN;
SET LOCAL client_min_messages = warning;

DROP POLICY IF EXISTS review_owner_select ON public.fct_leader_action_rates;
DROP POLICY IF EXISTS review_owner_update ON public.fct_leader_action_rates;
CREATE POLICY review_owner_select ON public.fct_leader_action_rates FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = '94fc0f08-6d4d-44e1-8062-b3526faeddbb'::uuid);
CREATE POLICY review_owner_update ON public.fct_leader_action_rates FOR UPDATE TO authenticated
  USING      ((SELECT auth.uid()) = '94fc0f08-6d4d-44e1-8062-b3526faeddbb'::uuid)
  WITH CHECK ((SELECT auth.uid()) = '94fc0f08-6d4d-44e1-8062-b3526faeddbb'::uuid);
REVOKE INSERT, UPDATE, DELETE ON public.fct_leader_action_rates FROM authenticated;
GRANT  UPDATE (verified, verified_by, verified_at, notes, verification_log)
       ON public.fct_leader_action_rates TO authenticated;

DROP POLICY IF EXISTS review_owner_select ON public.ops_phrase_candidates;
DROP POLICY IF EXISTS review_owner_update ON public.ops_phrase_candidates;
CREATE POLICY review_owner_select ON public.ops_phrase_candidates FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = '94fc0f08-6d4d-44e1-8062-b3526faeddbb'::uuid);
CREATE POLICY review_owner_update ON public.ops_phrase_candidates FOR UPDATE TO authenticated
  USING      ((SELECT auth.uid()) = '94fc0f08-6d4d-44e1-8062-b3526faeddbb'::uuid)
  WITH CHECK ((SELECT auth.uid()) = '94fc0f08-6d4d-44e1-8062-b3526faeddbb'::uuid);
REVOKE INSERT, UPDATE, DELETE ON public.ops_phrase_candidates FROM authenticated;
GRANT  UPDATE (status, direction, decided_at) ON public.ops_phrase_candidates TO authenticated;

INSERT INTO public.ops_schema_migrations (version) VALUES ('042_review_owner_access') ON CONFLICT DO NOTHING;
COMMIT;
