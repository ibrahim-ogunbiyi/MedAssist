"""Local blue-green deployment: build, check, switch, verify or recover."""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
ROUTE = ROOT / 'nginx/route/active.conf'
URL = 'http://127.0.0.1:8080/health'
SLOT_CHECK = (
    'import json, urllib.request; '
    'r=urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3); '
    'print(json.dumps(json.load(r)))'
)


def run(*args, capture=False, check=True):
    return subprocess.run(args, cwd=ROOT, text=True, check=check,
                          capture_output=capture)


def compose(*args, **kwargs):
    return run('docker', 'compose', *args, **kwargs)


def active_slot():
    match = re.fullmatch(r'set \$backend (blue|green):8000;\s*', ROUTE.read_text())
    if not match:
        raise RuntimeError('Invalid active route configuration')
    return match.group(1)


def other(slot):
    return 'green' if slot == 'blue' else 'blue'


def write_route(slot):
    # The entire route directory is mounted, so atomic replacement is visible.
    temp = ROUTE.with_suffix('.tmp')
    temp.write_text(f'set $backend {slot}:8000;\n')
    temp.replace(ROUTE)


def switch(slot):
    previous = active_slot()
    write_route(slot)
    try:
        compose('exec', '-T', 'nginx', 'nginx', '-t')
        compose('exec', '-T', 'nginx', 'nginx', '-s', 'reload')
    except subprocess.CalledProcessError:
        write_route(previous)
        compose('exec', '-T', 'nginx', 'nginx', '-s', 'reload', check=False)
        raise


def build(slot, version, broken=False):
    tag = f'medassist:{version}' + ('-broken' if broken else '')
    run('docker', 'build', '-t', tag, '--build-arg', f'APP_VERSION={version}',
        '--build-arg', f'BROKEN_RELEASE={str(broken).lower()}', '.')
    run('docker', 'tag', tag, f'medassist:{slot}')
    compose('up', '-d', '--no-deps', '--force-recreate', slot)


def wait_slot(slot, expected=None, attempts=12):
    for _ in range(attempts):
        result = compose('exec', '-T', slot, 'python', '-c', SLOT_CHECK,
                         capture=True, check=False)
        if result.returncode == 0:
            try:
                info = json.loads(result.stdout)
                if info['status'] == 'healthy' and (expected is None or info['version'] == expected):
                    return info
            except (ValueError, KeyError):
                pass
        time.sleep(1)
    return None


def wait_public(expected=None, attempts=12):
    for _ in range(attempts):
        try:
            with urlopen(URL, timeout=3) as response:
                info = json.load(response)
            if info['status'] == 'healthy' and (expected is None or info['version'] == expected):
                return info
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    return None


def init():
    if compose('ps', '--status', 'running', '--services', capture=True).stdout.strip():
        raise RuntimeError('Already running. Use docker compose down before init.')
    write_route('blue')
    build('blue', '1.0.0')
    compose('up', '-d', 'nginx')
    if not wait_public('1.0.0'):
        raise RuntimeError('Initial application failed health checks')
    print('READY: v1.0.0 at http://localhost:8080')
    return 0


def deploy(version, broken=False, fail_after_switch=False):
    current = active_slot()
    previous = wait_public(attempts=3)
    if not previous:
        raise RuntimeError('No healthy active application. Run init or investigate first.')
    if version == previous['version']:
        raise RuntimeError('Use a different version for a new release.')
    candidate = other(current)
    print(f'Active: {current} v{previous["version"]}. Preparing {candidate} v{version}.', flush=True)
    build(candidate, version, broken)
    if not wait_slot(candidate, version, attempts=6 if broken else 12):
        compose('stop', candidate)
        if not wait_public(previous['version']):
            raise RuntimeError('Candidate rejected, but active service verification failed.')
        print(f'REJECTED: v{version} failed its health check. v{previous["version"]} still serving.')
        return 1
    print('Candidate healthy. Switching Nginx traffic.', flush=True)
    switch(candidate)
    try:
        if fail_after_switch:
            if not wait_public(version):
                raise RuntimeError('New release did not become reachable.')
            print('Simulating a failure after promotion.', flush=True)
            compose('exec', '-T', candidate, 'python', '-c',
                    'from pathlib import Path; Path("/tmp/medassist-failed").touch()')
        # Short observation period for the demo, not ongoing monitoring.
        for _ in range(3):
            if not wait_public(version, attempts=3):
                raise RuntimeError('Post-switch health check failed')
            time.sleep(1)
    except (RuntimeError, subprocess.CalledProcessError, KeyboardInterrupt) as exc:
        print(f'{exc}; restoring {current}.', flush=True)
        switch(current)
        if not wait_public(previous['version']):
            raise RuntimeError('Rollback could not be verified; investigate immediately.')
        compose('stop', candidate)
        print(f'ROLLED BACK: v{previous["version"]} restored at the same URL.')
        return 1
    print(f'DEPLOYED: v{version} is active. Previous slot retained for rollback.')
    return 0


def rollback():
    current = active_slot()
    previous = other(current)
    info = wait_slot(previous, attempts=3)
    if not info:
        raise RuntimeError('No healthy standby slot available.')
    switch(previous)
    if not wait_public(info['version']):
        switch(current)
        raise RuntimeError('Rollback verification failed; restored original route.')
    print(f'ROLLED BACK: v{info["version"]} is active.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init')
    update = commands.add_parser('deploy')
    update.add_argument('version')
    failure = update.add_mutually_exclusive_group()
    failure.add_argument('--broken', action='store_true', help='Fail before traffic switches')
    failure.add_argument('--fail-after-switch', action='store_true', help='Fail after promotion')
    commands.add_parser('rollback')
    args = parser.parse_args()
    try:
        if args.command == 'init':
            return init()
        if args.command == 'rollback':
            return rollback()
        if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', args.version):
            parser.error('Version must be in X.Y.Z format')
        return deploy(args.version, args.broken, args.fail_after_switch)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
