"""Optional OpenSSH agent interoperability test using only disposable keys."""
import argparse
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from interop import FLAGS, LOCAL, background, run, test_env
from services import check, refused, serve


def agent_login(server, home, work):
    sock = work / 'agent.sock'
    with background(['ssh-agent', '-D', '-a', str(sock)], work, 'agent', test_env()) as proc:
        for _ in range(200):
            if sock.is_socket() or proc.poll() is not None:
                break
            time.sleep(.025)
        check(sock.is_socket() and proc.poll() is None, 'disposable agent did not start')
        with patch.dict(os.environ, SSH_AUTH_SOCK=str(sock)):
            keys = []
            for i, (kind, size) in enumerate([('ed25519', 256), ('ecdsa', 256), ('ecdsa', 384),
                                              ('rsa', 3072), ('ed25519', 256)]):
                key = work / f'key{i}'
                run(['ssh-keygen', '-q', '-N', '', '-t', kind, '-b', str(size), '-f', str(key)])
                run(['ssh-add', '-q', str(key)])
                keys.append(key)
            for i, key in enumerate(keys):
                with serve(server, home, f'--ssh-authorized-keys={key}.pub', 'ssh') as addr:
                    cmd = [LOCAL, *FLAGS, 'ssh']
                    if i == 4:
                        refused([*cmd, addr, 'echo', 'bad'], 'fifth automatic key')
                    else:
                        check(run([*cmd, addr, 'echo', 'agent']) == b'agent\n',
                              f'agent login with key {i} failed')
                    if i == 0:
                        refused([*cmd, '-i', str(keys[1]), addr, 'echo', 'bad'],
                                'automatic login despite explicit identity')
            run(['ssh-add', '-D'])
            with serve(server, home, f'--ssh-authorized-keys={keys[0]}.pub', 'ssh') as addr:
                refused([LOCAL, *FLAGS, 'ssh', addr, 'echo', 'bad'], 'empty agent')
    print(f'{Path(server).name} OpenSSH agent signatures, identity limit and -i isolation OK')


def defaults(server, home, work):
    ssh = work / '.ssh'
    ssh.mkdir(mode=0o700)
    for i, name in enumerate(['id_ed25519', 'id_ecdsa']):
        key = work / f'key{i}'
        key.rename(ssh / name)
        with serve(server, home, f'--ssh-authorized-keys={key}.pub', 'ssh') as addr:
            check(run([LOCAL, *FLAGS, 'ssh', addr, 'echo', 'default']) == b'default\n',
                  f'default {name} authentication failed')
    print(f'{Path(server).name} default Ed25519 and ECDSA identities OK')


def suite(server):
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        work = Path(tmp).resolve()
        home = work / 'server'
        home.mkdir()
        env = dict(HOME=str(work), XDG_CACHE_HOME=str(work), SHELL='/bin/sh',
                   PATH='/usr/bin:/bin:/usr/sbin:/sbin', USER=os.environ.get('USER', 'tester'),
                   LANG='C', SSH_ASKPASS_REQUIRE='never')
        with patch.dict(os.environ, env, clear=True):
            agent_login(server, home, work)
            defaults(server, home, work)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mac", help=argparse.SUPPRESS)
    parser.add_argument('--stock', type=Path, help='also exercise a stock hybrid Tailcat server')
    args = parser.parse_args()
    suite(LOCAL)
    if args.stock:
        suite(str(args.stock.resolve()))
