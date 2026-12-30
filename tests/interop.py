"""Exercise hybrid sessions over disposable loopback relays and direct UDP."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess as sp
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LOCAL = str(ROOT / 'build/fibrin')
FLAGS = ['--key=new', '--derpmap-url=none']
SSH = ['ssh', '-oBatchMode=yes', '-oStrictHostKeyChecking=yes', '-oConnectTimeout=8']


def test_env(relay_only=False):
    env = os.environ.copy()
    for key in ('TS_DEBUG_TAILCAT_LOCAL_DERP', 'TAILCAT_ADDR_FILE', 'TS_DEBUG_ALWAYS_USE_DERP'):
        env.pop(key, None)
    env.update(TAILCAT_DERPMAP_URL='none', NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
    if relay_only:
        env['TS_DEBUG_ALWAYS_USE_DERP'] = '1'
    return env


def invoke(cmd, payload=b'', timeout=30, relay_only=False):
    try:
        return sp.run(cmd, input=payload, capture_output=True, timeout=timeout, env=test_env(relay_only))
    except sp.TimeoutExpired:
        # Arguments and stderr can contain the bearer address.
        raise RuntimeError(f'{Path(cmd[0]).name} timed out') from None


def run(cmd, payload=b'', timeout=30, relay_only=False):
    result = invoke(cmd, payload, timeout, relay_only)
    if result.returncode:
        raise RuntimeError(f'{Path(cmd[0]).name} exited {result.returncode}')
    return result.stdout


@contextlib.contextmanager
def background(cmd, directory, output, env):
    with (directory / output).open('wb') as data, (directory / (output + '.stderr')).open('wb') as err:
        with sp.Popen(cmd, env=env, stdin=sp.DEVNULL, stdout=data, stderr=err) as proc:
            try:
                yield proc
            finally:
                if proc.poll() is None:
                    proc.kill()


def wait_file(proc, path, label, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f'{label} exited {proc.returncode} during startup')
        if path.exists() and path.stat().st_size:
            data = path.read_text()
            if '\n' in data or label == 'server':
                return data.splitlines()[0].strip()
        time.sleep(.05)
    raise RuntimeError(f'{label} startup timed out')


@contextlib.contextmanager
def private_map(directory, env):
    """Stock Tailcat needs a map even when the test supplies its only relay."""
    with background([LOCAL, 'relay'], directory, 'relay', env) as relay:
        line = wait_file(relay, directory / 'relay', 'private relay')
        match = re.fullmatch(r'DERP ([0-9]{1,5}) (\S+) ([0-9]{1,5})', line)
        if not match or not all(0 < int(match[i]) <= 65535 for i in (1, 3)):
            raise RuntimeError('invalid private relay announcement')
        yield f'http://127.0.0.1:{match[3]}/derpmap.json', int(match[1])


def private_port(info):
    regions = info.get('Region', [])
    nodes = regions[0].get('Nodes', []) if len(regions) == 1 else []
    if len(nodes) != 1 or nodes[0].get('IPv4') != '127.0.0.1':
        raise RuntimeError('expected one private loopback relay')
    # The native relay uses this otherwise-disabled field for the TLS leaf pin.
    v6 = nodes[0].get('IPv6', '')
    if v6 not in ('none', '') and not re.fullmatch(r'fibrin-[A-Za-z0-9_-]{1,1500}', v6):
        raise RuntimeError('expected one private loopback relay')
    port = nodes[0].get('DERPPort')
    if type(port) is not int or not 0 < port <= 65535:
        raise RuntimeError('invalid private relay port')
    return port


@contextlib.contextmanager
def listening(exe, directory, *options, key='new', relay_only=False):
    address = directory / 'addr'
    address.unlink(missing_ok=True)
    # Isolate stock's region-map cache, including the ephemeral map port.
    env = dict(test_env(relay_only), HOME=str(directory), XDG_CACHE_HOME=str(directory))
    with contextlib.ExitStack() as stack:
        url, relay_port = 'none', None
        if exe != LOCAL:
            url, relay_port = stack.enter_context(private_map(directory, env))
            options = ('--full-address', *options)
        cmd = [exe, f'--key={key}', f'--derpmap-url={url}', 'serve', *options]
        server_env = dict(env, TAILCAT_ADDR_FILE=str(address))
        proc = stack.enter_context(background(cmd, directory, 'data', server_env))
        addr = wait_file(proc, address, 'server')
        port = private_port(json.loads(run([exe, 'parse', addr])))
        if relay_port is not None and port != relay_port:
            raise RuntimeError('stock server did not use the private relay')
        yield proc, addr


@contextlib.contextmanager
def remote_binary(host):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.@-]*', host):
        raise ValueError('expected a trusted SSH hostname')
    remote = run([*SSH, host, 'umask 077; mktemp -d /private/tmp/fibrin.XXXXXXXX']).decode().strip()
    if not re.fullmatch('/private/tmp/fibrin[.][A-Za-z0-9]{8}', remote):
        raise ValueError('unexpected remote temporary path')
    try:
        run([*SSH, host, f'cat > {remote}/fibrin && chmod 700 {remote}/fibrin'], Path(LOCAL).read_bytes())
        yield remote + '/fibrin'
    finally:
        run([*SSH, host, f'rm -f {remote}/fibrin && rmdir {remote}'])


def verify_transfer(proc, path, payload):
    if proc.wait(timeout=20) != 0:
        raise RuntimeError('receiver exited unsuccessfully')
    if (path / 'data').read_bytes() != payload:
        raise RuntimeError('received bytes differ from the payload')


def transfer(server, client, path, remote=None, binary=None, relay_only=False):
    payload = os.urandom(1024 * 1024 + 37)
    options = ['--hybrid'] if server != LOCAL else []
    with listening(server, path, *options, relay_only=relay_only) as (proc, addr):
        info = json.loads(run([client, 'parse', addr]))
        relay = private_port(info)
        if info.get('Hybrid') is not True or len(info.get('PresharedKey', '')) != 36:
            raise RuntimeError('expected hybrid mode and a 128-bit pre-shared key')
        command = [client, *FLAGS, addr]
        if remote:
            # SSH carries only the bootstrap relay. A direct UDP pong
            # requires a path between the two hosts outside that tunnel.
            ssh = [*SSH, '-oExitOnForwardFailure=yes', '-R', f'127.0.0.1:{relay}:127.0.0.1:{relay}', remote]
            probe = [binary, *FLAGS, 'ping', '--until-direct', '--timeout=25s', addr]
            pongs = run([*ssh, shlex.join(probe)], timeout=35).decode().splitlines()
            if not pongs or not pongs[-1].startswith('pong in ') or 'via DERP(' in pongs[-1]:
                raise RuntimeError('direct cross-Mac UDP path not confirmed')
            print('direct cross-Mac UDP path confirmed', flush=True)
            command = [*ssh, shlex.join([binary, *FLAGS, "--until-direct", "--timeout=25s", addr])]
        run(command, payload, timeout=90, relay_only=relay_only)
        verify_transfer(proc, path, payload)
    route = 'relay only' if relay_only else remote or 'local'
    print(f'{Path(server).name} <- {Path(client).name} ({route}), {len(payload)} bytes OK', flush=True)


def mac_services(path, remote, binary):
    """Only the test relay is forwarded. Require direct UDP for each job."""
    payload = os.urandom(256 * 1024 + 111)

    def client(addr, args, data=b''):
        port = private_port(json.loads(run([LOCAL, 'parse', addr])))
        ssh = [*SSH, '-oExitOnForwardFailure=yes', '-R', f'127.0.0.1:{port}:127.0.0.1:{port}', remote]
        cmd = [binary, *FLAGS, '--until-direct', '--timeout=25s', *args]
        return run([*ssh, shlex.join(cmd)], data, timeout=90)

    with listening(LOCAL, path, 'no-auth-ssh', '--', '/bin/cat') as (_, addr):
        if client(addr, ['ssh', addr, 'ignored'], payload) != payload:
            raise RuntimeError('forced command changed the cross-Mac payload')
    with tempfile.TemporaryDirectory() as root:
        (Path(root) / 'payload').write_bytes(payload)
        with listening(LOCAL, path, '--files=' + root + ':ro') as (_, addr):
            if client(addr, ['ls', addr]) != b'payload\n':
                raise RuntimeError('cross-Mac SFTP listing failed')
    print('cross-Mac forced command and read-only SFTP over direct UDP OK', flush=True)


def performance(server, client, path):
    options = ['--hybrid'] if server != LOCAL else []
    with listening(server, path, *options, 'perf') as (_, address):
        for proto in ('tcp', 'udp'):
            flags = ['--udp'] if proto == 'udp' else []
            timeout = '4s' if server != LOCAL or client != LOCAL else '1s'
            result = run([client, *FLAGS, 'perf', '--time=1s', f'--timeout={timeout}',
                          '--json', '--via-derp', *flags, address])
            info = json.loads(result)
            sent = info['clientSent']['bytes']
            received = info['serverReceived']['bytes']
            if sent <= 0 or received <= 0 or (proto == 'tcp' and received != sent):
                raise RuntimeError(f'{proto} throughput counters did not reconcile')
        print(f'{Path(server).name} <- {Path(client).name} TCP and UDP perf OK', flush=True)


def compact_map(path):
    with private_map(path, test_env()) as (url, _):
        relay = url.split('/')[2]
        command = [LOCAL, '--key=new', f'--relay={relay}', 'serve', '--json']
        with background(command, path, 'listen', test_env()) as server:
            line = wait_file(server, path/'listen', 'compact address')
            address = json.loads(line)['listenAddr']
            info = json.loads(run([LOCAL, 'parse', address]))
            if info.get('RegionID') != 1 or 'Region' in info:
                raise RuntimeError('expected a compact address with region ID')
            run([LOCAL, '--key=new', f'--derpmap-url={url}', 'ping', address])
    print('compact address, JSON and private relay map OK', flush=True)


def persisted_keys(path):
    client = path / 'client.private.json'
    server = path / 'server.private.json'
    public = run([LOCAL, 'genkey', '--client', f'--key={client}']).decode().strip()
    advertised = run([LOCAL, 'genkey', f'--key={server}']).decode().strip()
    info = json.loads(run([LOCAL, 'parse', advertised]))
    if not info['Hybrid'] or not public.startswith('nodekey:'):
        raise RuntimeError('invalid saved key metadata')
    if any(k.stat().st_mode & 0o077 for k in (client, server)):
        raise RuntimeError('key files must be private')
    with listening(LOCAL, path, f'--allow={public}', key=server) as (proc, addr):
        expected = json.loads(run([LOCAL, 'parse', addr]))
        for key in ('ServerPublic', 'ServerDiscoPublic', 'PresharedKey'):
            if expected[key] != info[key]:
                raise RuntimeError(f'persisted {key} changed')
        payload = os.urandom(4096)
        run([LOCAL, f'--key={client}', '--derpmap-url=none', addr], payload)
        verify_transfer(proc, path, payload)
    print('saved keys, private permissions and client allowlist OK', flush=True)


def require_refusal(command):
    result = invoke(command, b'x', timeout=8)
    if result.returncode <= 0 or b'ML-KEM-768' not in result.stderr:
        raise RuntimeError('expected explicit non-hybrid refusal')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stock', help='path to an independently installed hybrid-capable Tailcat')
    parser.add_argument('--mac', help='known SSH destination, Apple Silicon')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        compact_map(path)
        persisted_keys(path)
        transfer(LOCAL, LOCAL, path)
        transfer(LOCAL, LOCAL, path, relay_only=True)
        performance(LOCAL, LOCAL, path)
        if args.mac:
            with remote_binary(args.mac) as remote:
                transfer(LOCAL, LOCAL, path, args.mac, remote)
                mac_services(path, args.mac, remote)
        if args.stock:
            if os.path.samefile(args.stock, LOCAL):
                raise ValueError('--stock must identify a separate Tailcat binary')
            transfer(args.stock, LOCAL, path)
            transfer(LOCAL, args.stock, path)
            performance(args.stock, LOCAL, path)
            performance(LOCAL, args.stock, path)
            with listening(args.stock, path) as (_, addr):
                info = json.loads(run([args.stock, 'parse', addr]))
                if info.get('Hybrid', False):
                    raise RuntimeError('stock negative control unexpectedly enabled hybrid mode')
                require_refusal([LOCAL, *FLAGS, addr])
        require_refusal([LOCAL, *FLAGS, 'serve', '--hybrid=false'])
        print('downgrade rejection OK')


if __name__ == '__main__':
    main()
