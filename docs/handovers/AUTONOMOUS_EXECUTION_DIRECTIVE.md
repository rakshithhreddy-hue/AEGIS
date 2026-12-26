# AEGIS — Autonomous Goal Execution & Evidence-Based Engineering Directive

**Project**: `F:\ENGINEERING PROJECTS\AEGIS`  
**GitHub**: `https://github.com/rakshithhreddy-hue/AEGIS` (`master`)  
**Adopted At**: `8bb0ef3489ef348bb81e2f83e519f242b5642c63` (`2026-12-26`)

## Binding Rules for Every Future `/goal`
1. **Large Goal Execution**: Work towards complete, coherent engineering outcomes (backend, frontend, AI, tests, docs, integration together), not isolated microtasks.
2. **Zero Tolerance for Fake Verification**: Only report verification executed in the current session or backed by preserved evidence. Record exact command, result, exit code, relevant output, test counts, failures, and date/context. Use honest statuses: `IMPLEMENTED`, `TESTED`, `INTEGRATION_VERIFIED`, `BROWSER_VERIFIED`, `BENCHMARK_VERIFIED`, `RELEASE_VERIFIED`, `BLOCKED`, `NOT_VERIFIED`.
3. **Complete Testing Hierarchy**: Apply static analysis, unit, integration, DB validation, API, frontend build, browser E2E, regression, resource measurement, and numerical validation as relevant. Never weaken assertions or suppress failures.
4. **Resource-Aware Autonomy**: Check actual RAM/disk before heavy workloads (`>= 1.5–2.0 GB` free for Playwright E2E; `> 2.0 GB` free for `resnet18_v1` / `DEF-010`). When blocked, preserve the blocker and continue independent useful work.
5. **Mandatory GitHub Delivery**: Review diff, verify tests, review staged files (never stage datasets, weights, secrets, caches, or unrelated `AEGIS/`), commit locally, push to `origin/master`, and verify remote SHA matches local `HEAD`.
6. **Honest Reporting**: Always report starting/ending commit, files modified, features, defects, exact commands & exit codes, test/fail/skip counts, resource measurements, remaining limitations, push status, and next objective.
