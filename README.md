# Fibrin

Fibrin is a standalone Blood port of the command-line tools and peer transport in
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

## Try two Macs

On each Apple silicon Mac, download the prerelease using a GitHub account
with repository access. Run these commands in an empty directory.

```sh
gh release download v0.3.0 -R asomervell/fibrin -p fibrin-macos-arm64.tar.gz -p SHA256SUMS
shasum -a 256 -c SHA256SUMS && tar -xzf fibrin-macos-arm64.tar.gz
```

On the receiving Mac, run `./fibrin --key=new`. Leave it running and send
the printed `tc…` invitation privately to the other Mac. Anyone with the
invitation can use it while the receiver is listening. On the sending Mac,
run the first line, paste the invitation and press Return, then run the
remaining lines.

```sh
read -r addr
printf 'hello\n' | ./fibrin --key=new "$addr"
unset addr
```

The receiver prints `hello` and exits. Both Macs contact the public relay
infrastructure. They can communicate through the relay when direct UDP is
unavailable. For an ongoing port forward, follow the application example
below, replacing `build/fibrin` with `./fibrin`.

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

- `browse ADDRESS` forwards port 80 to a free loopback port and opens
  the URL in the default browser. Use `forward --open-browser` for other ports.
- `socks [ADDRESS] [COMMAND ...]` runs a loopback SOCKS5 proxy. With a command,
  it sets `all_proxy` for that child and returns the child's exit status.
  With an address, use `server.tailcat` to reach the server. With or without
  a default server, compact addresses can be used as SOCKS hostnames.
  Use SOCKS hostname resolution to keep these addresses out of local DNS.
- `serve --allow=PUBLIC_KEY exit-node` lets the named client reach other
  destinations over TCP or UDP. Use `forward ADDRESS 0:IP:PORT`, a SOCKS5
  CONNECT or UDP ASSOCIATE request, or `ADDRESS IP:PORT`. An exit node can
  reach private services on the server's network. Only grant it to trusted
  clients. Ordinary port forwards do not enable exit routing.
- `serve perf` and `perf --time=5s ADDRESS` test throughput on port 5201.
  TCP, UDP, reverse, bidirectional and JSON modes are available. Use
  `--via-derp` only with your own embedded relay.
- `relay` starts a loopback DERP, STUN and map service. Its last output
  field is the map port for `--relay=127.0.0.1:MAP_PORT`.
- `genkey --region=list` lists bootstrap regions. Select a numeric ID,
  region code, city substring or comma-separated relay hostnames with
  `--region`. Use `--fixed-region` to choose once and `--embed-derp-map`
  to include relay details. `resolve ADDRESS` expands a compact address.
  `printpub` shows the selected client public key. Use a saved key for a
  stable value.
- `serve --log` records peer admission and connection activity on stderr.
  Logs can contain public keys, network addresses, services and durations.
  `--qr` prints the same bearer address as a terminal QR code.
- `serve --json` adds a JSON line with `listenAddr` on stdout.
  `TAILCAT_ADDR_FILE` writes the address to a new private file.
  `--full-address` embeds the relay information. Local relays always embed it
  when started with `--derpmap-url=none`.
- `parse ADDRESS` displays decoded metadata including any pre-shared key.
  A dotted destination can also resolve a `tailcat=` TXT record. The
  resolver uses UDP and rejects truncated replies.

## Run commands and transfer files

SSH and SFTP v3 are implemented in Blood. To enable an SSH shell for a
specific client and public key, use the following on the server.

```sh
build/fibrin serve --allow="$public_key" ssh --ssh-authorized-keys="$HOME/.ssh/authorized_keys"
```

Use plain public keys without authorized_keys options. Fibrin accepts
comma-separated files, public key lines and `username@github` sources.
GitHub sources require an HTTPS request at startup. The session runs as
the server process owner. A username in the SSH request does not switch
system accounts.

```sh
build/fibrin --key=workstation ssh -i "$HOME/.ssh/id_ed25519" "$addr" uname -s
build/fibrin --key=workstation ssh "$addr"
```

Without a command, a local terminal requests a PTY. Without `-i`, the
client can use a local SSH agent and default Ed25519 or ECDSA identities.
For encrypted keys, load the identity into an agent. Direct identity
files must be unencrypted OpenSSH Ed25519, P-256 or P-384 keys. DNS-named
SSH destinations are probed with a fresh identity and no credentials.
A successful anonymous login blocks the connection unless you explicitly
choose `--skip-dns-safety-check`.

Appending `-- /absolute/program arg` to an SSH server restricts it to that
command and disables SFTP. `SSH_ORIGINAL_COMMAND` is untrusted input. Avoid
evaluating it as shell code. The `no-auth-ssh` service skips SSH user
authentication. Anyone admitted to that service can act as the server
user within the command policy. For a byte stream without an SSH layer,
`serve exec -- /absolute/program arg` starts one process per connection,
with `TAILCAT_PEER_KEY`, `TAILCAT_REMOTE_ADDR` and `TAILCAT_LOCAL_ADDR`.

A file-only service refuses command and shell requests. Choose one server
mode, then use its address with the client commands below.

```sh
build/fibrin serve --allow="$public_key" --files=./share:ro
build/fibrin serve --allow="$public_key" --files=./share:rw
build/fibrin recv --allow="$public_key" ./inbox
build/fibrin recv --allow="$public_key" --accept-dirs ./inbox
```

`serve files` shares the current directory read-only. `recv` uses flat
write-only mode (`:wo`) with unique server-chosen names. `--accept-dirs`
uses recursive write-only mode (`:wo+`). It allows creating and checking
directories, which can reveal whether a name already exists. Keep inboxes
separate from application code. A shell user already has the server
account's filesystem permissions, even when SFTP is rooted in a share.

```sh
build/fibrin --key=workstation ls -l "$addr:"
build/fibrin --key=workstation cp "$addr:report.txt" ./report.txt
build/fibrin --key=workstation cp -rp ./photos "$addr:"
```

Use `readme` to display this manual offline. After editing this file,
run `scripts/embed-readme` to update the embedded copy.

## Using the Blood package

[The round-trip example](examples/roundtrip.blood) is a separate package
that imports `fibrin`. Its [manifest](examples/package.blood) and the
[workspace](workspace.blood) show the dependency and capability grants.
The example expects an echo service on port 8181 for both TCP and UDP.

1. Pass a fresh 32-byte private key to `Network.open` in a `Config`.
   Clients supply `address`. Servers specify `ports` and `allow`, then
   share `Network.address` privately. Use `local_relay` for local tests.
   Set `Config.ipv6` to the IPv6 addresses to advertise. The example uses
   `fibrin.local_ipv6()` with the `Interfaces` and `std.Unsafe` effects to
   read the operating system interface list.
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

The CLI follows the pinned Tailcat release within the mandatory hybrid
profile. The inner SSH layer uses Ed25519 host signatures, AES-128-GCM,
and ML-KEM-768 with X25519 or X25519 alone. The outer tunnel always
requires the hybrid handshake. Host identity comes from the invitation.
For SSH through an exit node, the invitation authenticates the exit node
and does not pin a separate SSH host beyond it.

Fibrin handles one SSH session channel per connection. It does not read
OpenSSH configuration files. The copy client refuses symlinks and needs
a new target for same-server file copies. The SOCKS listener is restricted
to loopback. The CLI discovers direct paths over IPv4 and IPv6. Scoped
link-local IPv6 addresses are excluded. To test one family, use
`--advertise=IP` with a local address on each peer and run
`ping --until-direct`. This limits direct discovery to that family.
Region selection races STUN probes,
tries bounded HTTPS latency checks when UDP is unavailable, then falls back
to a random region. A lost external relay registration has a five-attempt,
30-second retry budget. Certificate and authentication failures stop
reconnection. Internet NAT combinations and long-running production loads
still need testing.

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

The port retains the [Tailscale BSD notice](LICENSE.tailscale) and
[WireGuard MIT notice](LICENSE.wireguard). A license for original Fibrin
code has yet to be chosen.
