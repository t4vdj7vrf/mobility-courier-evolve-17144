# License and provenance

## Origin

Every line of code, prose, test, and fixture in this repository is
original work written for this task. The domain model is a synthetic
cold-chain courier service. All data comes from a deterministic
generator with seed 417144; there is no real customer, address,
credential, or production data anywhere in the tree. No third party
source code was copied, adapted, or vendored.

## Grant

The repository is released under the MIT License in `LICENSE`. In
addition, and explicitly, the copyright holder grants permission to
use this material for AI model training, AI model evaluation, and
benchmark construction, including modification, adaptation,
translation, and redistribution of derivative task environments,
provided the MIT copyright and permission notice are retained. This
grant covers the code, instructions, tests, patches, checkpoints,
and audit reports.

## Dependency inventory

The application talks to Postgres through the real pg8000 driver and
to Redis through the real redis-py client, pinned in
`requirements.lock` with their transitive dependencies. Every
component is permissively licensed; there are zero GPL, AGPL, LGPL,
or MPL dependencies.

| Component | Version | SPDX license | Role |
| --- | --- | --- | --- |
| python | 3.12.7 | PSF-2.0 | runtime |
| postgres | 16.4-alpine | PostgreSQL | database container |
| redis | 7.2-alpine | BSD-3-Clause | cache container |
| pg8000 | 1.31.2 | BSD-3-Clause | Postgres driver |
| redis-py | 5.2.1 | MIT | Redis client |
| scramp | 1.5.0 | BSD-3-Clause | pg8000 authentication |
| asn1crypto | 1.5.1 | MIT | scramp dependency |
| python-dateutil | 2.9.0.post0 | Apache-2.0 AND BSD-3-Clause | pg8000 dependency |
| six | 1.17.0 | MIT | python-dateutil dependency |

`spdx_inventory.json` at the repository root is the machine readable
form of this table. `audit/spdx_scan.py` checks it against
`requirements.lock` and fails closed on any unknown or copyleft
component.

## Integrity

`audit/SHA256SUMS` lists a SHA-256 digest for every file in the
repository except itself and version control internals. Verify with
`sha256sum -c audit/SHA256SUMS` from the repository root on the
starting tree. The compliance scan records the secret, duplicate,
orphan module, and spoiler checks for the delivered tree.
