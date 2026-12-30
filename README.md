# Fibrin

Fibrin is a standalone Blood port of the peer transport in
[Tailcat at 755f7077](https://github.com/tailscale/tailcat/tree/755f707760abe40c9f273aa3c11736d2c7ce9f3f).
Two processes exchange a `tc…` address, meet over a DERP relay and try to
establish a direct UDP path. Applications can open TCP streams and send UDP
datagrams without a kernel tunnel, a central account or administrator access.

The CLI, library, relay, network stack, hybrid handshake and example are all
Blood. The build uses Blood 0.0.25 and its locked packages. There is no Go
toolchain, Go runtime, native bridge or separate shared library to install.
The tested platform is macOS on Apple silicon.

**Experimental.** The cryptography and networking code have not been
independently audited. Keep this out of production until reviewed.

## Build and try it locally

Install Blood 0.0.25 and the macOS Command Line Tools. Set `BLOOD` to the
absolute compiler path if it is outside PATH. The first build fetches and
verifies the Blood packages in `package.lock`.

```sh
scripts/build
build/fibrin --help
build/fibrin --key=new --derpmap-url=none
```

The last command starts a one-shot receiver with a disposable loopback relay.
It prints an address to stderr. In another terminal on the same machine,
paste that address at the read prompt.

```sh
read -r addr
printf 'hello\n' | build/fibrin --key=new "$addr"
unset addr
```

The receiver prints the message and exits. For a datagram, use `--udp` on
the sender. For two different hosts, omit `--derpmap-url=none` on the
receiver. Normal operation can contact public infrastructure.

## Serve an application

Generate a persistent identity on the client. Give the server the public
`nodekey:…` printed by this command.

```sh
build/fibrin genkey --client --key=workstation
```

On the server, read the public key and expose local TCP and UDP port 8080
to that identity. Use `8080:127.0.0.1:3000` to map another local port, or
`8080:unix:/path/to/socket` for a Unix stream socket.

```sh
read -r public_key
build/fibrin --key=new serve --allow="$public_key" 8080
```

Give the new address privately to the client. These commands check the
path and bind a free local TCP port. The forwarder prints its listening
address and stays in the foreground.

```sh
read -r addr
build/fibrin --key=workstation ping --until-direct --timeout=15s "$addr"
build/fibrin --key=workstation forward "$addr" 0:8080
```

A direct ping can time out when a relay is needed. Omit `--until-direct`
to accept either path. Other supported commands include the following.

- `socks ADDRESS` binds a loopback SOCKS5 listener for TCP CONNECT requests
  to `server.tailcat`. Use remote hostname resolution in the SOCKS client.
- `serve perf` and `perf --time=5s ADDRESS` test throughput on port 5201.
  TCP, UDP, reverse, bidirectional and JSON modes are available. Use
  `--via-derp` only with your own embedded relay.
- `relay` starts a loopback DERP, STUN and map service. Its last output
  field is the map port for `--relay=127.0.0.1:MAP_PORT`.
- `serve --json` adds a JSON line with `listenAddr` on stdout.
  `TAILCAT_ADDR_FILE` writes the address to a new private file.
  `--full-address` embeds the relay information. Local relays always embed it
  when started with `--derpmap-url=none`.
- `parse ADDRESS` displays decoded metadata including any pre-shared key.
  A dotted destination can also resolve a `tailcat=` TXT record. The
  resolver uses UDP and rejects truncated replies.

## Using the Blood package

[The round-trip example](examples/roundtrip.blood) is a separate package
that imports `fibrin`. Its [manifest](examples/package.blood) and the
[workspace](workspace.blood) show the dependency and capability grants.
The example expects an echo service on port 8181 for both TCP and UDP.

1. Pass a fresh 32-byte private key to `Network.open` in a `Config`.
   Clients supply `address`. Servers specify `ports` and `allow`, then
   share `Network.address` privately. Use `local_relay` for local tests.
2. Drive `turn()` regularly on one owner. It advances relay and UDP I/O,
   discovery, key rotation and retransmission. Servers receive newly
   accepted handles. Clients wait for `ready()` before calling
   `streams.dial` with `remote()` and a monotonic millisecond timestamp.
3. Respect `writable`, drain `read`, call `finish` for a write half-close,
   and `remove` after the stream closes. UDP payloads are limited to
   1,232 bytes. Call `close` on the network and wipe caller-owned secrets.
4. `set_access(key, .Grant)` and `set_access(key, .Revoke)` switch the
   server to allowlist mode. Removed peers lose their active sessions,
   streams and queued packets. Use an initial `allow: ["none"]` for
   deny-by-default operation.

## Security and compatibility

The transport requires Tailcat's experimental hybrid WireGuard handshake
with X25519 and ML-KEM-768. Classic-only addresses and `--hybrid=false`
are refused. Use `serve --hybrid` with a compatible upstream server.
Post-quantum protection applies to the key exchange. Identity authentication
still uses classical keys. The Blood implementation of ML-KEM has been
checked against [NIST ACVP vectors](https://github.com/usnistgov/ACVP-Server/tree/master/gen-val/json-files).
Those checks do not establish side-channel resistance or certification.

**Treat an address like a password.** By default it contains a random
128-bit pre-shared key and anyone holding it can use the service. Shell
arguments can appear in process listings. Keep addresses, parse output,
keys and logs out of version control and public DNS. Use trusted channels
to exchange addresses and explicit allowlists for long-lived services.
`--psk=false` removes the extra admission secret. Only use this option
with a separate access policy. Saved keys use a Fibrin-specific directory
and private permissions.

The default map is fetched from `https://tailcat.dev/derpmap.json`.
If that request fails at the transport layer, the client can try four
bootstrap relay hostnames with normal TLS verification. Custom map failures
do not fall back to the public map. The loopback test relay embeds a TLS
leaf in the unused IPv6 field and its SHA-256 pin in `CertName`.

This port covers the transport and a subset of the upstream CLI. It has
no built-in SSH or SFTP, `cp`, `recv`, command execution or exit-node
routing. Direct discovery uses IPv4. A failed relay connection requires
reopening the network. Internet NAT combinations and long-running production
loads still need testing.

## Verification

```sh
scripts/check
blood --frozen test --engine native --asan
FIBRIN_TEST_ROTATION=1 python3 -E tests/sdk.py
```

The native unit and protocol tests are Blood. The shell scripts automate
the compiler. Python 3.9+ from the standard library drives external processes
and echo sockets for the integration checks. The default suite uses private
loopback relays. Optional checks accept an already installed hybrid-capable
Tailcat binary and a trusted SSH destination running Apple silicon macOS.

```sh
scripts/check --stock /absolute/path/to/tailcat --mac user@host
```

SSH carries the bootstrap relay between hosts. The test requires a direct
UDP path and verifies the received bytes. The optional stock binary is used
only as a separate interoperability peer.

The port retains the [Tailscale BSD notice](LICENSE.tailscale) and
[WireGuard MIT notice](LICENSE.wireguard). A license for original Fibrin
code has yet to be chosen.
