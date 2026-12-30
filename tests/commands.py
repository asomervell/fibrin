"""Run the CLI on a disposable map without a public network or a desktop."""
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from interop import FLAGS, LOCAL, invoke, listening, private_map, run, test_env


def require(predicate, message):
    if not predicate:
        raise RuntimeError(message)


def keys(path):
    with private_map(path, test_env()) as (url, _):
        base = [LOCAL, '--derpmap-url=' + url]
        info = invoke([*base, 'genkey', '--region=list'])
        require(not info.returncode and info.stderr.strip(), 'empty region list')
        number = info.stderr.split()[0].decode('ascii')
        key = '--key=' + str(path / 'server.private.json')
        compact = run([*base, 'genkey', key, '--region=' + number]).strip().decode()
        full = run([*base, 'resolve', compact]).strip().decode()
        parsed = json.loads(run([LOCAL, 'parse', full]))
        require(parsed['Hybrid'] and parsed['Region'][0]['Nodes'], 'resolve lost hybrid or relay metadata')
        require(run([*base, 'resolve', full]).strip().decode() == full, 'resolve changed a full address')
        client = run([LOCAL, 'genkey', '--client', '--key=client-default'])
        require(client == run([LOCAL, 'printpub']), 'printpub disagrees with genkey')
        require(b'client-default' in run([LOCAL, 'genkey', '--list']), 'saved client missing')
        run([LOCAL, 'genkey', '--delete', '--key=client-default'])
    print('offline keys, region list, printpub and address resolution OK', flush=True)


def access(path):
    key = '--key=' + str(path / 'allow.private.json')
    allowed = run([LOCAL, 'genkey', '--client', key]).decode().strip()
    with listening(LOCAL, path, '--qr', '--log', '--allow=' + allowed, 'exec', '--', '/bin/cat') as (_, addr):
        blocked = invoke([LOCAL, *FLAGS, 'ping', '--timeout=1500ms', addr])
        require(blocked.returncode > 0, 'unlisted identity admitted')
        require(run([LOCAL, key, '--derpmap-url=none', addr], b'hello') == b'hello', 'admitted identity failed')
        for _ in range(80):
            data = (path / 'data.stderr').read_bytes()
            if b'[conn] close' in data:
                break
            time.sleep(.05)
        require(b'\x1b[30;107m' in data and b'\x1b[0m' in data, 'QR missing on stderr')
        lines = [line for line in data.splitlines() if line.startswith((b'[peer]', b'[conn]'))]
        log = b'\n'.join(lines)
        require(log.count(b'[peer] refused') == 1, 'refused peer logging mismatch')
        require(('[peer] allowed key=' + allowed).encode() in log, 'wrong admitted peer')
        require(b'[conn] open' in log and b'[conn] close' in log and b'service=exec' in log,
                'open or close record missing')
        require(addr.encode() not in log and b'psk:' not in log, 'access log leaked invitation')
    print('QR display, admission, denial deduplication and connection logging OK', flush=True)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp).resolve()
        with patch.dict(os.environ, dict(HOME=tmp, XDG_CONFIG_HOME=tmp, TAILCAT_DERPMAP_URL='none')):
            keys(path)
            access(path)


if __name__ == '__main__':
    main()
