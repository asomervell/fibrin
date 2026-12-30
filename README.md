# Fibrin

Fibrin connects two processes over TCP or UDP using a compact Tailcat address.
The peers rendezvous over a DERP relay and try to establish a direct UDP path.
They can keep using the relay when a direct path is unavailable. Neither peer
needs a central account, a kernel tunnel, or administrator privileges.

This is an independent, experimental native port of
[Tailcat at 755f7077](https://github.com/tailscale/tailcat/tree/755f707760abe40c9f273aa3c11736d2c7ce9f3f).
It combines a Blood protocol library and application API with the upstream Go
network engine and command implementations. It has no application-specific
dependencies. The tested platform is Apple silicon macOS.

## Build

Use Blood 0.0.25, Go 1.27.4 or newer with cgo, a C compiler, Git and Python 3.
On macOS install the Command Line Tools. Set `BLOOD` to the absolute path of
the compiler if it is outside PATH.

```sh
scripts/build
./build/fibrin --help
scripts/library
```

The first build downloads Go modules and may fetch a matching Go toolchain.
The build script verifies the pinned Tailcat module and go.mod checksums,
copies the source to a disposable directory and applies the patches there.
It leaves the Go module cache untouched. The CLI includes the Blood core.
Applications using the SDK also need the shared library produced by
`scripts/library`.

## Send a message

Start a receiver in one terminal. It prints a fresh `tc…` address to stderr
and writes the received bytes to stdout. Normal use can contact public DERP
infrastructure. The tests below use private relays.

```sh
./build/fibrin --key=new
```

Transfer the address privately. In a second terminal run the following
commands, pasting the address at the read prompt.

```sh
read -r addr
printf 'hello\n' | ./build/fibrin --key=new "$addr"
unset addr
```

To reach a service on the receiver's local port 8080, start
`./build/fibrin --key=new serve 8080`. Use its new address with
`./build/fibrin forward "$addr" 0:8080` on the client. The client prints
a free loopback port. Use `./build/fibrin ping --until-direct "$addr"` to
check for a direct path. A timeout can mean the peers need a relay.

## Security and compatibility

Fibrin requires Tailcat's [experimental hybrid WireGuard handshake](https://github.com/tailscale/tailcat/blob/755f707760abe40c9f273aa3c11736d2c7ce9f3f/README.md#key-management)
with ML-KEM-768. Clients decline classic addresses and servers reject
`--hybrid=false`. A compatible stock Tailcat server must use `serve --hybrid`.
The default hybrid address also contains a 128-bit pre-shared key. The upstream
`--psk=false` option removes that extra admission secret while retaining the
hybrid handshake. Hybrid key exchange does not provide post-quantum identity
signatures. This port has had no independent security audit.

**Treat the address as a secret.** With the default admission policy, anyone
with it can use the advertised service. Shell arguments may appear in process
listings. The CLI's `parse` command can print key material. Keep addresses,
key files, test logs and diagnostics out of version control and public DNS.

For persistent services, generate a client key with
`./build/fibrin genkey --client --key=workstation`. Give the server only the
printed public key. Use `./build/fibrin serve --allow="$public_key" 8080`
and connect with `./build/fibrin --key=workstation "$addr" 8080`.
An empty initial SDK allowlist admits every client with the address. Configure
authorized keys before starting the server. Review the consequences of exposing
SSH, command execution, files, network exit or all ports before enabling them.

Saved keys live under the platform config directory in `fibrin/keys`.
The `tc` prefix, `tailcat=` TXT record format, `TAILCAT_ADDR_FILE` and
`TAILCAT_DERPMAP_URL` remain compatible. Diagnostic parsing can inspect
classic addresses. The native decoder limits addresses to 65,536 bytes and
rejects malformed, duplicate or unrecognized wire fields.

## Blood applications

[The round-trip example](sdk/examples/roundtrip.blood) is a separate package
in the [SDK workspace](sdk/workspace.blood). It starts a server with a private
relay, admits a client key and sends data both ways over TCP and UDP. It also
shows cancellation, TCP half-close, path metadata and key revocation.

- Provide the `fibrin.Transport` effect around operations. Create a
  `fibrin.Token` with a timeout in nanoseconds. Its deadline applies to all
  operations sharing it. Use `defer` to close each acquired handle once.
- Use `Server.new` with `ServerConfig` or `Server.from_json` for an embedded
  relay region. Call `start`, obtain the address from `info`, then `listen`
  and `accept`. On the peer, pass the address to `Client.new` and call `dial`.
- `Connection.send` completes partial stream writes. It sends a single UDP
  datagram up to 1,232 bytes. Read TCP until `.Eof`. Use `parse_address` for
  metadata that omits the pre-shared key.
- On macOS, place `libfibrin.dylib` in a `lib` directory next to the application
  or set the library search path for development. See [the SDK package](sdk/fibrin/package.blood)
  for the native link settings.

## Verification

```sh
scripts/check
# Optionally include a trusted second Apple silicon Mac
scripts/check --mac user@host
```

The checks compile and test both Blood packages, run the application example,
compare random binary transfers against an unmodified build of the pinned
Tailcat revision in both directions, check downgrade refusal and run the Go
suite. Three upstream expectations change for the CLI name, the hybrid flag
on a PSK-free test fixture and earlier refusal of classic clients. The optional
browser demos and WebAssembly builds are outside this native port.

The second-Mac check uses existing SSH credentials and a known host key.
It copies the CLI to a private temporary directory, forwards the test relay
over SSH, requires a direct peer UDP ping and compares transferred bytes.
It removes the copy on exit. Detailed local Go test output is in
`build/test-results.jsonl` and can contain temporary addresses.

## Source and attribution

[The Blood core](src) implements address and relay CBOR, discovery packets,
peer IP derivation, admission and restart decisions, service dispatch,
forward mappings and DNS validation. [The adapter](bridge) links it to
Tailcat's Go implementation of WireGuard, DERP, NAT traversal, the user-space
network stack, session I/O and CLI services. [The Blood SDK](sdk/fibrin) uses
a C binding to the same engine. Upstream raw diagnostic parsing remains in Go.

Tailcat-derived code retains the [upstream BSD three-clause notice](LICENSE.tailscale).
No license for the remaining original work has been selected. Review licensing
and third-party notices before redistribution.
