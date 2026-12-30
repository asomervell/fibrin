# Fibrin

Send a stream between two computers, forward a local port, or share a directory
with a private invitation. Fibrin is an independent [Blood](https://github.com/anomalyco/blood)
port of [Tailcat](https://github.com/tailscale/tailcat/tree/755f707760abe40c9f273aa3c11736d2c7ce9f3f).
It runs in user space without a Tailscale account, a VPN setup, or a Go dependency.

**Experimental.** The transport requires hybrid X25519 and ML-KEM-768 key
exchange. Identity authentication still uses classical keys. The cryptography
and network stack have not been independently audited. Use test data and
keep Fibrin out of production. See the [security policy](SECURITY.md).

## Download for Apple silicon

[Download v0.3.1](https://github.com/asomervell/fibrin/releases/tag/v0.3.1)
for Apple silicon Macs. The executable targets macOS 15 or newer and is
Developer ID signed and notarized. In an empty directory on each Mac, run

```sh
base=https://github.com/asomervell/fibrin/releases/download/v0.3.1
curl -fLO "$base/fibrin-macos-arm64.tar.gz" &&
curl -fLO "$base/SHA256SUMS" &&
shasum -a 256 -c SHA256SUMS &&
tar -xzf fibrin-macos-arm64.tar.gz &&
codesign --verify --strict ./fibrin &&
./fibrin version
```

## Send your first message

On the receiving Mac, run

```sh
./fibrin --key=new
```

Leave it running. Send the printed `tc…` invitation privately to the other
Mac. **Anyone with the invitation can connect.** Keep it out of screenshots,
issue reports and logs.

On the sending Mac, run this line, paste the invitation and press Return.

```sh
read -r addr
```

Then send a message.

```sh
printf 'hello from Fibrin\n' | ./fibrin --key=new "$addr"
unset addr
```

The receiver prints `hello from Fibrin` and exits. Start it again for a fresh
invitation. For a local test, add `--derpmap-url=none` to the receiver and
use a second terminal on the same Mac.

## How the connection works

The peers meet through a DERP relay and try to establish a direct UDP path
over IPv4 or IPv6. The relay can carry encrypted traffic when a direct path
is unavailable. The default configuration contacts public infrastructure.
A direct path can use a VPN interface if one is active.

Use `./fibrin --help` for the command list or `./fibrin readme` for the
offline manual. For ongoing access, use a persistent client identity and an
explicit server allowlist.

- [Forward a port and restrict clients](docs/guide.md#serve-an-application)
- [Use SSH, copy files and receive uploads](docs/guide.md#run-commands-and-transfer-files)
- [Embed Fibrin in a Blood program](docs/guide.md#using-the-blood-package)
- [Understand the security and compatibility limits](docs/guide.md#security-and-compatibility)
- [Troubleshoot a connection](docs/guide.md#troubleshooting)

## Build from source

Install [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25)
and the macOS Command Line Tools. The workspace pins the compiler and
`package.lock` pins the packages. From the repository root, run

```sh
scripts/build
build/fibrin version
scripts/check
```

Set `BLOOD` to the compiler's absolute path if it is outside your PATH.
The full suite also needs Python 3.9 or newer and OpenSSH tools.
See [Contributing](CONTRIBUTING.md) for development and test instructions,
and the [changelog](CHANGELOG.md) for release history.

## License

Copyright 2026 Andrew Somervell. Original Fibrin code and documentation
are licensed under the [Apache License 2.0](LICENSE). The Tailcat and
Tailscale ports retain their [BSD terms](licenses/Tailscale.txt), and
the wireguard-go port retains its [MIT terms](licenses/WireGuard.txt).
See [NOTICE](NOTICE) for attribution and the licenses included with binaries.
