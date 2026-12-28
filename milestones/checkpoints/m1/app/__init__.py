"""Cold-chain courier dispatch package.

The package core depends only on the Python standard library. That is a
deliberate failure isolation choice: the domain invariants can be
exercised in a bare sandbox with no package installs, and a broken
optional web layer can never take the routing, packing, or webhook
rules down with it.
"""
