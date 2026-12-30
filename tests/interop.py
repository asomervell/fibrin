"""Test real hybrid sessions without accounts or shared relays."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess as sp
import re
import shlex
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LOCAL = str(ROOT/'build/fibrin')
FLAGS = ['--key=new', '--derpmap-url=none']


@contextlib.contextmanager
def listening(exe, directory, *options, key='new'):
    address = directory/'addr'
    address.unlink(missing_ok=True)
    env = dict(os.environ, TS_DEBUG_TAILCAT_LOCAL_DERP='1', TAILCAT_ADDR_FILE=str(address))
    with (directory/'stderr').open('wb') as err, (directory/'data').open('wb') as output:
        with sp.Popen([exe, f'--key={key}', '--derpmap-url=none', 'serve', *options], env=env, stdin=sp.DEVNULL,
                      stdout=output, stderr=err) as proc:
            try:
                for _ in range(300):
                    if address.exists() and address.stat().st_size:
                        yield proc, address.read_text().strip()
                        return
                    if proc.poll() is not None:
                        break
                    time.sleep(.05)
                raise RuntimeError('server did not publish its local relay address')
            finally:
                if proc.poll() is None:
                    proc.kill()


def run(cmd, payload=b'', timeout=30):
    try:
        result = sp.run(cmd, input=payload, capture_output=True, timeout=timeout)
    except sp.TimeoutExpired:
        # Never include the argument vector. It can contain a live address.
        raise RuntimeError(f'{Path(cmd[0]).name} timed out') from None
    if result.returncode:
        raise RuntimeError(f'{Path(cmd[0]).name} exited {result.returncode}')
    return result.stdout


SSH = ['ssh', '-oBatchMode=yes', '-oStrictHostKeyChecking=yes', '-oConnectTimeout=8']


@contextlib.contextmanager
def remote_binary(host):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.@-]*', host):
        raise ValueError('expected a trusted SSH hostname')
    remote = run([*SSH, host, 'umask 077; mktemp -d /private/tmp/fibrin.XXXXXXXX']).decode().strip()
    if not re.fullmatch('/private/tmp/fibrin[.][A-Za-z0-9]{8}', remote):
        raise ValueError('unexpected remote temporary path')
    try:
        run([*SSH, host, f'cat > {remote}/fibrin && chmod 700 {remote}/fibrin'], Path(LOCAL).read_bytes())
        yield remote+'/fibrin'
    finally:
        run([*SSH, host, f'rm -f {remote}/fibrin && rmdir {remote}'])


def transfer(server, client, path, remote=None, binary=None):
    payload = os.urandom(1024 * 1024 + 37)
    options = ['--hybrid'] if server != LOCAL else []
    with listening(server, path, *options) as (proc, addr):
        info = json.loads(run([client, 'parse', addr]))
        assert info['Hybrid'] is True
        assert len(info['PresharedKey']) == 36
        command = [client, *FLAGS, addr]
        if remote:
            relay = info['Region'][0]['Nodes'][0]['DERPPort']
            # Tunnel only the local test relay. Any direct UDP route reported
            # by the peers must be established between the two actual hosts.
            ssh = [*SSH,
                   '-oExitOnForwardFailure=yes','-R',f'127.0.0.1:{relay}:127.0.0.1:{relay}',remote]
            probe = [binary, *FLAGS, 'ping', '--until-direct', '--timeout=25s', addr]
            pongs = run([*ssh, shlex.join(probe)], timeout=35).decode().splitlines()
            assert pongs[-1].startswith('pong in ') and 'via DERP(' not in pongs[-1]
            print('direct cross-Mac UDP path confirmed', flush=True)
            command = [*ssh, shlex.join([binary, *FLAGS, addr])]
        run(command, payload, timeout=60)
        assert proc.wait(timeout=15) == 0
        assert (path/'data').read_bytes() == payload
    print(f'{Path(server).name} <- {Path(client).name} ({remote or "local"}), {len(payload)} bytes OK', flush=True)


def persisted_keys(path):
    client = path/'client.private.json'
    server = path/'server.private.json'
    public = run([LOCAL, 'genkey', '--client', f'--key={client}']).decode().strip()
    advertised = run([LOCAL, 'genkey', f'--key={server}']).decode().strip()
    info = json.loads(run([LOCAL, 'parse', advertised]))
    assert info['Hybrid'] and public.startswith('nodekey:')
    assert all(k.stat().st_mode & 0o077 == 0 for k in (client, server))
    with listening(LOCAL, path, f'--allow={public}', key=server) as (proc, addr):
        expected = json.loads(run([LOCAL, 'parse', addr]))
        assert expected['ServerPublic'] == info['ServerPublic']
        assert expected['PresharedKey'] == info['PresharedKey']
        payload = os.urandom(4096)
        run([LOCAL, f'--key={client}', '--derpmap-url=none', addr], payload)
        assert proc.wait(timeout=15) == 0
        assert (path/'data').read_bytes() == payload
    print('saved keys, private permissions and client allowlist OK', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stock', help='path to a stock hybrid-capable Tailcat')
    parser.add_argument('--mac', help='known SSH destination, Apple Silicon')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        persisted_keys(path)
        transfer(LOCAL, LOCAL, path)
        if args.mac:
            with remote_binary(args.mac) as remote:
                transfer(LOCAL, LOCAL, path, args.mac, remote)
        if args.stock:
            transfer(args.stock, LOCAL, path)
            transfer(LOCAL, args.stock, path)
            with listening(args.stock, path) as (_, addr):
                classic = sp.run([LOCAL, *FLAGS, addr], input=b'x', capture_output=True, timeout=8)
                assert classic.returncode and b'ML-KEM-768' in classic.stderr
        disabled = sp.run([LOCAL, *FLAGS, 'serve', '--hybrid=false'], capture_output=True, timeout=5)
        assert disabled.returncode and b'ML-KEM-768' in disabled.stderr
        print('downgrade rejection OK')


if __name__ == '__main__':
    main()
