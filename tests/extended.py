"""Longer checks. Run python3 -E tests/extended.py [--stock /path/to/tailcat]."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from interop import FLAGS, LOCAL, listening, run


def concurrent_sessions(path):
    with listening(LOCAL, path, 'no-auth-ssh', '--', '/bin/cat') as (_, address):
        def exchange(i):
            payload = bytes([i]) + os.urandom(128 * 1024 + i)
            data = run([LOCAL, *FLAGS, 'ssh', address, 'ignored'], payload, timeout=60)
            if data != payload:
                raise RuntimeError('concurrent SSH payload changed')
            return len(data)

        with ThreadPoolExecutor(max_workers=8) as pool:
            count = sum(pool.map(exchange, range(16)))
        print(f'8 clients, 16 SSH sessions, {count} bytes OK', flush=True)


def check_counts(report, sender, receiver, udp):
    sent = report[sender]['bytes']
    received = report[receiver]['bytes']
    if min(sent, received) <= 0 or (not udp and sent != received):
        raise RuntimeError('unreconciled transfer counters')


def parallel_performance(path, server, client):
    flags = [] if server == LOCAL else ['--hybrid']
    with listening(server, path, *flags, 'perf') as (_, address):
        for direction in ('--reverse', '--bidir'):
            for udp in (False, True):
                cmd = [client, *FLAGS, 'perf', '--json', direction, '--via-derp',
                       '--time=1s', '--interval=0', '--timeout=4s', '--parallel=2']
                if udp:
                    cmd.extend(['--udp', '--bitrate=500k'])
                report = json.loads(run([*cmd, address]))
                check_counts(report, 'serverSent', 'clientReceived', udp)
                if direction == '--bidir':
                    check_counts(report, 'clientSent', 'serverReceived', udp)
                proto = 'UDP' if udp else 'TCP'
                print(f'{Path(server).name} <- {Path(client).name} {direction} {proto} 2 streams OK',
                      flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock', help='path to a hybrid-capable Tailcat binary')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp).resolve()
        env = dict(HOME=tmp, SHELL='/bin/sh', PATH='/usr/bin:/bin:/usr/sbin:/sbin',
                   TAILCAT_DERPMAP_URL='none', XDG_CACHE_HOME=tmp)
        with patch.dict(os.environ, env, clear=True):
            concurrent_sessions(path)
            parallel_performance(path, LOCAL, LOCAL)
            if args.stock:
                if os.path.samefile(args.stock, LOCAL):
                    raise RuntimeError('expected a separate reference binary')
                parallel_performance(path, args.stock, LOCAL)
                parallel_performance(path, LOCAL, args.stock)


if __name__ == '__main__':
    main()
