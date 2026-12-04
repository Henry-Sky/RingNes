"""Run the existing real-process lifecycle contract against the complete native core."""

from pathlib import Path
import unittest

from native_build import extension_path
from runtime import EmulatorProcess
from tests.test_runtime import RuntimeTests as _RuntimeTests


@unittest.skipUnless(extension_path().is_file(), 'Build native extension first')
class NativeRuntimeTests(_RuntimeTests):
    def setUp(self):
        super().setUp()
        self.core.close()
        self.core = EmulatorProcess(
            self.rom, backend='cython',
            log_path=Path(self.directory.name) / 'native-core.log')

    def test_worker_reports_selected_backend(self):
        self.core.start()
        ready = self.event('ready')
        self.assertEqual(ready['backend'], 'cython')


del _RuntimeTests
