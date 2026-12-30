# Fibrin

Send a stream between two computers, forward a local port, or share a directory
with a private invitation. Fibrin is an independent [Blood](https://github.com/anomalyco/blood)
port of [Tailcat](https://github.com/tailscale/tailcat/tree/755f707760abe40c9f273aa3c11736d2c7ce9f3f).
It runs in user space without a Tailscale account, a VPN setup, or a Go dependency.

**Experimental.** The transport requires hybrid X25519 and ML-KEM-768 key
exchange. Identity authentication still uses classical keys. The cryptography
and network stack have not been independently audited. Use test data and
keep Fibrin out of production. See the [security policy](SECURITY.md).

## Download Fibrin 0.4.0

Choose an archive for each computer. The [prerelease](https://github.com/asomervell/fibrin/releases/tag/v0.4.0)
includes [SHA256SUMS](https://github.com/asomervell/fibrin/releases/download/v0.4.0/SHA256SUMS)
and a standalone executable in each archive.

| Platform | Download | Requirements |
| --- | --- | --- |
| macOS on Apple silicon | [fibrin-macos-arm64.tar.gz](https://github.com/asomervell/fibrin/releases/download/v0.4.0/fibrin-macos-arm64.tar.gz) | macOS 15 or newer, Developer ID signed and notarized |
| Linux x86-64 | [fibrin-linux-x86_64.tar.gz](https://github.com/asomervell/fibrin/releases/download/v0.4.0/fibrin-linux-x86_64.tar.gz) | glibc 2.34 or newer |
| Linux ARM64 | [fibrin-linux-arm64.tar.gz](https://github.com/asomervell/fibrin/releases/download/v0.4.0/fibrin-linux-arm64.tar.gz) | glibc 2.34 or newer |
| Windows x64 | [fibrin-windows-x86_64.zip](https://github.com/asomervell/fibrin/releases/download/v0.4.0/fibrin-windows-x86_64.zip) | [Visual C++ x64 runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe), unsigned executable |

### macOS and Linux

Run this in an empty directory. On Linux, set `file` to the archive name
for your processor from the table above.

```sh
file=fibrin-macos-arm64.tar.gz
base=https://github.com/asomervell/fibrin/releases/download/v0.4.0
curl -fLO "$base/$file" &&
curl -fLO "$base/SHA256SUMS" &&
grep -F "  $file" SHA256SUMS | shasum -a 256 -c - &&
tar -xzf "$file" &&
./fibrin version
```

On macOS, verify the signature with `codesign --verify --strict ./fibrin`.
On Linux, you can replace `shasum -a 256` with `sha256sum`.

### Windows

Download the ZIP and SHA256SUMS into an empty directory. Open PowerShell
there and run

```powershell
$file = "fibrin-windows-x86_64.zip"
$hash = (Get-FileHash $file -Algorithm SHA256).Hash
if ((Get-Content SHA256SUMS) -notcontains "$hash  $file") { throw "Checksum mismatch" }
Expand-Archive $file -DestinationPath .
.\fibrin.exe version
```

Use `--key=new` on Windows. Start with the one-shot transfer below.
See [Windows limitations](docs/guide.md#windows-limitations) before
setting up services.

## Send your first message

On the receiving computer, run `./fibrin --key=new` on macOS or Linux,
or `.\fibrin.exe --key=new` in PowerShell. Leave it running and send the
printed `tc…` invitation privately to the sender. **Anyone with the
invitation can connect.** Keep it out of screenshots, issue reports and logs.

On macOS or Linux, run `read -r addr`, paste the invitation and press
Return. Then send a message.

```sh
printf 'hello from Fibrin\n' | ./fibrin --key=new "$addr"
unset addr
```

In PowerShell, use the following commands instead.

```powershell
$addr = Read-Host "Invitation"
"hello from Fibrin" | .\fibrin.exe --key=new $addr
Remove-Variable addr
```

The receiver prints `hello from Fibrin` and exits. Start it again for a fresh
invitation. For a local test, add `--derpmap-url=none` to the receiver and
use a second terminal on the same computer.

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

Install [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28)
and your platform's native build tools. The workspace pins the compiler and
`package.lock` pins the packages. On macOS, run these commands from the
repository root. For Linux and Windows, see [Contributing](CONTRIBUTING.md).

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
