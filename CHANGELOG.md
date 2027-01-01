# Changelog

## [0.4.2](https://github.com/asomervell/fibrin/releases/tag/v0.4.2) · 2026-12-31

- Upgraded the compiler, runtime and locked Blood packages to 0.0.30.
- ARM64 builds now require Apple Clang 17+ or upstream Clang 18+.

## [0.4.1](https://github.com/asomervell/fibrin/releases/tag/v0.4.1) · 2026-12-31

- Upgraded the compiler, runtime and locked Blood packages to 0.0.29.
- Declared the libc access required for SSH and SFTP terminal handling.

## [0.4.0](https://github.com/asomervell/fibrin/releases/tag/v0.4.0) · 2026-12-30

- Upgraded the compiler, runtime and locked Blood packages to 0.0.28.
- Added native Linux x86-64 and ARM64 archives and a Windows x64 ZIP
  alongside the signed, notarized Apple silicon build.
- Added native CI checks for hybrid connections, ping and byte-for-byte
  transfers using both default and relay-only routing on all four builds.
- Windows uses temporary identities. See the [guide](docs/guide.md#windows-limitations)
  for service and IPv6 discovery restrictions.

## [0.3.1](https://github.com/asomervell/fibrin/releases/tag/v0.3.1) · 2026-12-30

First public prerelease for Apple silicon Macs.

- A fresh build obtains package verification records before compiling
  with the locked versions. The build stops if fetching changes the lockfile.
- The download includes the Apache 2.0 license, attribution, third-party
  licenses, a quick start and a longer guide. Both documents are also
  available offline through `fibrin readme`.
- The network protocol is unchanged from 0.3.0.

## [0.3.0](https://github.com/asomervell/fibrin/releases/tag/v0.3.0) · 2026-12-30

- Introduced a standalone Blood CLI and library for Tailcat-compatible
  hybrid connections with X25519 and ML-KEM-768.
- Added direct UDP discovery over IPv4 and IPv6, STUN and DERP fallback.
- Included port forwarding, SSH, file transfers, SOCKS, exit routing and
  throughput tests.

The original archive predates the Apache 2.0 license announcement. Its
embedded README describes the project at the time of that build. See the
[current license](LICENSE) and [attribution](NOTICE).
