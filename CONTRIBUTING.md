# Contributing to Fibrin

For a bug or a proposed change, describe what you tried and what outcome
you expected. Check [existing issues](https://github.com/asomervell/fibrin/issues)
first. Follow the [security policy](SECURITY.md) for sensitive reports.

## Local development

For the full integration suite use an Apple silicon Mac with Command Line
Tools (Apple Clang 17+), Python 3.9 or later, OpenSSH tools and [Blood 0.0.30](https://github.com/anomalyco/blood/releases/tag/v0.0.30).
Set `BLOOD` to the absolute path of the compiler if needed. The first
build downloads packages and verifies them against the lockfile. Use
`scripts/build` before running individual frozen checks with a new cache.

On Linux, install Clang (18+ on ARM64, 16+ on x86-64) and `shasum`, run `scripts/build` and then run
`blood --frozen test --engine native`. On Windows x64, install Clang 16+
and lld-link, Visual Studio Build Tools with the C++ desktop workload
and a Windows SDK. From PowerShell at the repository root, run

```powershell
blood pkg fetch
git diff --exit-code -- package.lock
blood --frozen check
blood --frozen lint
New-Item -ItemType Directory -Force build | Out-Null
blood --frozen build fibrin.main -o build/fibrin.exe
python -E tests/portable.py build/fibrin.exe
```

On macOS and Linux, run `python3 -E tests/portable.py build/fibrin` for
the same loopback handshake, ping and byte transfer checks. The
[CI workflow](https://github.com/asomervell/fibrin/blob/main/.github/workflows/test.yml)
builds and tests on native runners for all four release targets.

Keep the runtime and protocol implementation in Blood. Prefer a focused
regression test for a bug. For protocol changes, identify the upstream
revision, explain any compatibility differences and exercise both a
successful exchange and the relevant failure case.

The CLI embeds the [README](README.md) followed by the [guide](docs/guide.md).
After editing either, run `scripts/embed-readme` and include the generated
Blood file. The check script compares the compiled manual with the sources.

## Verification

```sh
scripts/check
blood --frozen test --engine native --asan
FIBRIN_TEST_ROTATION=1 python3 -E tests/sdk.py
```

The native unit and protocol tests are Blood. The shell scripts automate
the compiler. Python 3.9+ from the standard library drives external processes
and echo sockets for the integration checks. The SSH tests generate temporary keys with `ssh-keygen` and start a disposable
`ssh-agent`. The default suite uses private
loopback relays. Optional checks accept an already installed hybrid-capable
Tailcat binary and a trusted SSH destination running Apple silicon macOS.

```sh
scripts/check --stock /absolute/path/to/tailcat --mac user@host
```

SSH carries the bootstrap relay between hosts. The test requires a direct
UDP path and checks the received bytes, a forced command and an SFTP listing. The optional stock binary is used
only as a separate interoperability peer.

To test the normal public map and a compact invitation on two dual-stack
Macs, run `python3 -E tests/devices.py --mac user@host`. This uses SSH to
stage and launch the binary with forwarding disabled. It checks a one-shot
message, direct IPv6 with explicit and automatic receiver addressing,
direct IPv4 and relay-only transfers. Both Macs need a routable IPv6
address on `en0`, or specify another interface with `--interface`.

For concurrency and longer throughput checks, run
`python3 -E tests/extended.py`. Cross-device tests stage the executable in
a temporary directory on the other machine. Use only hosts you control.

## Pull requests

Explain the user-visible effect, list checks you ran and mention any
untested platforms. Keep real addresses, private keys, credentials, caches
and binaries out of patches. Preserve attribution for upstream material.
Contributions to Fibrin are submitted under the [Apache License 2.0](LICENSE).
The existing third-party terms in [NOTICE](NOTICE) continue to apply.

Please follow the [code of conduct](CODE_OF_CONDUCT.md).
