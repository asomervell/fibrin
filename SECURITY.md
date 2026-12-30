# Security policy

Fibrin is experimental. The project has no production support guarantee or
independent cryptographic audit. Use the newest prerelease when reproducing
a problem. Reports about older versions are welcome.

## Report a vulnerability privately

[Open a private report on GitHub](https://github.com/asomervell/fibrin/security/advisories/new).
Include the affected version or commit, OS and architecture, the expected
security boundary, the observed behavior and the smallest steps that show
the problem. Use disposable keys, synthetic data and machines you control.

Do not post a vulnerability in a public issue or pull request. Omit live
invitations, QR codes, private keys, SSH agent data, packet captures
containing user traffic and unredacted logs. A decoded invitation can
contain the same secret as the original.

## Before you share a service

- Anyone with a default invitation can use it while the server is running.
  Exchange it privately. Use an explicit client public key with `--allow`
  for ongoing access. Avoid publishing invitations in DNS.
- Command-line arguments can appear in process listings. Reading an
  invitation with `read` keeps it out of shell history but does not hide
  it from other processes with permission to inspect arguments.
- Run as an unprivileged user. Shell and command services inherit that
  user's permissions. A file share does not confine a separately enabled
  shell. Exit nodes can reach services on the server's private network.
- A relay can observe connection metadata. Peers can learn interface
  addresses during direct discovery. The [guide](docs/guide.md#security-and-compatibility)
  covers hybrid key exchange, classical authentication and relay selection.

## If an invitation or key leaks

Stop the affected process. Restart with `--key=new` for a fresh identity
and invitation. If you used a saved server identity, retire it and replace
the old invitation wherever it was distributed. Remove compromised client
keys from allowlists and restart affected services with the updated list.
Replace any exposed SSH keys separately.
