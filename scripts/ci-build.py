"""Build on a native GitHub runner using the compiler archive pinned in the workflow."""
import hashlib
import os
from pathlib import Path
import platform
import subprocess as sp
import sys
import zipfile


def run(*args):
    sp.run(args, check=True)


def main(target, expected):
    arch = platform.machine().lower()
    if arch not in ('arm64', 'aarch64', 'amd64', 'x86_64'):
        raise RuntimeError('unexpected CPU')
    cpu = 'arm64' if arch in ('arm64', 'aarch64') else 'x86_64'
    host = {'darwin': 'macos', 'linux': 'linux', 'win32': 'windows'}[sys.platform]
    if target != f'{host}-{cpu}':
        raise RuntimeError('runner does not match target')
    windows = host == 'windows'
    ext = 'zip' if windows else 'tar.gz'
    tools = Path(os.environ['RUNNER_TEMP']) / 'blood'
    tools.mkdir()
    filename = f'blood-0.0.30-{target}.{ext}'
    archive = tools / filename
    url = f'https://github.com/anomalyco/blood/releases/download/v0.0.30/{filename}'
    run('curl', '-fsSL', '--retry', '3', '-o', archive, url)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise RuntimeError('compiler checksum mismatch')
    if windows:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tools)
        compiler = tools / 'bin/blood.exe'
    else:
        run('tar', '-xzf', archive, '-C', tools)
        compiler = tools / 'blood'
    with open(os.environ['GITHUB_ENV'], 'a', encoding='utf-8') as out:
        print(f'BLOOD={compiler}', file=out)
    run(compiler, '-V')
    run(compiler, 'pkg', 'fetch')
    run('git', 'diff', '--exit-code', '--', 'package.lock')
    run(compiler, '--frozen', 'check')
    run(compiler, '--frozen', 'lint')
    Path('build').mkdir(exist_ok=True)
    binary = 'build/fibrin.exe' if windows else 'build/fibrin'
    run(compiler, '--frozen', 'build', 'fibrin.main', '-o', binary)


if __name__ == '__main__':
    main(*sys.argv[1:])
