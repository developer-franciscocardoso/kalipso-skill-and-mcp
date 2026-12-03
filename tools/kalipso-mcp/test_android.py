from contextlib import nullcontext
import json
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError

import android
import runtime
import scenarios


XML = ('<hierarchy><node text="Scan" resource-id="com.test.app:id/scan" '
       'enabled="true" bounds="[10,20][30,60]" package="com.test.app"/>'
       '</hierarchy>')


class AndroidTests(unittest.TestCase):
    def test_device_states(self):
        output = ('List of devices attached\nabc device model:PM84\n'
                  'xyz unauthorized\nemulator-5580 offline\n')
        with patch.object(runtime, 'text', return_value=output):
            with patch.object(runtime, 'executable', return_value=Path('adb')):
                result = android.devices()
        self.assertEqual([d['state'] for d in result],
                         ['device', 'unauthorized', 'offline'])

    def test_device_selection_rejects_missing_or_unauthorized(self):
        for state in ('offline', 'unauthorized'):
            with patch.object(android, 'devices', return_value=[
                {'serial': 'abc', 'state': state}
            ]):
                with self.assertRaises(ValueError):
                    with android.selected('abc'):
                        self.fail('Should not select this device')

    def test_explicit_selection_among_devices(self):
        devices = [{'serial': 'one', 'state': 'device'},
                   {'serial': 'two', 'state': 'device'}]
        with patch.object(android, 'devices', return_value=devices):
            with android.selected('two') as selected:
                self.assertEqual(selected['serial'], 'two')

    def test_remote_shell_quoting(self):
        value = "abc'; touch /sdcard/bad; echo '$(id)"
        with patch.object(android, 'adb', return_value=b'ok') as mocked:
            android.shell('device', ['input', 'text', value])
        command = mocked.call_args.args[1][1]
        self.assertEqual(shlex.split(command), ['input', 'text', value])

    def test_selector_ambiguity(self):
        duplicate = XML.replace('</hierarchy>', XML[11:])
        with patch.object(android, 'hierarchy', return_value=duplicate):
            with patch.object(android, 'shell') as shell:
                with self.assertRaises(ValueError):
                    android.tap_selector('device', {'text': 'Scan'})
                shell.assert_not_called()

    def test_tap_bounds(self):
        with patch.object(android, 'hierarchy', return_value=XML):
            with patch.object(android, 'shell',
                              return_value='mInputShown=false') as shell:
                android.tap_selector('device', {'text': 'Scan'})
        self.assertEqual(shell.call_args.args,
                         ('device', ['input', 'tap', '20', '40']))

    def test_tap_refuses_obscured_controls(self):
        with patch.object(android, 'hierarchy', return_value=XML):
            with patch.object(android, 'shell',
                              return_value='mInputShown=true') as shell:
                with self.assertRaises(ValueError):
                    android.tap_selector('device', {'text': 'Scan'})
        shell.assert_called_once_with('device', ['dumpsys', 'input_method'])

    def test_keyboard_scan_and_suffix(self):
        with patch.object(android, 'shell') as shell:
            result = android.scan('device', '00123 AB')
        self.assertFalse(result['hardware_verified'])
        self.assertEqual(shell.call_args_list[0].args[1],
                         ['input', 'text', '00123%sAB'])
        self.assertEqual(shell.call_args_list[1].args[1],
                         ['input', 'keyevent', 'KEYCODE_ENTER'])

    def test_broadcast_is_package_scoped(self):
        with patch.object(android, 'shell', return_value='result=0') as shell:
            result = android.scan('device', '00123', 'broadcast', '',
                                  'com.test.app', 'com.test.SCAN', 'data',
                                  {'symbology': 'CODE128'})
        arguments = shell.call_args.args[1]
        self.assertEqual(arguments[:4],
                         ['am', 'broadcast', '-p', 'com.test.app'])
        self.assertFalse(result['delivery_verified'])

    def test_input_rejection_happens_before_commands(self):
        with patch.object(android, 'shell') as shell:
            for value in ('', '100%', '\u00e9', '\x00', 'x' * 1025):
                with self.assertRaises(ValueError):
                    android.type_text('device', value)
            with self.assertRaises(ValueError):
                android.scan('device', '123', suffix='INVALID')
            shell.assert_not_called()

    def test_screenshot_rejects_non_png(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'screen.png'
            with patch.object(android, 'adb', return_value=b'error'):
                with self.assertRaises(ValueError):
                    android.screenshot('device', target)
            self.assertFalse(target.exists())

    def test_launch_detects_remote_failure(self):
        with patch.object(android, 'shell', return_value='Error: not found'):
            with self.assertRaises(RuntimeError):
                android.launch('device', 'com.test.app/.Main')

    def test_process_limits_and_errors(self):
        with self.assertRaises(ValueError):
            runtime.run([sys.executable, '-c', 'print("x" * 100)'],
                        max_bytes=10)
        with self.assertRaises(RuntimeError):
            runtime.run([sys.executable, '-c', 'raise SystemExit(2)'])


class ScenarioTests(unittest.TestCase):
    def scenario(self, steps):
        return scenarios.Scenario(name='test', package='com.test.app',
                                  steps=steps)

    def test_dry_run_does_not_contact_device(self):
        scenario = self.scenario([{'action': 'assert',
                                   'selector': {'text': 'Scan'}}])
        with patch.object(android, 'selected') as selected:
            result = scenarios.run('device', scenario, Path('.'))
        selected.assert_not_called()
        self.assertEqual(result['status'], 'validated')

    def test_entire_scenario_validated_before_execution(self):
        invalid = [
            {'action': 'shell', 'value': 'rm -rf /'},
            {'action': 'text', 'value': '100%'},
            {'action': 'assert', 'selector': {}},
            {'action': 'launch', 'component': 'other.app/.Main'},
            {'action': 'scan', 'value': '123', 'mode': 'broadcast'},
            {'action': 'wait', 'seconds': 11},
        ]
        for step in invalid:
            with self.subTest(step=step):
                with self.assertRaises(ValidationError):
                    self.scenario([{'action': 'wait', 'seconds': 0}, step])

    def test_failed_assertion_stops_and_persists_report(self):
        scenario = self.scenario([
            {'action': 'assert', 'selector': {'text': 'Missing'}, 'timeout': 0},
            {'action': 'text', 'value': 'must not send'},
        ])
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_mocked(scenario, Path(directory))
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(len(result['steps']), 1)
            report = json.loads(Path(result['report']).read_text())
            self.assertEqual(report['status'], 'failed')

    def run_mocked(self, scenario, root):
        with patch.object(android, 'selected', return_value=nullcontext()):
            with patch.object(android, 'hierarchy', return_value=XML):
                with patch.object(scenarios, 'capture', return_value={}):
                    return scenarios.run('device', scenario, root, False)

    def test_successful_assertion(self):
        scenario = self.scenario([
            {'action': 'assert', 'selector': {'text': 'Scan'}}
        ])
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_mocked(scenario, Path(directory))
        self.assertEqual(result['status'], 'passed')

    def test_absence_assertion_detects_error_dialog(self):
        step = scenarios.Step(action='assert_absent',
                              selector={'text': 'Scan'}, timeout=0)
        with patch.object(android, 'hierarchy', return_value=XML):
            with self.assertRaises(AssertionError):
                scenarios.wait_for('device', step)

    def test_tap_reuses_current_scenario_observation(self):
        step = scenarios.Step(action='tap', selector={'text': 'Scan'})
        with patch.object(android, 'hierarchy', return_value=XML) as read:
            with patch.object(android, 'shell',
                              return_value='mInputShown=false'):
                scenarios.execute('device', 'com.test.app', step)
        read.assert_called_once()

    def test_input_stops_if_application_not_visible(self):
        with patch.object(android, 'hierarchy', return_value='<hierarchy/>'):
            with patch.object(android, 'type_text') as send:
                with self.assertRaises(ValueError):
                    scenarios.execute('device', 'com.test.app',
                                      scenarios.Step(action='text', value='1'))
                send.assert_not_called()

    def test_capture_failures_are_reported(self):
        with patch.object(android, 'screenshot', side_effect=RuntimeError()):
            with patch.object(android, 'hierarchy', side_effect=RuntimeError()):
                with patch.object(android, 'logs', side_effect=RuntimeError()):
                    result = scenarios.capture('device', Path('.'))
        self.assertEqual(set(result), {'screenshot_error', 'hierarchy_error',
                                      'logs_error'})

    def test_export_preserves_leading_zeros_and_quantity(self):
        step = scenarios.Step(action='assert_export',
                              remote_path='/sdcard/a.csv',
                              expected_rows=[['000123', '1.50']])
        scenarios.compare_export(b'"000123";"1.50"\r\n', step)
        for data in (b'123;1.50\n', b'000123;1.5\n',
                     b'000123;1.50\nextra;1\n', b''):
            with self.assertRaises(AssertionError):
                scenarios.compare_export(data, step)

    def test_export_bom_and_quoted_delimiter(self):
        step = scenarios.Step(action='assert_export',
                              remote_path='/sdcard/a.csv',
                              expected_rows=[['a;b', '0']])
        scenarios.compare_export(b'\xef\xbb\xbf"a;b";0\r\n', step)

    def test_shared_storage_traversal_is_rejected(self):
        with patch.object(android, 'shell') as shell:
            for path in ('/sdcard/../data/secret', '/data/secret', 'relative'):
                with self.assertRaises(ValueError):
                    android.shared_path('device', path)
            shell.assert_not_called()

    def test_shared_storage_link_escape_is_rejected(self):
        with patch.object(android, 'shell', return_value='/data/secret'):
            with self.assertRaises(ValueError):
                android.shared_path('device', '/sdcard/link')


if __name__ == '__main__':
    unittest.main()
