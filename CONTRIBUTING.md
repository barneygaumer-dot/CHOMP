# Contributing

Create a focused branch from main. Describe the issue, proposed change, affected regions and validation evidence. Keep GUI, encoder, verifier and transport responsibilities separate.

Use synthetic fixtures and offline tests first. Do not execute live hardware tests without explicit operator authorization. For changes affecting programming, provide protected-byte comparisons, independent verification and hardware acceptance evidence where available. Never weaken safety gates merely to pass a test.

Before submitting, run `git diff --check`, inspect staged files and remove private snapshots, logs, device identifiers, vendor binaries and credentials. Existing tests may require private fixtures; document limitations rather than claiming unsupported passes.

Contribute only material you have permission to distribute. Once licensing is approved, contributions are intended to be under Apache-2.0. Do not submit proprietary vendor source or decompiled code.
