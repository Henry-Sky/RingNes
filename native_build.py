"""Build/load the optional native core without importing build dependencies at run time."""

import argparse
import importlib.util
from pathlib import Path
import platform
import sys
import sysconfig

ROOT = Path(__file__).resolve().parent
MODULE_NAME = '_ringnes_core'


def output_directory(root=ROOT):
    system = {'Darwin': 'macos', 'Linux': 'linux', 'Windows': 'windows'}.get(
        platform.system())
    if system is None:
        raise RuntimeError(f'Unsupported native build platform: {platform.system()}')
    architecture = platform.machine().lower()
    return Path(root) / 'compiled' / system / architecture / sys.implementation.cache_tag


def extension_path(root=ROOT):
    suffix = sysconfig.get_config_var('EXT_SUFFIX')
    if not suffix:
        raise RuntimeError('Python does not provide an extension-module suffix')
    return output_directory(root) / (MODULE_NAME + suffix)


def load_native_module():
    path = extension_path()
    if not path.is_file():
        raise RuntimeError(
            f'Native core is not built for this interpreter: {path}. '
            'Run uv sync --group native, then '
            'uv run --group native python native_build.py')
    spec = importlib.util.spec_from_file_location(MODULE_NAME, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Cannot load native extension: {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_native_ppu():
    return load_native_module().NativePpu


def load_native_bus():
    return load_native_module().NativeBus


def load_native_apu():
    return load_native_module().NativeApu


def build():
    try:
        from Cython.Build import cythonize
        from setuptools import Distribution, Extension
    except ImportError as error:
        raise RuntimeError('Install build tools with uv sync --group native') from error
    output = output_directory()
    output.mkdir(parents=True, exist_ok=True)
    modules = cythonize(
        [Extension(MODULE_NAME, [str(ROOT / 'native' / 'core.pyx')],
                   # Preserve Python's separate floating-point operations so
                   # filter/PCM results do not change through fused multiply-add.
                   extra_compile_args=(['/fp:strict'] if platform.system() == 'Windows'
                                       else ['-ffp-contract=off']))],
        build_dir=str(output / 'generated'), annotate=True,
        compiler_directives={'language_level': 3, 'boundscheck': True,
                             'wraparound': False})
    distribution = Distribution({'name': 'ringnes-native', 'packages': [],
                                 'ext_modules': modules})
    command = distribution.get_command_obj('build_ext')
    command.build_lib = str(output)
    command.build_temp = str(output / 'temp')
    command.ensure_finalized()
    command.run()
    return extension_path()


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        print(build())
    except (RuntimeError, OSError) as error:
        raise SystemExit(str(error)) from error


if __name__ == '__main__':
    main()
