"""Black-box smoke tests for the exact executable being packaged, including Windows."""
from pathlib import Path
import json
import os
import subprocess as sp
import sys
import tempfile
import time


def run(exe, env, *args, data=b'', success=True):
    try:
        result = sp.run([exe, *args], env=env, input=data, capture_output=True, timeout=45)
    except sp.TimeoutExpired:
        raise RuntimeError('client timed out') from None
    if (result.returncode == 0) != success:
        # Never log a command line or arbitrary stderr containing an invitation.
        reason = next((s for s in ('Timeout', 'Invalid', 'Network', 'Closed', 'Handshake', 'Unavailable')
                       if s.encode() in result.stderr), 'unknown')
        raise RuntimeError(f'unexpected exit {result.returncode} ({reason})')
    return result.stdout


def transfer(exe, env, directory, relay):
    env = env.copy()
    if relay:
        env['TS_DEBUG_ALWAYS_USE_DERP'] = '1'
    with (directory/'received').open('wb') as out, (directory/'stderr').open('wb') as err:
        server = sp.Popen([exe, '--key=new', '--derpmap-url=none'],
                          env=env, stdin=sp.DEVNULL, stdout=out, stderr=err)
        try:
            for _ in range(400):
                lines = (directory/'stderr').read_bytes().splitlines()
                if lines and lines[0].startswith(b'tc'):
                    break
                if server.poll() is not None:
                    raise RuntimeError(f'server exited during startup ({server.returncode})')
                time.sleep(.05)
            else:
                raise RuntimeError('receiver did not publish an invitation')
            addr = lines[0].decode('ascii')
            if not json.loads(run(exe, env, 'parse', addr)).get('Hybrid'):
                raise RuntimeError('missing hybrid key exchange')
            print('Hybrid invitation verified', flush=True)
            flags = ['--key=new', '--derpmap-url=none']
            pong = run(exe, env, *flags, 'ping', addr)
            if not pong.startswith(b'pong ') or relay and b'DERP(relay)' not in pong:
                raise RuntimeError('unexpected ping result')
            print('Handshake and ping passed', flush=True)
            data = os.urandom(65573)
            run(exe, env, *flags, addr, data=data)
            if server.wait(timeout=25) or (directory/'received').read_bytes() != data:
                raise RuntimeError('transfer failed or bytes changed')
        finally:
            if server.poll() is None:
                server.kill()
            server.wait()
    print(f'Verified {len(data)} random bytes, relay_only={relay}', flush=True)


def main(exe):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('TAILCAT_', 'TS_DEBUG_'))}
    with tempfile.TemporaryDirectory() as tmp:
        env.update(HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp)
        print(run(exe, env, 'version').decode().strip(), flush=True)
        if not run(exe, env, 'readme').startswith(b'# Fibrin'):
            raise RuntimeError('offline manual unavailable')
        run(exe, env, '--hybrid=false', 'serve', success=False)
        if os.name == 'nt':
            run(exe, env, 'genkey', '--client', '--key=example', success=False)
            run(exe, env, '--key=new', '--derpmap-url=none', 'serve', 'files', success=False)
            invitation = Path(tmp) / 'invitation'
            run(exe, dict(env, TAILCAT_ADDR_FILE=str(invitation)),
                '--key=new', '--derpmap-url=none', success=False)
            if invitation.exists():
                raise RuntimeError('unexpected invitation file')
            print('Windows rejected unsupported file and identity operations', flush=True)
        transfer(exe, env, Path(tmp), False)
        transfer(exe, env, Path(tmp), True)


if __name__ == '__main__':
    main(str(Path(sys.argv[1]).resolve(strict=True)))
