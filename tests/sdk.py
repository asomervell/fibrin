"""Exercise a separate Blood consumer and local proxies against real echo sockets."""
import os
import socket
import time
import tempfile
import threading
from pathlib import Path
from interop import LOCAL, ROOT, FLAGS, background, invoke, listening, run, test_env, wait_file


def echo_tcp(listener):
    while True:
        try:
            client, _ = listener.accept()
        except OSError:
            return
        with client:
            while data := client.recv(65536):
                client.sendall(data)


def echo_udp(sock):
    while True:
        try:
            data, peer = sock.recvfrom(65536)
            sock.sendto(data, peer)
        except OSError:
            return


def exercise_forward(address, path):
    with background([LOCAL, *FLAGS, 'forward', address, '0:8181'], path, 'forward', test_env()) as process:
        bound = wait_file(process, path/'forward', 'forward')
        host, port = bound.rsplit(':', 1)
        assert host == '127.0.0.1'
        for size in (2049, 130000):
            with socket.create_connection((host, int(port)), timeout=10) as stream:
                payload = os.urandom(size)
                stream.sendall(payload)
                stream.shutdown(socket.SHUT_WR)
                answer = stream.makefile('rb').read()
                if answer != payload:
                    raise RuntimeError('forwarded stream changed')
    print('forwarded TCP flows and half-close OK', flush=True)


def exercise_socks(address, path):
    with background([LOCAL, *FLAGS, 'socks', address], path, 'socks', test_env()) as proc:
        url = wait_file(proc, path/'socks', 'SOCKS')
        if not url.startswith('socks5h://127.0.0.1:'):
            raise RuntimeError('unexpected SOCKS bind')
        with socket.create_connection(('127.0.0.1', int(url.rsplit(':', 1)[1])), timeout=10) as conn:
            reader = conn.makefile('rb')
            conn.sendall(bytes([5, 1, 0]))
            if reader.read(2) != bytes([5, 0]):
                raise RuntimeError('SOCKS negotiation failed')
            hostname = b'server.tailcat'
            conn.sendall(bytes([5, 1, 0, 3, len(hostname)]) + hostname + (8181).to_bytes(2, 'big'))
            if reader.read(4) != bytes([5, 0, 0, 4]) or len(reader.read(18)) != 18:
                raise RuntimeError('SOCKS connection failed')
            conn.sendall(b'socks echo')
            conn.shutdown(socket.SHUT_WR)
            if reader.read() != b'socks echo':
                raise RuntimeError('SOCKS payload changed')
    print('SOCKS5 echo OK', flush=True)


def exercise_unix(path):
    with socket.socket(socket.AF_UNIX) as listener:
        target = str(path / 'echo.sock')
        listener.bind(target)
        listener.listen(4)
        threading.Thread(target=echo_tcp, args=(listener,), daemon=True).start()
        with listening(LOCAL, path, target) as (_, address):
            if run([LOCAL, *FLAGS, address, '8123'], b'unix echo') != b'unix echo':
                raise RuntimeError('Unix socket echo failed')
    print('Unix socket catch-all OK', flush=True)



def rotation(path):
    """Keep one forwarded TCP stream open past the old key's 180 s lifetime."""
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        threading.Thread(target=echo_tcp, args=(listener,), daemon=True).start()
        mapping = f'8080:127.0.0.1:{listener.getsockname()[1]}'
        with listening(LOCAL, path, mapping) as (_, address):
            command = [LOCAL, *FLAGS, 'forward', address, '0:8080']
            with background(command, path, 'rotation', test_env()) as proc:
                bound = wait_file(proc, path / 'rotation', 'rotation')
                host, port = bound.rsplit(':', 1)
                with socket.create_connection((host, int(port)), timeout=10) as conn:
                    stream = conn.makefile('rb')
                    start = time.monotonic()
                    for elapsed in (0, 30, 60, 90, 119, 121, 130, 181):
                        time.sleep(max(0, start + elapsed - time.monotonic()))
                        payload = os.urandom(15000)
                        conn.sendall(payload)
                        if stream.read(len(payload)) != payload:
                            raise RuntimeError('payload changed during rekey')
                    conn.shutdown(socket.SHUT_WR)
                    if stream.read():
                        raise RuntimeError('extra data after rekey')
    print('live TCP across key rotation and expiry OK', flush=True)

with tempfile.TemporaryDirectory() as tmp, socket.socket() as tcp, socket.socket(type=socket.SOCK_DGRAM) as udp:
    path = Path(tmp)
    tcp.bind(('127.0.0.1', 0))
    udp.bind(tcp.getsockname())
    tcp.listen(8)
    for fn, sock in ((echo_tcp, tcp), (echo_udp, udp)):
        threading.Thread(target=fn, args=(sock,), daemon=True).start()
    with listening(LOCAL, path, f'8181:127.0.0.1:{tcp.getsockname()[1]}') as (_, addr):
        run([str(ROOT/'build/roundtrip'), addr], timeout=30)
        print('SDK TCP and UDP echo OK', flush=True)
        exercise_forward(addr, path)
        exercise_socks(addr, path)
    exercise_unix(path)
    with listening(LOCAL, path, '--allow=none') as (_, addr):
        result = invoke([LOCAL, *FLAGS, 'ping', '--timeout=1s', addr], timeout=5)
        if result.returncode == 0 or b'Timeout' not in result.stderr:
            raise RuntimeError('denied identity did not time out')
        print('unknown client refused', flush=True)
    if os.environ.get('FIBRIN_TEST_ROTATION') == '1':
        rotation(path)
