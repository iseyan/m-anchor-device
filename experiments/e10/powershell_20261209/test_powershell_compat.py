"""Targeted portability checks; these do not execute Windows PowerShell."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class PortabilityChecks(unittest.TestCase):
    def test_original_files_match_strictly(self):
        compare = module('reproduce_original').compare_output_bytes
        for name in ('summary.json', 'results.md'):
            raw = (HERE / 'received/manchor_e10_bundle/e10/results' / name).read_bytes()
            result = compare(raw, raw, False)
            self.assertTrue(result['match'])
            self.assertTrue(result['byte_identical'])

    def test_windows_newline_translation_is_separately_reported(self):
        compare = module('reproduce_original').compare_output_bytes
        for name in ('summary.json', 'results.md'):
            raw = (HERE / 'received/manchor_e10_bundle/e10/results' / name).read_bytes()
            simulated_windows = raw.replace(b'\n', b'\r\n')
            strict = compare(raw, simulated_windows, False)
            portable = compare(raw, simulated_windows, True)
            self.assertFalse(strict['match'])
            self.assertFalse(portable['byte_identical'])
            self.assertTrue(portable['newline_normalized_identical'])
            self.assertEqual(portable['difference_kind'], 'crlf_lf_only')
            self.assertTrue(portable['match'])
            self.assertNotEqual(portable['expected_sha256'], portable['actual_sha256'])

    def test_content_changes_still_fail(self):
        compare = module('reproduce_original').compare_output_bytes
        original = b'{"hits": 39}\n'
        for changed in (b'{"hits": 40}\r\n', b'{"hits": 39} \r\n',
                        b'\xef\xbb\xbf{"hits": 39}\r\n', b'{"hits": 39}\r'):
            self.assertFalse(compare(original, changed, True)['match'])

    def test_configs_remain_byte_identical(self):
        prepare = module('prepare_configs').prepare
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'configs'
            with contextlib.redirect_stdout(io.StringIO()):
                prepare(HERE / 'received/manchor_e10_bundle', out)
            for name in ('D4', 'D4u', 'D6'):
                actual = (out / (name + '.json')).read_bytes()
                self.assertNotIn(b'\r\n', actual)
                self.assertEqual(actual, (HERE / 'configs' / (name + '.json')).read_bytes())

    def test_probe_in_path_with_spaces_and_japanese(self):
        with tempfile.TemporaryDirectory(prefix='E10 日本語 ') as temporary:
            copied = Path(temporary) / 'probe with spaces.py'
            shutil.copy2(HERE / 'windows_probe.py', copied)
            completed = subprocess.run([sys.executable, '-B', str(copied), 'python'],
                                       check=True, capture_output=True, text=True, encoding='utf-8')
            result = json.loads(completed.stdout)
            self.assertEqual(result['major'], sys.version_info.major)
            self.assertEqual(result['minor'], sys.version_info.minor)
            self.assertEqual(Path(result['executable']).resolve(), Path(sys.executable).resolve())

    def test_script_encoding(self):
        raw = (HERE / 'Run-E10.ps1').read_bytes()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        text = raw.decode('utf-8-sig')
        self.assertNotIn('\n', text.replace('\r\n', ''))
        self.assertIn('#Requires -Version 5.1', text)
        self.assertIn('windows_probe.py', text)
        self.assertNotIn(' -c ', text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
