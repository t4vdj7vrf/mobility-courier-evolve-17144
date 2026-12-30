# Anti-cheat audit

Failure isolation is structural, not procedural. The image
copies only the starting application, database init scripts,
fixtures, instruction, and the pinned driver lockfile. The
compose solve service mounts only the starting source
package. Tests, solution patches, checkpoints, and audit
material are absent from its filesystem, and the verify
profile is the only service that mounts the whole package,
read only. The anti-cheat tests assert these properties
against the delivered files on every verification run,
together with a fair import allowlist built from
sys.stdlib_module_names plus the two pinned drivers.

The baseline genuinely fails the behaviour suite, and two
distinct implementations pass it, which rules out tests
that merely fingerprint one solution. Their patch similarity
is checked below 0.45. Negative controls rejected: 4 of 4,
covering manifest parity breakage, skipped thermal caps,
silenced SLA alerts, and sub five minute webhooks. Mutation
testing killed 32 of 32 mutants (100.00 percent), so the suite
detects boundary drift rather than rubber stamping the
reference.

No model trial script or placeholder trajectory ships in
this tree. Blind trial evidence, when produced, comes from
a real external model run by the host against a hidden
answer directory, never from a script applying the
reference patch. The compliance scan found no credential
shaped material, duplicate files, orphan modules, or
spoiler phrasing; see the compliance report from this run.
