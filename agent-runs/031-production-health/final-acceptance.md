# LearnWord production health review, 19 December 2026

Read-only SSH review around 06:07 UTC. No deployment, load tests or database queries. No raw logs or identifiers retained here.

## Host snapshot

Two CPUs, load 0.00/0.00/0.00, 2607 MiB available of 3911, root disk 29% used. Five running containers up three weeks, zero recorded restarts, no OOM flags. No failed systemd units. This snapshot cannot rule out historical spikes.

## Nginx, 12 December through the morning of 19 December, server time UTC+3

Current access log and rotations 1–7 contained 804 /api/ requests. HTTP counts were 379 × 200, 1 × 301, 55 × 400, 19 × 401, 348 × 404 and 2 × 500. Many missing paths resemble automated probes. Review had 20 successes, learning had 19 successes and three 401s.

Both 500s were GET /api/account/confirm on 12 December at 04:32:37 local time. Gateway recorded downstream 500s. Local IdentityService.WebApi/Controllers/AccountController.cs lines 159–177 map failed Identity confirmation to 500. Exact cause and deployed revision unconfirmed. Test invalid, expired and repeated links. Distinguish expected client errors from infrastructure failures.

Registration returned 200 on 318 requests from 181 source addresses. Identity logs show 165 AspNetUsers INSERT statements. Only five confirmation requests returned 200. These are different event sets, not a conversion rate. Registration can resend emails. Check outbound mail volumes, abuse controls and aggregated confirmation cohorts before changing limits.

## Docker logs, preceding 168 hours

All 53 logged registration failures mentioned password rules. Treat expected validation separately from service failures. IdentityService SQL command durations (1009 samples) p95 3 ms, max 16 ms. LearnWord.Identity (63 samples) p95 2 ms, max 4 ms. One Coach generation took 5713 ms including a provider HTTP call of 3080 ms. Investigate remaining time with phase timings. No representative end-to-end latency distribution available.

Prioritize route-level request and upstream durations with status and correlation IDs, excluding query strings, email addresses and tokens. Track review, learning and Coach separately. No production changes made.

## Follow-up implementation and production acceptance, 19 December 2026

The read-only scope above describes the initial audit. The owner subsequently approved a production update with rollback. Three specialists worked on registration limits, confirmation handling and timing. The coordinator performed deployment, monitoring, SMTP checks and acceptance.

Read-only PostgreSQL counts found 2210 unconfirmed users across 382 email domains (largest 274), 99 confirmed across 85 domains and no reported deadlocks. No user data was removed. The highest successful registration count per IP per calendar minute was one in the inspected Nginx window. Limits can control bursts and repeated recipients but do not solve slow distributed signup. No reliable historic SMTP delivery count was available.

Replaced a permissive SMTP validation callback and an expired mail.learnword.online certificate endpoint with mail.hosting.reg.ru on port 465. TLS validation and authentication returned SMTP 235 from the production host. No external test email was sent. Preserved the existing Identity key ring in an external volume. Added aggregate SMTP counters, per-recipient and Nginx IP limits, safe timing logs, Coach phases, confirmation error handling, and minute resource and HTTP sampling. Removed the browser console token log. See deploy/health/README.md for operations.

Built five Docker images. Full final suite passed 590 tests including 15 gateway E2E tests. Local Mailpit flow returned registration 200, invalid token 400, valid token 200, repeated confirmation 200. Seventh local resend for a nonexistent recipient returned 429. No user accounts were created in production by these tests.

Production tag health20261219. First preflight triggered rollback. Retry succeeded. A readiness probe got a transient 502 followed by 200 two seconds later. All four internal health checks passed after fixing Gateway /health interception. Final HTTPS probes returned 200 for home, 401 for unauthenticated learning and 400 for missing confirmation parameters. Timing events and sampler output verified. No production migrations or production load tests. Future real review, learning and Coach sessions are needed for representative percentiles and phase attribution. No external alerting configured.
