# Anti-cheat audit

Failure isolation is structural, not procedural. The solve
container image copies only the application and pinned
dependencies; the compose solve service mounts nothing from
the host. Tests, solution patches, checkpoints, and audit
material are absent from its filesystem, and the optional
verify profile is the only service that mounts tests, read
only. `tests/test_anti_cheat.py` asserts these properties
against the delivered files on every verification run.

The baseline is genuinely incomplete: its SLA engine returns
no alerts, its packer has no thermal cap, and its closure
engine sends no webhooks, so the behaviour suite fails on the
unmodified tree. Two distinct implementations pass the same
behaviour tests, which rules out tests that merely fingerprint
one solution. Negative controls rejected: 4 of 4, covering
manifest parity breakage, skipped thermal caps, sub five
minute webhooks, and silenced SLA alerts. Mutation testing
killed 30 of 30 mutants (100.00 percent), so the suite detects
boundary drift rather than rubber stamping the reference.

Behaviour tests import only the public service surface. They
never read source files or assert implementation internals,
so hardcoding test shaped answers inside the application
would still have to satisfy the seeded dataset, the sixteen
way concurrency check, and the checkpoint replays. The
compliance scan found no credential shaped or personal data
material in the tree; see `audit/compliance_scan.txt`.
