"""Backend selection and platform-specific loading without build dependencies."""

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend import select_ppu
from bus import Bus
from cartridge import Cartridge
from native_build import extension_path, output_directory, load_native_ppu
from ppu import Ppu2c02
from tests.test_runtime import write_rom


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'generated.nes'
        write_rom(self.path)
        self.cart = Cartridge(self.path)
        self.ppu = Ppu2c02()

    def tearDown(self):
        self.directory.cleanup()

    def test_python_backend_never_loads_native_module(self):
        with patch('backend.load_native_ppu') as load:
            ppu, backend = select_ppu(self.cart, 'python', self.ppu)
        self.assertIs(ppu, self.ppu)
        self.assertEqual(backend, 'python')
        load.assert_not_called()

    def test_missing_extension_auto_falls_back_but_explicit_mode_fails(self):
        with patch('backend.load_native_ppu', side_effect=RuntimeError('not built')):
            self.assertEqual(select_ppu(self.cart, 'auto', self.ppu),
                             (self.ppu, 'python'))
            with self.assertRaisesRegex(RuntimeError, 'not built'):
                select_ppu(self.cart, 'cython', self.ppu)

    def test_unsupported_mapper_auto_falls_back_but_explicit_mode_fails(self):
        cart = SimpleNamespace(nMapperID=2)
        with patch('backend.load_native_ppu') as load:
            self.assertEqual(select_ppu(cart, 'auto', self.ppu), (self.ppu, 'python'))
            with self.assertRaisesRegex(NotImplementedError, 'Mapper 000'):
                select_ppu(cart, 'cython', self.ppu)
        load.assert_not_called()

    def test_failed_native_connect_does_not_replace_inserted_cartridge(self):
        bus = Bus()
        bus.insertCartridge(self.cart)
        old_ppu = bus.ppu
        bus._backend_request = 'cython'
        class FailingPpu:
            def connectCart(self, cart):
                raise ValueError('invalid native cartridge')
        with patch('backend.load_native_ppu', return_value=FailingPpu):
            with self.assertRaisesRegex(ValueError, 'invalid native'):
                bus.insertCartridge(self.cart)
        self.assertIs(bus.ppu, old_ppu)
        self.assertIs(bus._Bus__cart, self.cart)
        self.assertEqual(bus.backend, 'python')

    def test_unknown_backend_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unknown backend'):
            Bus(backend='unknown')

    def test_output_directory_separates_system_architecture_and_python_abi(self):
        for system, directory, machine in (
                ('Darwin', 'macos', 'arm64'),
                ('Linux', 'linux', 'x86_64'),
                ('Windows', 'windows', 'AMD64')):
            with (patch('native_build.platform.system', return_value=system),
                  patch('native_build.platform.machine', return_value=machine)):
                self.assertEqual(output_directory(Path('/build')),
                                 Path('/build/compiled') / directory / machine.lower()
                                 / sys.implementation.cache_tag)
        with patch('native_build.platform.system', return_value='unknown'):
            with self.assertRaisesRegex(RuntimeError, 'Unsupported'):
                output_directory()

    def test_missing_binary_reports_build_command_without_importing_cython(self):
        with patch('native_build.extension_path', return_value=self.path.with_suffix('.so')):
            with self.assertRaisesRegex(RuntimeError, 'native_build.py'):
                load_native_ppu()
