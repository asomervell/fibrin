"""Loopback-only tests for explicit exit routing and dynamic SOCKS5."""
import argparse
import contextlib
import json
import os
import re
import socket
import sys
import time
import tempfile
import threading
from pathlib import Path

from interop import LOCAL, FLAGS, background, invoke, listening, private_map, test_env, wait_file


def echo_tcp(listener):
    while True:
        try:
            client, _ = listener.accept()
            with client:
                while data := client.recv(65536):
                    client.sendall(data)
        except OSError:
            return


def echo_udp(sock):
    while True:
        try:
            data, peer = sock.recvfrom(65536)
            sock.sendto(data, peer)
        except OSError:
            return


@contextlib.contextmanager
def echo(addr='127.0.0.1'):
    family = socket.AF_INET if addr == '127.0.0.1' else socket.AF_INET6
    with socket.socket(family) as tcp, socket.socket(family, socket.SOCK_DGRAM) as udp:
        tcp.bind((addr, 0))
        tcp.listen()
        udp.bind((addr, 0))
        threading.Thread(target=echo_tcp, args=(tcp,), daemon=True).start()
        threading.Thread(target=echo_udp, args=(udp,), daemon=True).start()
        yield tcp.getsockname()[1], udp.getsockname()[1]


def echo_stream(stream):
    payload = os.urandom(32769)
    stream.sendall(payload)
    stream.shutdown(socket.SHUT_WR)
    if stream.makefile('rb').read() != payload:
        raise RuntimeError('TCP echo payload changed')


def socks_open(port, request):
    stream = socket.create_connection(('127.0.0.1', port), timeout=20)
    try:
        stream.sendall(bytes([5, 1, 0]))
        with stream.makefile('rb') as f:
            if f.read(2) != bytes([5, 0]):
                raise RuntimeError('SOCKS negotiation failed')
            stream.sendall(request)
            header = f.read(4)
            if header[:3] != bytes([5, 0, 0]):
                raise RuntimeError('SOCKS status ' + str(header[:3]))
            bound = f.read(6 if header[3] == 1 else 18)
            return stream, int.from_bytes(bound[-2:], 'big')
    except BaseException:
        stream.close()
        raise


def socks_tcp(port, dst, target):
    stream, _ = socks_open(port, bytes([5, 1, 0]) + dst + target.to_bytes(2, 'big'))
    with stream:
        echo_stream(stream)


def socks_udp(port, dst, target):
    control, relay = socks_open(port, bytes([5, 3, 0, 1, 0, 0, 0, 0, 0, 0]))
    with control, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        udp.settimeout(10)
        for n in (14, 1232, 0):
            packet = bytes(3) + dst + target.to_bytes(2, 'big') + os.urandom(n)
            udp.sendto(packet, ('127.0.0.1', relay))
            if udp.recvfrom(1500)[0] != packet:
                raise RuntimeError('UDP echo payload changed')


def bound_port(path, proc, label, client):
    if client == LOCAL:
        line = wait_file(proc, path / label, label)
        pattern = r'(?:socks5h://)?127\.0\.0\.1:(\d+)'
        result = re.fullmatch(pattern, line)
        if result:
            return int(result[1])
        raise RuntimeError('expected a loopback bind')
    # The reference logs binds to stderr, together with unrelated messages.
    end = time.monotonic() + 25
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError('reference process exited during startup')
        text = (path / (label + '.stderr')).read_text()
        result = re.search(r'(?:forwarding |socks5h://)127\.0\.0\.1:(\d+)', text)
        if result:
            return int(result[1])
        time.sleep(.05)
    raise RuntimeError('reference process never announced a loopback bind')


def exercise_exit(path, server=LOCAL, client=LOCAL):
    opts = ['--hybrid'] if server != LOCAL else []
    with listening(server, path, *opts, 'exit-node') as (_, addr), echo() as (tcp, udp):
        cmd = [client, *FLAGS, 'forward', addr, f'0:127.0.0.1:{tcp}']
        with background(cmd, path, 'forward', test_env()) as proc:
            port = bound_port(path, proc, 'forward', client)
            with socket.create_connection(('127.0.0.1', port), timeout=20) as stream:
                echo_stream(stream)
            print('exit TCP forward OK', flush=True)
        with background([client, *FLAGS, 'socks', addr], path, 'socks', test_env()) as proc:
            port = bound_port(path, proc, 'socks', client)
            v4 = bytes([1, 127, 0, 0, 1])
            socks_tcp(port, v4, tcp)
            socks_tcp(port, bytes([3, 9]) + b'localhost', tcp)
            print('exit SOCKS IPv4 TCP and local DNS OK', flush=True)
            socks_udp(port, v4, udp)
            print('exit SOCKS IPv4 UDP OK', flush=True)
            # The reference also rejects ::1 when used at both ends.
            if server != LOCAL or client != LOCAL:
                return
            with echo('::1') as (tcp6, udp6):
                v6 = bytes([4]) + socket.inet_pton(socket.AF_INET6, '::1')
                socks_tcp(port, v6, tcp6)
                socks_udp(port, v6, udp6)
                print('exit SOCKS IPv6 TCP and UDP OK', flush=True)


def dynamic(path):
    # Both addresses share one private relay and the same client identity.
    env = test_env(relay_only=True)
    with private_map(path, env) as (url, _), contextlib.ExitStack() as stack:
        flags = ['--key=new', '--derpmap-url=' + url]
        servers = []
        for name in ('first', 'second'):
            tcp, udp = stack.enter_context(echo())
            serve = [LOCAL, *flags, 'serve', '--json', f'{tcp},{udp}']
            server = stack.enter_context(background(serve, path, name, env))
            line = wait_file(server, path / name, 'compact address')
            address = json.loads(line)['listenAddr'].encode()
            servers.append((bytes([3, len(address)]) + address, tcp, udp))
        proc = stack.enter_context(background([LOCAL, *flags, 'socks'], path, 'socks', env))
        port = bound_port(path, proc, 'socks', LOCAL)
        with socket.create_connection(('127.0.0.1', port), timeout=5) as stream:
            stream.sendall(bytes([5, 1, 0, 5, 1, 0, 1, 127, 0, 0, 1, 0, 80]))
            if stream.makefile('rb').read(4) != bytes([5, 0, 5, 2]):
                raise RuntimeError('SOCKS accepted an IP without a default server')
        for dst, tcp, _ in servers:
            socks_tcp(port, dst, tcp)
        for dst, _, udp in servers:
            socks_udp(port, dst, udp)
        print('dynamic SOCKS hybrid TCP and UDP through two servers OK', flush=True)


def child_probe(target):
    value = os.environ.get('all_proxy', '')
    match = re.fullmatch(r'socks5h://127\.0\.0\.1:(\d+)', value)
    if not match:
        raise RuntimeError('missing all_proxy')
    socks_tcp(int(match[1]), bytes([1, 127, 0, 0, 1]), target)
    sys.stdout.buffer.write(sys.stdin.buffer.read())
    sys.exit(19)


def exercise_child(path):
    with listening(LOCAL, path, 'exit-node') as (_, addr), echo() as (tcp, _):
        cmd = [LOCAL, *FLAGS, 'socks', addr, sys.executable, str(Path(__file__).resolve()), '--child', str(tcp)]
        result = invoke(cmd, b'child output')
        if result.stdout != b'child output' or result.returncode != 19:
            raise RuntimeError('SOCKS child did not preserve streams or exit status')
        print('SOCKS child proxy, stdio and exit status OK', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mac', help=argparse.SUPPRESS)  # exercised by interop.py
    parser.add_argument('--stock', help='optional path to the reference Tailcat executable')
    parser.add_argument('--child', type=int, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.child:
        child_probe(options.child)
    with tempfile.TemporaryDirectory() as td:
        path = Path(td)
        exercise_exit(path)
        dynamic(path)
        exercise_child(path)
        if options.stock:
            if os.path.samefile(options.stock, LOCAL):
                raise RuntimeError('reference must be a distinct executable')
            exercise_exit(path, server=options.stock)
            exercise_exit(path, client=options.stock)


if __name__ == '__main__':
    main()
