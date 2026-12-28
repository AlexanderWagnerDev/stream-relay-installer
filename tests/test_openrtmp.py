"""Exercise installer prompts and nginx migration without touching the host."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'install.sh'
TOKEN = 'a' * 64
SLS_KEY = 'ak_' + 'C' * 52
MOCK = r'''#!/usr/bin/env python3
import json, os, sys
SLS_KEY = 'ak_' + 'C' * 52
a = sys.argv[1:]
with open(os.environ['CALLS'], 'a') as f:
    f.write(json.dumps(a) + '\n')
if (a[:4] == ['run', '-d', '--name', 'slspanel'] or a[:3] == ['create', '--name', 'slspanel-update']) and '-e' in a:
    # Verify the secret reaches Docker via the client environment, not argv.
    with open(os.environ['CALLS'] + '.password', 'a') as f:
        f.write(os.environ.get('PASSWORD', '<unset>') + '\n')
names_file = os.environ['CALLS'] + '.names'
if not os.path.exists(names_file):
    with open(names_file, 'w') as f:
        f.write(os.environ.get('MOCK_CONTAINERS', 'rtmp-server\nrtmppanel'))
with open(names_file) as f:
    names = f.read().splitlines()
if a[:2] == ['create', '--name']: names.append(a[2])
elif a[0] == 'rename': names[names.index(a[1])] = a[2]
elif a[0] == 'rm': names = [n for n in names if n not in a]
with open(names_file, 'w') as f:
    f.write('\n'.join(names))
if a[:2] == ['run', '--rm']:
    with open(os.environ['CALLS'] + '.check_key', 'a') as f:
        f.write((os.environ.get('SLS_ADMIN_KEY', '') if 'SLS_ADMIN_KEY' in a else '<unset>') + '\n')
    if os.environ.get('FAIL_SLS_CHECK'):
        sys.exit(78)
    if os.environ.get('MOCK_CONFIG_CHANGES'):
        with open(os.environ['CALLS']) as f:
            print(sum('--print-config' in l for l in f))
if a[0] == 'start' and os.environ.get('FAIL_START'):
    # Only the new container fails; the previous one has no leftover name then.
    if a[1] + '-previous' in names:
        sys.exit(1)
if a[:2] == ['network', 'connect'] and os.environ.get('FAIL_NETWORK_CONNECT'):
    sys.exit(1)
if (a[:2] == ['run', '-d'] and 'srtla-server' in a) or a[:3] == ['create', '--name', 'srtla-server-update']:
    with open(os.environ['CALLS'] + '.sls_admin_key', 'a') as f:
        f.write(os.environ.get('SLS_ADMIN_KEY', '<unset>') + '\n')
if a[0] == 'logs' and a[1] == 'srtla-server':
    if os.environ.get('MOCK_LEGACY_SLS_LOG'):
        print('Generated default admin API key: ' + 'c' * 64)
    else:
        # sls-srtla prints the key once on stderr.
        print('sls-srtla: generated admin API key: ' + SLS_KEY, file=sys.stderr)
        print('sls-srtla: store it now; it is not shown again', file=sys.stderr)
elif a[0] == 'logs':
    print('Generated API token (stored in database /data/server.db):\n' + 'a' * 64)
elif a[0] == 'inspect':
    fmt = a[-1]
    if 'PortBindings' in fmt: print('8090:80/tcp 1935:1935/tcp')
    elif 'RestartPolicy' in fmt: print('unless-stopped')
    elif 'State.Running' in fmt: print('true')
    elif 'State.Status' in fmt: print(os.environ.get('MOCK_STATUS', 'running'))
    elif fmt == '{{.Image}}': print('sha256:checked')
    elif 'Health.Status' in fmt: print('healthy')
    elif 'NetworkSettings.Networks' in fmt: print(os.environ.get('MOCK_NETWORKS', 'bridge'))
    elif '.Mounts' in fmt and os.environ.get('FAIL_MOUNTS'): sys.exit(1)
    elif '.Mounts' in fmt: print(os.environ.get('MOCK_MOUNTS', ''))
    elif 'Config.Env' in fmt: print(os.environ.get('MOCK_CONTAINER_ENV', ''))
elif a[0] == 'ps':
    print('\n'.join(names))
'''


class OpenRTMPTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        bindir = self.root / 'bin'
        bindir.mkdir()
        for name, code in {'docker': MOCK, 'sleep': '#!/bin/sh\nexit 0\n',
                           'sudo': '#!/bin/sh\n[ "$1" = test ] && [ -n "$MOCK_NO_SLS_DB" ] && exit 1\nexit 0\n', 'curl': '#!/bin/sh\necho 192.0.2.10\n'}.items():
            p = bindir / name
            p.write_text(code)
            p.chmod(0o755)
        self.env = dict(os.environ, PATH=str(bindir) + ':' + os.environ['PATH'],
                        CALLS=str(self.root / 'calls'))

    def run_script(self, answers, script=None):
        result = subprocess.run(['bash', str(script or SCRIPT)],
                                input='\n'.join(answers) + '\n', text=True,
                                cwd=self.root, env=self.env, capture_output=True,
                                timeout=15)
        self.last_result = result
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return [json.loads(s) for s in (self.root / 'calls').read_text().splitlines()]

    def test_install_variants(self):
        for lang, login, labels, custom in itertools.product(['1', '2'], [False, True], [False, True], [False, True]):
            with self.subTest(lang=lang, login=login, labels=labels, custom=custom):
                answers = [lang, '1', 'n', 'n', 'n', 'n' if custom else 'y']
                if custom:
                    answers += ['4100', '4101', '5100', '8889', '8190', '2935', '8100', '8101']
                answers += ['n', 'y' if labels else 'n']
                if labels:
                    answers += ['y']
                answers += ['y', 'n', 'n', 'y', 'y' if login else 'n']
                if login:
                    answers += ['admin', 'test-password']
                calls = self.run_script(answers)
                server = next(a for a in reversed(calls) if a[:4] == ['run', '-d', '--name', 'rtmp-server'])
                panel = next(a for a in reversed(calls) if a[:4] == ['run', '-d', '--name', 'rtmppanel'])
                self.assertIn('8190:8080/tcp' if custom else '8090:8080/tcp', server)
                self.assertIn('rtmp-server-data:/data', server)
                self.assertIn('rtmppanel-data:/data', panel)
                self.assertIn('8101:8000/tcp' if custom else '8001:8000/tcp', panel)
                self.assertIn('LRTMP2_API_TOKEN=' + TOKEN, panel)
                self.assertIn('LRTMP2_API_URL=http://rtmp-server:8080', panel)
                self.assertIn('LRTMP2_STATS_URL=http://192.0.2.10:' + ('8190' if custom else '8090'), panel)
                self.assertEqual(panel[panel.index('--network') + 1], 'openrtmp')
                self.assertEqual(server[server.index('--network') + 1], 'openrtmp')
                self.assertIn('GUNICORN_WORKERS=1', panel)
                self.assertIn('ALLOW_INSECURE_NO_LOGIN=' + ('0' if login else '1'), panel)
                self.assertIn('REQUIRE_LOGIN=' + str(login), panel)
                self.assertIn('SESSION_COOKIE_SECURE=False', panel)
                self.assertEqual(panel[-1], 'alexanderwagnerdev/rtmppanel:latest')
                self.assertEqual((self.root / '.rtmp_api_token').stat().st_mode & 0o777, 0o600)
                secret = (self.root / '.rtmppanel_secret').read_text().strip()
                self.assertEqual(len(secret), 64)
                self.assertIn('SECRET_KEY=' + secret, panel)

    def test_rtmppanel_rejects_short_password_then_accepts_long_value(self):
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'y', 'n', 'n', 'y', 'y', 'admin', 'short-pass1', 'test-password'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'rtmppanel'])
        self.assertIn('PASSWORD=test-password', panel)
        self.assertIn('at least 12 characters', self.last_result.stderr)

    def test_rtmppanel_update_sets_cookie_mode_only_when_unconfigured(self):
        """Repair HTTP logins on update without weakening HTTPS setups."""
        cases = {
            '': ['SESSION_COOKIE_SECURE=False'],
            'SESSION_COOKIE_SECURE=': ['SESSION_COOKIE_SECURE=', 'SESSION_COOKIE_SECURE=False'],
            'TRUSTED_PROXY_COUNT=0': ['SESSION_COOKIE_SECURE=False'],
            'SESSION_COOKIE_SECURE=True': ['SESSION_COOKIE_SECURE=True'],
            'PANEL_PUBLIC_URL=https://panel.example.com': [],
            'TRUSTED_PROXY_COUNT=1': [],
        }
        for existing, expected in cases.items():
            with self.subTest(existing=existing):
                (self.root / 'calls').unlink(missing_ok=True)
                self.env['MOCK_CONTAINER_ENV'] = 'REQUIRE_LOGIN=True\n' + existing
                calls = self.run_script([], self.helper_script(
                    'recreate_container rtmppanel image fallback'))
                panel = next(a for a in calls if a[:3] == ['create', '--name', 'rtmppanel-update'])
                self.assertEqual([a for a in panel if a.startswith('SESSION_COOKIE_SECURE')], expected)

    def test_legacy_update_preserves_host_port_and_adds_database(self):
        functions = SCRIPT.read_text().split('echo "Wähle Sprache / Choose language:"')[0]
        script = self.root / 'update.sh'
        script.write_text(functions + '\nlang=en\nrecreate_container rtmp-server alexanderwagnerdev/rtmp-server:latest ghcr.io/alexanderwagnerdev/rtmp-server:latest\n')
        calls = self.run_script([], script)
        run = next(a for a in calls if a[0] == 'create')
        self.assertIn('8090:8080/tcp', run)
        self.assertNotIn('8090:80/tcp', run)
        self.assertIn('rtmp-server-data:/data', run)
        self.assertEqual(run[run.index('--network') + 1], 'openrtmp')
        self.assertIn(['network', 'connect', 'bridge', 'rtmp-server-update'], calls)
        self.assertLess(next(i for i, a in enumerate(calls) if a[0] == 'pull'),
                        next(i for i, a in enumerate(calls) if a[0] == 'stop'))

    def test_sls_panel_uses_documented_login_variables(self):
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'slspanel'])
        self.assertIn('USERNAME=admin', panel)
        self.assertIn('PASSWORD', panel)
        self.assertFalse(any(a.startswith('PASSWORD=') for a in panel))
        self.assertIn('test-password', (self.root / 'calls.password').read_text())
        self.assertIn('SLS_API_KEY=' + SLS_KEY, panel)
        self.assertEqual((self.root / '.apikey').read_text(), SLS_KEY + '\n')
        self.assertIn('http://192.0.2.10:8789/stats?key=statskey', self.last_result.stdout)
        self.assertFalse(any(a.startswith('WEB_USERNAME=') or a.startswith('WEB_PASSWORD=') for a in panel))
        self.assertNotIn('RTMPPanel UI:', self.last_result.stdout)

    def test_sls_install_extracts_legacy_log_key(self):
        self.env['MOCK_LEGACY_SLS_LOG'] = '1'
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'slspanel'])
        self.assertIn('SLS_API_KEY=' + 'c' * 64, panel)

    def test_sls_install_seeds_admin_key_for_new_database(self):
        self.env['MOCK_NO_SLS_DB'] = '1'
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n'])
        server = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'srtla-server'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'slspanel'])
        key = (self.root / '.apikey').read_text().strip()
        self.assertRegex(key, r'^ak_[0-9a-f]{64}$')
        self.assertEqual((self.root / '.apikey').stat().st_mode & 0o777, 0o600)
        # The key reaches Docker through the client environment, not argv.
        self.assertIn('SLS_ADMIN_KEY', server)
        self.assertFalse(any(key in arg for arg in server))
        self.assertEqual((self.root / 'calls.sls_admin_key').read_text(), key + '\n')
        self.assertIn('SLS_API_KEY=' + key, panel)

    def test_sls_install_keeps_existing_key_for_new_database(self):
        self.env['MOCK_NO_SLS_DB'] = '1'
        (self.root / '.apikey').write_text('ak_' + 'd' * 40 + '\n')
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'slspanel'])
        self.assertEqual((self.root / 'calls.sls_admin_key').read_text(), 'ak_' + 'd' * 40 + '\n')
        self.assertIn('SLS_API_KEY=ak_' + 'd' * 40, panel)

    def test_sls_admin_key_generation_fails_without_random_output(self):
        for name in ['openssl', 'python3', 'od']:
            p = self.root / 'bin' / name
            p.write_text('#!/bin/sh\nexit 0\n')
            p.chmod(0o755)
        script = self.helper_script('generate_sls_admin_key')
        result = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Could not generate SLS admin API key', result.stderr)
        self.assertEqual(result.stdout, '')

    def test_srtla_update_keeps_admin_key_out_of_argv(self):
        key = 'ak_' + 'e' * 64
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_CONTAINER_ENV'] = 'SLS_ADMIN_KEY=' + key + '\nTZ=UTC'
        calls = self.run_script([], self.helper_script(
            'recreate_container srtla-server image fallback'))
        run = next(a for a in calls if a[:3] == ['create', '--name', 'srtla-server-update'])
        self.assertIn('SLS_ADMIN_KEY', run)
        self.assertFalse(any(key in arg for arg in run))
        self.assertIn('TZ=UTC', run)
        self.assertEqual((self.root / 'calls.sls_admin_key').read_text(), key + '\n')

    def test_sls_install_does_not_seed_existing_database(self):
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n'])
        server = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'srtla-server'])
        self.assertNotIn('SLS_ADMIN_KEY', server)
        self.assertEqual((self.root / 'calls.sls_admin_key').read_text(), '\n')

    def test_sls_panel_update_migrates_legacy_login_variables(self):
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['MOCK_CONTAINER_ENV'] = (
            'REQUIRE_LOGIN=True\n'
            'WEB_USERNAME=alice\n'
            'WEB_PASSWORD=chosen-secret\n'
            'SLS_API_KEY=' + 'c' * 64 + '\n'
            'SLS_API_URL=http://sls-backend:8789'
        )
        calls = self.run_script([], self.helper_script(
            'recreate_container slspanel image fallback'))
        panel = next(a for a in calls if a[:3] == ['create', '--name', 'slspanel-update'])
        self.assertIn('USERNAME=alice', panel)
        self.assertIn('PASSWORD', panel)
        self.assertFalse(any(a.startswith('PASSWORD=') for a in panel))
        self.assertIn('chosen-secret', (self.root / 'calls.password').read_text())
        self.assertIn('SLS_API_KEY=' + 'c' * 64, panel)
        self.assertIn('SLS_API_URL=http://sls-backend:8789', panel)
        self.assertIn('REQUIRE_LOGIN=True', panel)
        self.assertFalse(any(a.startswith('WEB_USERNAME=') or a.startswith('WEB_PASSWORD=') for a in panel))

    def test_sls_panel_update_prefers_current_credentials(self):
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['MOCK_CONTAINER_ENV'] = (
            'USERNAME=old\n'
            'PASSWORD=old-secret\n'
            'WEB_USERNAME=new\n'
            'WEB_PASSWORD=new-secret\n'
            'SLS_API_KEY=' + 'c' * 64
        )
        calls = self.run_script([], self.helper_script(
            'recreate_container slspanel image fallback'))
        panel = next(a for a in calls if a[:3] == ['create', '--name', 'slspanel-update'])
        self.assertIn('USERNAME=old', panel)
        self.assertIn('PASSWORD', panel)
        self.assertFalse(any(a.startswith('PASSWORD=') for a in panel))
        self.assertIn('old-secret', (self.root / 'calls.password').read_text())
        self.assertIn('SLS_API_KEY=' + 'c' * 64, panel)
        self.assertFalse(any(a.startswith('WEB_USERNAME=') or a.startswith('WEB_PASSWORD=') for a in panel))


    def test_sls_panel_rejects_example_password_then_accepts_secure_value(self):
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'password', 'better-password', 'n'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'slspanel'])
        self.assertIn('PASSWORD', panel)
        self.assertFalse(any(a.startswith('PASSWORD=') for a in panel))
        self.assertIn('better-password', (self.root / 'calls.password').read_text())
        self.assertIn('Please enter a nonempty password', self.last_result.stderr)

    def test_sls_panel_update_blocks_insecure_login_before_stop(self):
        """Reject insecure current and legacy passwords without replacing containers."""
        for key in ('PASSWORD', 'WEB_PASSWORD'):
            for bad_password in ('', 'password'):
                with self.subTest(key=key, password=bad_password):
                    (self.root / 'calls').write_text('')
                    self.env['MOCK_CONTAINERS'] = 'slspanel'
                    self.env['MOCK_CONTAINER_ENV'] = (
                        'REQUIRE_LOGIN=True\n'
                        'USERNAME=admin\n'
                        + key + '=' + bad_password + '\n'
                    )
                    script = self.helper_script('recreate_container slspanel image fallback')
                    result = subprocess.run(['bash', str(script)], cwd=self.root,
                                            env=self.env, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('SLSPanel update blocked', result.stderr)
                    calls = [json.loads(row) for row in (self.root / 'calls').read_text().splitlines()]
                    self.assertFalse(any(a[0] in ('pull', 'stop', 'rm', 'run') for a in calls))

    def test_explicit_empty_password_does_not_fall_back_to_legacy_password(self):
        """An empty current credential must override a populated legacy credential."""
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['MOCK_CONTAINER_ENV'] = (
            'REQUIRE_LOGIN=True\n'
            'USERNAME=admin\n'
            'PASSWORD=\n'
            'WEB_PASSWORD=legacy-secure-password\n'
        )
        script = self.helper_script('recreate_container slspanel image fallback')
        result = subprocess.run(['bash', str(script)], cwd=self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('SLSPanel update blocked', result.stderr)
        calls = [json.loads(row) for row in (self.root / 'calls').read_text().splitlines()]
        self.assertFalse(any(a[0] in ('pull', 'stop', 'rm', 'run') for a in calls))

    def test_explicit_empty_username_is_preserved(self):
        """Do not use WEB_USERNAME when USERNAME was explicitly set to empty."""
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['MOCK_CONTAINER_ENV'] = (
            'REQUIRE_LOGIN=True\n'
            'USERNAME=\n'
            'WEB_USERNAME=old-admin\n'
            'PASSWORD=secure-password\n'
        )
        calls = self.run_script([], self.helper_script(
            'recreate_container slspanel image fallback'))
        panel = next(a for a in calls if a[:3] == ['create', '--name', 'slspanel-update'])
        self.assertIn('USERNAME=', panel)
        self.assertNotIn('USERNAME=old-admin', panel)
        self.assertIn('secure-password', (self.root / 'calls.password').read_text())

    def test_sls_panel_update_rejects_unknown_login_setting_before_stop(self):
        (self.root / 'calls').write_text('')
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['MOCK_CONTAINER_ENV'] = (
            'REQUIRE_LOGIN=unexpected\n'
            'USERNAME=admin\n'
            'PASSWORD=secure-password\n'
            'SLS_API_URL=http://sls-backend:8789'
        )
        script = self.helper_script('recreate_container slspanel image fallback')
        result = subprocess.run(['bash', str(script)], cwd=self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('invalid REQUIRE_LOGIN value', result.stderr)
        calls = [json.loads(row) for row in (self.root / 'calls').read_text().splitlines()]
        self.assertFalse(any(a[0] in ('pull', 'stop', 'rm', 'run') for a in calls))

    def test_sls_panel_stats_public_url_environment(self):
        self.env['SLS_STATS_PUBLIC_DOMAIN_IP'] = 'stats.example.com'
        self.env['SLS_STATS_SCHEME'] = 'https'
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                                 'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n'])
        panel = next(a for a in calls if a[:4] == ['run', '-d', '--name', 'slspanel'])
        self.assertIn('SLS_STATS_PUBLIC_DOMAIN_IP=stats.example.com', panel)
        self.assertIn('SLS_STATS_SCHEME=https', panel)

    def test_sls_panel_invalid_stats_scheme_blocks_install(self):
        """Reject unsupported protocols rather than generating broken URLs."""
        self.env['SLS_STATS_SCHEME'] = 'ftp'
        answers = ['2', '1', 'n', 'n', 'n', 'y', 'n', 'n',
                   'n', 'y', 'n', '', 'y', 'y', 'admin', 'test-password', 'n']
        result = subprocess.run(['bash', str(SCRIPT)], input='\n'.join(answers) + '\n',
                                cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Invalid SLS_STATS_SCHEME', result.stderr)
        calls = [json.loads(row) for row in (self.root / 'calls').read_text().splitlines()]
        self.assertFalse(any(a[:4] == ['run', '-d', '--name', 'slspanel'] for a in calls))

    def test_sls_panel_stats_settings_on_update(self):
        """Explicit overrides update browser-facing stats URLs without resetting credentials."""
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['SLS_STATS_SCHEME'] = 'https'
        self.env['SLS_STATS_PUBLIC_DOMAIN_IP'] = 'stats.example.com'
        self.env['MOCK_CONTAINER_ENV'] = (
            'REQUIRE_LOGIN=True\nUSERNAME=admin\nPASSWORD=secure-password\n'
            'SLS_STATS_SCHEME=http\nSLS_STATS_PUBLIC_DOMAIN_IP=stats.old.example\n'
        )
        calls = self.run_script([], self.helper_script(
            'recreate_container slspanel image fallback'))
        panel = next(a for a in calls if a[:3] == ['create', '--name', 'slspanel-update'])
        self.assertIn('SLS_STATS_SCHEME=https', panel)
        self.assertIn('SLS_STATS_PUBLIC_DOMAIN_IP=stats.example.com', panel)
        self.assertNotIn('SLS_STATS_SCHEME=http', panel)
        self.assertIn('secure-password', (self.root / 'calls.password').read_text())

    def test_sls_panel_rejects_invalid_existing_stats_scheme_before_stop(self):
        """Reject an invalid saved scheme before changing the running container."""
        self.env['MOCK_CONTAINERS'] = 'slspanel'
        self.env['MOCK_CONTAINER_ENV'] = (
            'REQUIRE_LOGIN=True\nUSERNAME=admin\nPASSWORD=secure-password\n'
            'SLS_STATS_SCHEME=ftp\n'
        )
        script = self.helper_script('recreate_container slspanel image fallback')
        result = subprocess.run(['bash', str(script)], cwd=self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('invalid SLS_STATS_SCHEME', result.stderr)
        calls = [json.loads(row) for row in (self.root / 'calls').read_text().splitlines()]
        self.assertFalse(any(a[0] in ('pull', 'stop', 'rm', 'run') for a in calls))

    def helper_script(self, body):
        functions = SCRIPT.read_text().split('echo "Wähle Sprache / Choose language:"')[0]
        script = self.root / 'helper.sh'
        script.write_text(functions + '\nlang=en\n' + body + '\n')
        return script

    def srtla_run(self, calls):
        return next(a for a in reversed(calls) if (a[:2] == ['run', '-d'] and 'srtla-server' in a) or a[:3] == ['create', '--name', 'srtla-server-update'])

    def test_srtla_install_accepts_old_keys_and_own_config(self):
        config = self.root / 'my config.toml'
        config.write_text('')
        for lang in '1', '2':
            for labels in 'y', 'n':
                with self.subTest(lang=lang, labels=labels):
                    answers = [lang, '1', 'n', 'n', 'n', 'y', 'n', labels] + (['y'] if labels == 'y' else [])
                    # A missing file is asked for again.
                    answers += ['n', 'y', 'y', 'missing.toml', 'my config.toml', 'n', 'n']
                    calls = self.run_script(answers)
                    run = self.srtla_run(calls)
                    self.assertIn('SLS_LEGACY_PUBLISHER_ALIASES=true', run)
                    self.assertIn(f'{config.resolve()}:/etc/sls-srtla/config.toml:ro', run)
                    self.assertTrue(any(a[:2] == ['run', '--rm'] for a in calls))

    def test_srtla_install_defaults_add_no_settings(self):
        calls = self.run_script(['2', '1', 'n', 'n', 'n', 'y', 'n', 'n', 'n', 'y', 'n', '', 'n', 'n'])
        run = ' '.join(self.srtla_run(calls))
        self.assertNotIn('SLS_LEGACY', run)
        self.assertNotIn('config.toml', run)
        self.assertFalse(any(a[:2] == ['run', '--rm'] for a in calls))

    def test_srtla_update_keeps_own_config_and_compatibility(self):
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_CONTAINER_ENV'] = 'SLS_LEGACY_PUBLISHER_ALIASES=true\nSLS_LEGACY_STATS_MODE=legacy_sls_1_5'
        self.env['MOCK_MOUNTS'] = '/srv/my files/config.toml:/etc/sls-srtla/config.toml:ro'
        run = self.srtla_run(self.run_script([], self.helper_script('recreate_container srtla-server image fallback')))
        self.assertIn('SLS_LEGACY_PUBLISHER_ALIASES=true', run)
        self.assertIn('SLS_LEGACY_STATS_MODE=legacy_sls_1_5', run)
        self.assertIn('/srv/my files/config.toml:/etc/sls-srtla/config.toml:ro', run)
        self.assertIn('/var/lib/docker/volumes/srtla-server/_data:/var/lib/sls', run)

    def test_srtla_update_applies_overrides_once(self):
        (self.root / 'new.toml').write_text('')
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_CONTAINER_ENV'] = 'SLS_LEGACY_PUBLISHER_ALIASES=true'
        self.env['MOCK_MOUNTS'] = '/srv/old.toml:/etc/sls-srtla/config.toml:ro\n/srv/extra:/extra:rw\ntmpfs=/tmp'
        self.env.update(SLS_LEGACY_PUBLISHER_ALIASES='false', SLS_CONFIG_FILE='new.toml')
        run = self.srtla_run(self.run_script([], self.helper_script('recreate_container srtla-server image fallback')))
        self.assertEqual([a for a in run if a.startswith('SLS_LEGACY')], ['SLS_LEGACY_PUBLISHER_ALIASES=false'])
        self.assertEqual([a for a in run if a.endswith('config.toml:ro')],
                         [f"{(self.root / 'new.toml').resolve()}:/etc/sls-srtla/config.toml:ro"])
        self.assertIn('/srv/extra:/extra:rw', run)
        self.assertIn('type=tmpfs,destination=/tmp', run)

    def test_srtla_update_with_bad_settings_keeps_the_container(self):
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        for extra in {'SLS_CONFIG_FILE': 'missing.toml'}, {'SLS_LEGACY_STATS_MODE': 'x', 'FAIL_SLS_CHECK': '1'}, {'FAIL_MOUNTS': '1'}:
            with self.subTest(extra=extra):
                (self.root / 'calls').write_text('')
                script = self.helper_script('recreate_container srtla-server image fallback')
                result = subprocess.run(['bash', str(script)], cwd=self.root, env=dict(self.env, **extra),
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                calls = [json.loads(l) for l in (self.root / 'calls').read_text().splitlines()]
                self.assertFalse(any(a[0] in ('stop', 'rename') for a in calls))
                self.assertFalse(any(a[0] == 'rm' and 'srtla-server' in a for a in calls))
                self.assertEqual((self.root / 'calls.names').read_text(), 'srtla-server')

    def failed_srtla_update(self, **extra):
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_MOUNTS'] = '/srv/config.toml:/etc/sls-srtla/config.toml:ro'
        script = self.helper_script('recreate_container srtla-server image fallback')
        result = subprocess.run(['bash', str(script)], cwd=self.root, env=dict(self.env, **extra),
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        calls = [json.loads(l) for l in (self.root / 'calls').read_text().splitlines()]
        # The old container has its name back and runs again.
        self.assertEqual((self.root / 'calls.names').read_text(), 'srtla-server')
        self.assertIn(['rename', 'srtla-server-previous', 'srtla-server'], calls)
        self.assertEqual([a for a in calls if a[0] in ('start', 'rename')][-1], ['start', 'srtla-server'])

    def test_srtla_update_restores_the_container_when_start_fails(self):
        self.failed_srtla_update(FAIL_START='1')

    def test_srtla_update_restores_the_container_when_config_changes(self):
        self.failed_srtla_update(MOCK_CONFIG_CHANGES='1')

    def test_interrupted_update_is_recovered(self):
        for leftovers in ('srtla-server-previous\nsrtla-server-update',
                          'srtla-server-previous\nsrtla-server', 'srtla-server\nsrtla-server-update'):
            with self.subTest(leftovers=leftovers):
                (self.root / 'calls.names').write_text(leftovers)
                self.run_script([], self.helper_script('recreate_container srtla-server image fallback'))
                self.assertEqual((self.root / 'calls.names').read_text(), 'srtla-server')

    def test_recovered_container_runs_even_if_the_next_update_fails(self):
        for leftovers in 'srtla-server-previous\nsrtla-server-update', 'srtla-server-previous\nsrtla-server':
            with self.subTest(leftovers=leftovers):
                (self.root / 'calls').write_text('')
                (self.root / 'calls.names').write_text(leftovers)
                script = self.helper_script('recreate_container srtla-server image fallback')
                result = subprocess.run(['bash', str(script)], cwd=self.root, capture_output=True, text=True,
                                        env=dict(self.env, SLS_CONFIG_FILE='missing.toml', MOCK_STATUS='created'))
                self.assertNotEqual(result.returncode, 0)
                calls = [json.loads(l) for l in (self.root / 'calls').read_text().splitlines()]
                self.assertEqual([a for a in calls if a[0] in ('start', 'rename')],
                                 [['rename', 'srtla-server-previous', 'srtla-server'], ['start', 'srtla-server']])
                self.assertEqual((self.root / 'calls.names').read_text(), 'srtla-server')

    def test_srtla_update_replaces_config_at_another_path(self):
        (self.root / 'new.toml').write_text('')
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_CONTAINER_ENV'] = 'SLS_CONFIG=/conf/own.toml'
        self.env['MOCK_MOUNTS'] = '/srv/conf:/conf:ro'
        self.env['SLS_CONFIG_FILE'] = 'new.toml'
        calls = self.run_script([], self.helper_script('recreate_container srtla-server image fallback'))
        run = self.srtla_run(calls)
        self.assertEqual([a for a in run if a.startswith('SLS_CONFIG=')], ['SLS_CONFIG=/etc/sls-srtla/config.toml'])
        new = f"{(self.root / 'new.toml').resolve()}:/etc/sls-srtla/config.toml:ro"
        self.assertIn(new, run)
        check = next(a for a in calls if a[:2] == ['run', '--rm'])
        self.assertEqual(check, ['run', '--rm', '-e', 'SLS_CONFIG=/etc/sls-srtla/config.toml', '-v', new,
                                 'sha256:checked', '--print-config'])

    def test_srtla_checks_get_the_admin_key_outside_argv(self):
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_CONTAINER_ENV'] = 'SLS_ADMIN_KEY=' + SLS_KEY
        self.env['MOCK_MOUNTS'] = '/srv/config.toml:/etc/sls-srtla/config.toml:ro'
        calls = self.run_script([], self.helper_script('recreate_container srtla-server image fallback'))
        self.assertEqual((self.root / 'calls.check_key').read_text().splitlines(), [SLS_KEY, SLS_KEY])
        self.assertNotIn(SLS_KEY, json.dumps(calls))

    def test_srtla_check_gets_only_the_config_read_only(self):
        self.env['MOCK_CONTAINERS'] = 'srtla-server'
        self.env['MOCK_CONTAINER_ENV'] = 'SLS_CONFIG=/conf/own.toml\nSLS_LEGACY_STATS_MODE=disabled'
        self.env['MOCK_MOUNTS'] = '/srv/conf:/conf:rw\n/srv/extra:/extra:rw\ntmpfs=/scratch'
        calls = self.run_script([], self.helper_script('recreate_container srtla-server image fallback'))
        check = next(a for a in calls if a[:2] == ['run', '--rm'])
        self.assertEqual(check, ['run', '--rm', '-e', 'SLS_LEGACY_STATS_MODE=disabled', '-e', 'SLS_CONFIG=/conf/own.toml',
                                 '-v', '/srv/conf:/conf:ro', 'sha256:checked', '--print-config'])
        self.assertIn('/srv/conf:/conf:rw', self.srtla_run(calls))

    def test_update_preserves_extra_networks_and_migrates_panel_api(self):
        self.env['MOCK_NETWORKS'] = 'bridge\nmetrics'
        self.env['MOCK_CONTAINER_ENV'] = 'LRTMP2_API_URL=http://192.0.2.10:8190\nREQUIRE_LOGIN=False'
        calls = self.run_script([], self.helper_script('recreate_container rtmppanel image fallback'))
        run = next(a for a in calls if a[0] == 'create')
        self.assertEqual(run[run.index('--network') + 1], 'openrtmp')
        self.assertIn('LRTMP2_API_URL=http://rtmp-server:8080', run)
        self.assertIn('LRTMP2_STATS_URL=http://192.0.2.10:8190', run)
        self.assertIn('ALLOW_INSECURE_NO_LOGIN=1', run)
        self.assertIn(['network', 'connect', 'bridge', 'rtmppanel-update'], calls)
        self.assertIn(['network', 'connect', 'metrics', 'rtmppanel-update'], calls)

    def test_network_attachment_failure_aborts_installation(self):
        self.env['FAIL_NETWORK_CONNECT'] = '1'
        script = self.helper_script('connect_rtmp_backend')
        result = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)

    def test_host_network_update_stops_before_container_removal(self):
        self.env['MOCK_NETWORKS'] = 'host'
        script = self.helper_script('recreate_container rtmp-server image fallback')
        result = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        calls = [json.loads(s) for s in (self.root / 'calls').read_text().splitlines()]
        self.assertFalse(any(a[0] in ['stop', 'rm'] for a in calls))

    def test_update_does_not_reextract_existing_token(self):
        (self.root / '.rtmp_api_token').write_text(TOKEN)
        calls = self.run_script(['2', '4'])
        self.assertFalse(any(a[0] == 'logs' for a in calls))
        self.assertEqual((self.root / '.rtmp_api_token').read_text(), TOKEN)

    def test_update_recovers_missing_token_once(self):
        calls = self.run_script(['2', '4'])
        self.assertEqual(sum(a[:2] == ['logs', 'rtmp-server'] for a in calls), 1)
        self.assertEqual((self.root / '.rtmp_api_token').read_text().strip(), TOKEN)
        self.assertEqual((self.root / '.rtmp_api_token').stat().st_mode & 0o777, 0o600)

    def test_empty_secret_is_replaced_and_stays_private(self):
        secret = self.root / '.rtmppanel_secret'
        secret.touch(mode=0o644)
        script = self.helper_script('umask 022\nget_or_create_rtmppanel_secret')
        first = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(len(secret.read_text().strip()), 64)
        self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
        saved = secret.read_text()
        second = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(secret.read_text(), saved)

    def test_secret_generation_fails_without_random_output(self):
        for name in ['openssl', 'python3', 'od']:
            p = self.root / 'bin' / name
            p.write_text('#!/bin/sh\nexit 0\n')
            p.chmod(0o755)
        script = self.helper_script('get_or_create_rtmppanel_secret')
        result = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Could not generate', result.stderr)
        self.assertFalse((self.root / '.rtmppanel_secret').exists())

    def test_existing_private_value_permissions_are_restricted(self):
        token = self.root / '.rtmp_api_token'
        token.write_text('old')
        token.chmod(0o644)
        script = self.helper_script('write_private_value .rtmp_api_token new')
        result = subprocess.run(['bash', str(script)], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(token.read_text().strip(), 'new')
        self.assertEqual(token.stat().st_mode & 0o777, 0o600)

    def test_uninstall_keeps_credentials_with_volumes(self):
        for name in ['.rtmp_api_token', '.rtmppanel_secret']:
            (self.root / name).write_text(TOKEN)
        self.run_script(['2', '5', 'n'])
        for name in ['.rtmp_api_token', '.rtmppanel_secret']:
            self.assertEqual((self.root / name).read_text(), TOKEN)
        self.run_script(['2', '5', 'y'])
        for name in ['.rtmp_api_token', '.rtmppanel_secret']:
            self.assertFalse((self.root / name).exists())


if __name__ == '__main__':
    unittest.main()
