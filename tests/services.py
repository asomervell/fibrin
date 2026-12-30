"""End-to-end SSH, exec and SFTP over disposable hybrid loopback sessions.

The default suite uses Fibrin on both ends. Pass --stock /path/to/tailcat
to additionally exercise each service with the reference client and server.
"""
import argparse
import contextlib
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import tempfile
import termios
import time
from unittest.mock import patch

from interop import (FLAGS, LOCAL, background, invoke, listening, private_port,
                     run, test_env, wait_file)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def refused(cmd, label, payload=b''):
    result = invoke(cmd, payload)
    check(result.returncode > 0 and not result.stdout, f'{label} was not refused cleanly')


@contextlib.contextmanager
def serve(server, home, *options):
    flags = ['--hybrid'] if server != LOCAL else []
    with listening(server, home, *flags, *options) as (_, addr):
        info = json.loads(run([LOCAL, 'parse', addr]))
        check(info.get('Hybrid') is True, 'non-hybrid service address')
        yield addr


def exec_service(home, work):
    key = f'--key={work / "client.private.json"}'
    public = run([LOCAL, 'genkey', '--client', key]).strip()
    script = ('cat; printf "%s\\n%s\\n%s\\n" "$TAILCAT_PEER_KEY" '
              '"$TAILCAT_REMOTE_ADDR" "$TAILCAT_LOCAL_ADDR"')
    with serve(LOCAL, home, 'exec', '--', 'sh', '-c', script) as addr:
        data = os.urandom(65543) + b'\n'
        out = run([LOCAL, key, '--derpmap-url=none', addr, '4321'], data)
        check(out.startswith(data), 'exec stdin/stdout mismatch')
        env = out[len(data):].splitlines()
        check(len(env) == 3 and env[0] == public, 'exec peer key mismatch')
        for endpoint in env[1:]:
            host, _, port = endpoint.decode().rpartition(':')
            check(port.isdecimal() and 0 < int(port) <= 65535, 'invalid exec endpoint port')
            ipaddress.ip_address(host.strip('[]'))
        check(env[2].endswith(b':4321'), 'exec reported the wrong local port')
    print('exec binary stream and authenticated peer environment OK', flush=True)


def terminal(home):
    command = 'stty size; read line; printf "line=%s\\n" "$line"; stty size; exit 16'
    with listening(LOCAL, home, 'no-auth-ssh', '--', '/bin/sh', '-c', command) as (_, addr):
        master, slave = pty.openpty()
        saved = termios.tcgetattr(slave)

        def resize(rows, cols):
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))

        try:
            resize(32, 120)
            cmd = [LOCAL, *FLAGS, 'ssh', addr]
            with subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=test_env()) as p:
                output = b''
                try:
                    deadline = time.monotonic() + 20
                    sent = False
                    while time.monotonic() < deadline:
                        if select.select([master], [], [], .1)[0]:
                            output += os.read(master, 4096)
                        elif p.poll() is not None:
                            break
                        if b'32 120' in output and not sent:
                            resize(41, 143)
                            time.sleep(.45)
                            os.write(master, b'windows\r')
                            sent = True
                    if p.poll() != 16 or b'line=windows' not in output or b'41 143' not in output:
                        raise RuntimeError('SSH terminal or resize failed')
                    if termios.tcgetattr(slave) != saved:
                        raise RuntimeError('SSH client failed to restore terminal state')
                finally:
                    if p.poll() is None:
                        p.kill()
        finally:
            os.close(slave)
            os.close(master)
    print('interactive SSH terminal input, resize, restoration and status OK', flush=True)


def ssh_services(server, client, home, work):
    cmd = [client, *FLAGS, 'ssh']
    with serve(server, home, 'no-auth-ssh') as addr:
        check(run([*cmd, addr, 'echo', 'hello']) == b'hello\n', 'no-auth SSH output mismatch')
        if server == client == LOCAL:
            stream = os.urandom(2 * 1024 * 1024 + 51)
            check(run([*cmd, addr, 'cat'], stream, timeout=60) == stream, 'SSH channel window stalled')
        result = invoke([*cmd, addr, 'echo diagnostic >&2; exit 17'])
        check(result.returncode == 17 and b'diagnostic' in result.stderr and not result.stdout,
              'SSH exit status or stderr lost')

    forced = 'cat; printf "cmd=%s\\n" "$SSH_ORIGINAL_COMMAND"'
    with serve(server, home, 'no-auth-ssh', '--', 'sh', '-c', forced) as addr:
        data = b'stdin to forced command\n'
        out = run([*cmd, addr, 'echo', 'ignored'], data)
        check(out == data + b'cmd=echo ignored\n', 'SSH forced command not honored')
        refused([client, *FLAGS, 'ls', addr], 'SFTP on forced SSH')

    trusted, wrong = work / 'trusted', work / 'wrong'
    for key in (trusted, wrong):
        run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(key)])
    with serve(server, home, f'--ssh-authorized-keys={trusted}.pub', 'ssh') as addr:
        refused([*cmd, '-i', str(wrong), addr, 'echo', 'bad'], 'untrusted SSH key')
        check(run([*cmd, '-i', str(trusted), addr, 'echo', 'authenticated']) == b'authenticated\n',
              'authorized Ed25519 key refused')
        if server == client == LOCAL:
            source = work / 'private.txt'
            source.write_bytes(os.urandom(91))
            cp = [LOCAL, *FLAGS, 'cp', '-i']
            refused([*cp, str(wrong), str(source), addr + ':secret'], 'untrusted SFTP key')
            check(not (home / 'secret').exists(), 'unauthorized SFTP upload changed the server')
            run([*cp, str(trusted), str(source), addr + ':secret'])
            check((home / 'secret').read_bytes() == source.read_bytes(), 'authenticated SFTP home mismatch')
    print(f'{Path(server).name} <- {Path(client).name} SSH and Ed25519 OK', flush=True)


def files(server, client, home, work):
    share = work / 'share'
    sub = share / 'sub'
    sub.mkdir(parents=True)
    (sub / 'inner.txt').write_bytes(b'inner')
    source = work / 'gift.txt'
    data = os.urandom(131084)
    source.write_bytes(data)
    (share / 'hello.txt').write_bytes(b'hi')
    cp = [client, *FLAGS, 'cp']
    ls = [client, *FLAGS, 'ls']
    with serve(server, home, f'--files={share}:ro') as addr:
        check(run([*ls, addr]) == b'hello.txt\nsub/\n', 'directory listing mismatch')
        line = run([*ls, '-l', addr + ':sub'])
        check(line.startswith(b'-rw-') and line.endswith(b' inner.txt\n'), 'long listing mismatch')
        fetch = work / 'fetched'
        run([*cp, addr + ':hello.txt', str(fetch)])
        check(fetch.read_bytes() == b'hi', 'read-only download mismatch')
        refused([*cp, str(source), addr + ':blocked'], 'read-only upload')
        check(not (share / 'blocked').exists(), 'read-only upload created a file')
        refused([client, *FLAGS, 'ssh', addr, 'echo', 'bad'], 'command on files-only server')
        if server == client == LOCAL:
            refused([client, *FLAGS, 'ssh', addr], 'shell on files-only server', b'echo bad\nexit\n')

    with serve(server, home, f'--files={share}:rw') as addr:
        remote = addr + ':uploaded.txt'
        run([*cp, str(source), remote])
        check((share / 'uploaded.txt').read_bytes() == data, 'SFTP upload mismatch')
        dest = work / 'back'
        run([*cp, remote, str(dest)])
        check(dest.read_bytes() == data, 'SFTP download mismatch')
        if server == client == LOCAL:
            matches = work / 'matches'
            matches.mkdir()
            run([*cp, addr + ':*.txt', str(matches)])
            check(sorted(f.name for f in matches.iterdir()) == ['hello.txt', 'uploaded.txt'],
                  'remote wildcard selection changed')
            check((matches / 'uploaded.txt').read_bytes() == data, 'wildcard download changed')
            refused([*cp, addr + ':missing-*.txt', str(matches)], 'missing remote wildcard')
            trees(cp, addr, share, source, work)
            symlinks(cp, addr, share, source, work)
    print(f'{Path(server).name} <- {Path(client).name} files RO/RW, cp and ls OK', flush=True)


def trees(cp, addr, share, source, work):
    folder = work / 'tree'
    (folder / 'nested').mkdir(parents=True)
    (folder / 'empty').mkdir()
    (folder / 'zero').touch()
    (folder / 'nested/gift.txt').write_bytes(source.read_bytes())
    file = folder / 'nested/gift.txt'
    file.chmod(0o640)
    os.utime(file, (1600000030, 1600000030))
    refused([*cp, str(folder), addr + ':tree'], 'non-recursive directory upload')
    run([*cp, '-r', '-p', str(folder), addr + ':'])
    back = work / 'tree-copy'
    run([*cp, '-r', '-p', addr + ':tree', str(back)])
    for root in (share / 'tree', back):
        dest = root / 'nested/gift.txt'
        check(dest.read_bytes() == source.read_bytes(), 'recursive copy payload changed')
        check(dest.stat().st_mode & 0o777 == 0o640 and int(dest.stat().st_mtime) == 1600000030,
              'cp -p lost file mode or modification time')
        check((root / 'empty').is_dir() and (root / 'zero').read_bytes() == b'',
              'empty directory or file missing')
    run([*cp, '-r', addr + ':tree', addr + ':other'])
    check((share / 'other/nested/gift.txt').read_bytes() == source.read_bytes(),
          'same-server copy mismatch')
    refused([*cp, '-r', addr + ':tree', addr + ':tree/inside'], 'copy into own subtree')
    check(not (share / 'tree/inside').exists(), 'self-copy modified the tree')


def symlinks(cp, addr, share, source, work):
    outside = work / 'outside'
    outside.mkdir()
    victim = outside / 'protected'
    victim.write_bytes(b'unchanged')
    (share / 'link').symlink_to(outside, target_is_directory=True)
    (share / 'direct').symlink_to(victim)
    local = work / 'saved'
    local.write_bytes(b'local')
    for path in ('direct', 'link/protected', '../outside/protected'):
        refused([*cp, addr + ':' + path, str(local)], 'read outside served root')
        refused([*cp, str(source), addr + ':' + path], 'write outside served root')
    alias = work / 'alias'
    alias.symlink_to(victim)
    refused([*cp, addr + ':hello.txt', str(alias)], 'download to local symlink')
    check(alias.is_symlink() and local.read_bytes() == b'local' and victim.read_bytes() == b'unchanged',
          'refused copy changed a protected file')


def receive(home, work):
    cp = [LOCAL, *FLAGS, 'cp']
    for nested in (False, True):
        folder = work / ('nested-recv' if nested else 'flat-recv')
        folder.mkdir()
        address = home / 'addr'
        address.unlink(missing_ok=True)
        env = dict(test_env(), HOME=str(home), TAILCAT_ADDR_FILE=str(address))
        flags = ['--accept-dirs'] if nested else []
        with background([LOCAL, *FLAGS, 'recv', *flags, str(folder)], home, 'recv', env) as proc:
            addr = wait_file(proc, address, 'server')
            info = json.loads(run([LOCAL, 'parse', addr]))
            private_port(info)
            check(info.get('Hybrid') is True, 'non-hybrid recv address')
            if nested:
                run([*cp, '-r', str(work / 'tree'), addr + ':'])
                item = folder / 'tree/nested/gift.txt'
            else:
                for _ in range(2):
                    run([*cp, str(work / 'gift.txt'), addr + ':'])
                results = list(folder.glob('gift.*.txt'))
                check(len(results) == 2, 'recv overwrote a file or leaked a requested name')
                item = results[0]
                refused([*cp, '-r', str(work / 'tree'), addr + ':'], 'tree in flat recv')
            check(item.read_bytes() == (work / 'gift.txt').read_bytes(), 'recv payload changed')
            refused([*cp, addr + ':' + str(item.relative_to(folder)), str(work / 'stolen')],
                    'read from write-only recv')
            refused([LOCAL, *FLAGS, 'ls', addr], 'list write-only recv')
            check(not (work / 'stolen').exists(), 'read from recv created a file')
    print('flat and directory recv, write-only policy OK', flush=True)


def suite(server, client):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        home = work / 'server'
        home.mkdir()
        env = dict(HOME=str(work), XDG_CACHE_HOME=str(work), SHELL='/bin/sh',
                   PATH='/usr/bin:/bin:/usr/sbin:/sbin', USER=os.environ.get('USER', 'tester'),
                   LANG='C', SSH_ASKPASS_REQUIRE='never')
        with patch.dict(os.environ, env, clear=True):
            if server == client == LOCAL:
                exec_service(home, work)
                terminal(home)
            ssh_services(server, client, home, work)
            files(server, client, home, work)
            if server == client == LOCAL:
                receive(home, work)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mac', help=argparse.SUPPRESS)  # exercised by interop.py
    parser.add_argument('--stock', type=Path, help='path to a hybrid-capable Tailcat binary')
    args = parser.parse_args()
    if args.stock and args.stock.samefile(LOCAL):
        parser.error('--stock must identify a separate Tailcat executable')
    suite(LOCAL, LOCAL)
    if args.stock:
        stock = str(args.stock.resolve())
        suite(stock, LOCAL)
        suite(LOCAL, stock)


if __name__ == '__main__':
    main()
