"""Verify the actual environment used by the local launcher without loading a model."""
import os
import struct
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path


def main():
    if sys.version_info[:2] != (3, 8) or struct.calcsize('P') != 8:
        raise RuntimeError('Expected 64-bit Python 3.8.')
    from packaging.version import Version
    tools = Path(__file__).resolve().parent
    # scripts/windows/lib in source, windows in a release.
    backend = (tools.parents[2] if tools.name == 'lib' else tools.parent) / 'backend'
    for line in (backend / 'requirements.txt').read_text('utf-8').splitlines():
        if '==' in line and not line.startswith('#'):
            name, pin = line.split('==')
            if Version(version(name)).public != Version(pin).public:
                raise RuntimeError(f'{name} {version(name)} installed, expected {pin}.')

    import cv2
    import imageio_ffmpeg
    import torch
    import torchvision

    print('OpenCV', cv2.__version__, 'Torch', torch.__version__, 'torchvision', torchvision.__version__)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-version'], check=True, stdout=subprocess.DEVNULL)
    # Exercise the same module path and dependencies as a worker, without user weights.
    env = dict(os.environ, YOLO_AUTOINSTALL='False', YOLO_OFFLINE='true')
    subprocess.run([sys.executable, '-s', '-B', str(backend / 'api/services/convert_results.py'), '--help'],
                   cwd=backend, check=True, env=env, stdout=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
