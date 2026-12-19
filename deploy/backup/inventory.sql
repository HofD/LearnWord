SET TIME ZONE 'UTC';
SET DateStyle = 'ISO, YMD';
SET IntervalStyle = 'postgres';
SET extra_float_digits = 3;
SET bytea_output = 'hex';
SET search_path = pg_catalog;
-- Emit only relation names, counts and a digest of sorted row digests.
SELECT format($sql$
SELECT %L, count(*), encode(sha256(convert_to(coalesce(string_agg(d, '' ORDER BY d COLLATE "C"), ''), 'UTF8')), 'hex')
FROM (SELECT encode(sha256(convert_to(to_jsonb(t)::text, 'UTF8')), 'hex') d FROM ONLY %I.%I t) rows_to_verify
$sql$, n.nspname||'.'||c.relname, n.nspname, c.relname)
FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
WHERE c.relkind='r' AND n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_%'
ORDER BY n.nspname COLLATE "C", c.relname COLLATE "C"
\gexec
