"""Bootstrap recovery without downloading packages in the test suite."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import start


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = self.root / '.venv'
        self.env.mkdir()
        self.exe = start.environment_python(self.env)
        (self.root / 'requirements.txt').write_text('Flask>=3.1,<4\n', encoding='utf-8')
        self.stamp = self.env / '.modeltest-dependencies'
        self.output = redirect_stdout(StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)

    def prepare(self):
        start.prepare_dependencies(self.root, self.env, self.exe)

    def test_fresh_install_and_second_start_without_pip(self):
        with patch.object(start, 'dependencies_ready', return_value=True), \
                patch.object(start.subprocess, 'run', return_value=Mock(returncode=0)), \
                patch.object(start.subprocess, 'check_call') as install:
            self.prepare()
            self.assertEqual(install.call_count, 2)
            self.assertTrue(self.stamp.is_file())
            install.reset_mock()
            self.prepare()
            install.assert_not_called()

    def test_changed_requirements_reinstall(self):
        with patch.object(start, 'dependencies_ready', return_value=True), \
                patch.object(start.subprocess, 'run', return_value=Mock(returncode=0)), \
                patch.object(start.subprocess, 'check_call') as install:
            self.prepare()
            old = self.stamp.read_text()
            (self.root / 'requirements.txt').write_text('Flask>=3.1,<4\nlmfpd==0.4.0\n')
            install.reset_mock()
            self.prepare()
            self.assertEqual(install.call_count, 2)
            self.assertNotEqual(old, self.stamp.read_text())

    def test_failed_install_is_not_marked_ready_and_retries(self):
        with patch.object(start, 'dependencies_ready', return_value=True), \
                patch.object(start.subprocess, 'run', return_value=Mock(returncode=0)), \
                patch.object(start.subprocess, 'check_call', side_effect=subprocess.CalledProcessError(1, 'pip')):
            with self.assertRaises(subprocess.CalledProcessError):
                self.prepare()
        self.assertFalse(self.stamp.exists())
        with patch.object(start, 'dependencies_ready', return_value=True), \
                patch.object(start.subprocess, 'run', return_value=Mock(returncode=0)), \
                patch.object(start.subprocess, 'check_call') as install:
            self.prepare()
            self.assertEqual(install.call_count, 2)
            self.assertTrue(self.stamp.exists())

    def test_missing_pip_and_broken_imports_are_repaired(self):
        self.stamp.write_text('previous')
        with patch.object(start, 'dependencies_ready', side_effect=[False, True]), \
                patch.object(start.subprocess, 'run', return_value=Mock(returncode=1)), \
                patch.object(start.subprocess, 'check_call') as install:
            self.prepare()
            commands = [call.args[0] for call in install.call_args_list]
            self.assertIn('ensurepip', commands[0])
            self.assertIn('--force-reinstall', commands[1])
            self.assertEqual(commands[-1][-1], 'check')

    def test_unhealthy_install_does_not_write_success_stamp(self):
        with patch.object(start, 'dependencies_ready', return_value=False), \
                patch.object(start.subprocess, 'run', return_value=Mock(returncode=0)), \
                patch.object(start.subprocess, 'check_call'):
            with self.assertRaises(RuntimeError):
                self.prepare()
        self.assertFalse(self.stamp.exists())

    def test_existing_empty_environment_is_completed(self):
        with patch.object(start.venv, 'EnvBuilder') as builder:
            environment, executable = start.ensure_environment(self.root)
            builder.return_value.create.assert_called_once_with(self.env)
            self.assertEqual(executable, self.exe)
            self.assertEqual(environment, self.env)

    def test_relaunch_preserves_arguments_and_working_directory(self):
        with patch.object(start, 'ROOT', self.root), \
                patch.object(start, 'ensure_environment', return_value=(self.env, self.exe)), \
                patch.object(start.subprocess, 'call', return_value=7) as launch:
            self.assertEqual(start.main(['--setup-only', '--port', '5001']), 7)
            self.assertEqual(launch.call_args.kwargs['cwd'], self.root)
            self.assertEqual(launch.call_args.args[0][-3:], ['--setup-only', '--port', '5001'])

    def test_setup_only_does_not_create_application(self):
        with patch.object(start, 'ROOT', self.root), \
                patch.object(start.sys, 'prefix', str(self.env)), \
                patch.object(start, 'ensure_environment', return_value=(self.env, self.exe)), \
                patch.object(start, 'prepare_dependencies') as prepare, \
                patch('app.create_app') as create:
            self.assertEqual(start.main(['--setup-only']), 0)
            prepare.assert_called_once()
            create.assert_not_called()
