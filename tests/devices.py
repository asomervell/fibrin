"""Opt-in two-Mac test through the default public map. SSH only controls the test."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import shlex
import tempfile

import interop


def lan_ip(prefix, interface, version):
    text = interop.run([*prefix, '/sbin/ifconfig', interface]).decode()
    for token in re.findall(r'\binet6? ([^\s%]+)', text):
        addr = ipaddress.ip_address(token)
        if addr.version == version and not (addr.is_link_local or addr.is_loopback):
            return str(addr)
    raise RuntimeError(f'no usable IPv{version} address on {interface}')


def exchange(host, binary, directory, interface, mode):
    ssh = [*interop.SSH, '-oClearAllForwardings=yes', host]
    server = [interop.LOCAL, '--key=new']
    client = [binary, '--key=new']
    addr_file = directory / 'invitation'
    env = interop.test_env(mode == 'relay')
    env.pop('TAILCAT_DERPMAP_URL')
    env.update(HOME=str(directory), XDG_CACHE_HOME=str(directory), TAILCAT_ADDR_FILE=str(addr_file))
    setup = 'unset TS_DEBUG_ALWAYS_USE_DERP TAILCAT_DERPMAP_URL TS_DEBUG_TAILCAT_LOCAL_DERP TAILCAT_ADDR_FILE'
    if mode == 'relay':
        setup += '; export TS_DEBUG_ALWAYS_USE_DERP=1'
    if mode in ('6', '4', 'auto6'):
        local = lan_ip([], interface, int(mode[-1]))
        remote = lan_ip(ssh, interface, int(mode[-1]))
        if mode != 'auto6':
            server.append('--advertise=' + local)
        else:
            server.append('--verbose')
        client.append('--advertise=' + remote)
    with interop.background(server, directory, 'data', env) as proc:
        addr = interop.wait_file(proc, addr_file, 'server', 45)
        if not addr.startswith('tc') or addr_file.stat().st_mode & 0o077:
            raise RuntimeError('expected a private invitation')
        if mode == 'auto6':
            log = (directory / 'data.stderr').read_text()
            candidates = re.findall(r'^Direct candidate \[([^\]]+)\]:[0-9]+$', log, re.M)
            if ipaddress.ip_address(local) not in map(ipaddress.ip_address, candidates):
                raise RuntimeError('automatic receiver missed its LAN IPv6 address')
        # Keep the bearer out of the SSH command, shell history and test logs.
        command = setup + '; IFS= read -r addr || exit 1; exec ' + shlex.join(client)
        invite = addr.encode() + b'\n'
        if mode != 'default':
            direct = '' if mode == 'relay' else ' --until-direct'
            result = interop.run([*ssh, command + ' ping --timeout=20s' + direct + ' "$addr"'], invite, 50)
            via = result.decode().strip().partition(' via ')[2]
            if mode == 'relay':
                if via != 'DERP(relay)':
                    raise RuntimeError('expected a relay route')
            elif ipaddress.ip_address(via.rsplit(':', 1)[0].strip('[]')) != ipaddress.ip_address(local):
                raise RuntimeError('unexpected direct route')
            command += direct
        payload = b'hello\n' if mode == 'default' else os.urandom(65536 + 37)
        interop.run([*ssh, command + ' "$addr"'], invite + payload, 60)
        interop.verify_transfer(proc, directory, payload)
        print(f'{mode} passed, {len(addr)} character invitation, {len(payload)} bytes verified', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--mac', required=True)
    parser.add_argument('--binary', type=Path, default=Path(interop.LOCAL))
    parser.add_argument('--interface', default='en0')
    parser.add_argument('--mode', choices=['default', '6', 'auto6', '4', 'relay'], action='append')
    args = parser.parse_args()
    if not re.fullmatch(r'en[0-9]+', args.interface):
        raise ValueError('expected a Mac network interface')
    interop.LOCAL = str(args.binary.resolve(strict=True))
    with interop.remote_binary(args.mac) as exe:
        for mode in args.mode or ['default', '6', 'auto6', '4', 'relay']:
            with tempfile.TemporaryDirectory() as tmp:
                exchange(args.mac, exe, Path(tmp), args.interface, mode)
