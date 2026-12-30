"""Test the installed release in a disposable data directory, using synthetic media only."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import cv2
import numpy as np
import requests


def sample(root):
    path = root / 'sample.mp4'
    video = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), 3, (64, 64))
    assert video.isOpened()
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as package:
        try:
            for i in range(3):
                image = np.full((64, 64, 3), 30 + 20 * i, dtype=np.uint8)
                video.write(image)
                package.writestr(f'frames/t{i:04d}.png', cv2.imencode('.png', image)[1].tobytes())
        finally:
            video.release()
        package.write(path, 'original/sample.mp4')
        package.write(path, 'output/tracking_result.mp4')
        package.writestr('processed_cells_demo.csv', 'task_id,frame,track_id\n')
        package.writestr('result.json', json.dumps({
            'task_id': 'demo', 'task_name': '测试', 'status': 'completed', 'model_name': 'test.pt',
            'total_frames': 3, 'video_duration': 1, 'tracking_data': [],
        }))
    return data.getvalue()


def exercise(url, root):
    http = requests.Session()
    http.trust_env = False

    def call(method, path, code=200, **kwargs):
        response = http.request(method, url + path, timeout=30, **kwargs)
        assert response.status_code == code, (path, response.status_code, response.text[:200])
        return response

    page = call('GET', 'storage').text
    for name in re.findall(r'(?:src|href)="/(assets/[^"]+)"', page):
        assert call('GET', name).content
    owner = {'username': 'smoke'}
    login = dict(owner, password='local-test')
    call('POST', 'api/register/', 201, json=login)
    call('POST', 'api/login/', json=login)
    assert call('GET', 'api/storage/', params=owner).json()['retention_days'] == 0

    def upload(content):
        return call('POST', 'api/import/', data=owner,
                    files={'file': ('task.zip', content, 'application/zip')}).json()['task_id']

    task = upload(sample(root))
    action = dict(owner, task_id=task, confirm=True)

    def manage(name):
        return call('POST', 'api/storage/', json=dict(action, action=name)).json()

    compact = manage('compact')['freed_bytes']
    assert compact > 0
    assert call('GET', f'api/frame/{task}/1/').content.startswith(b'\x89PNG')
    exported = call('GET', f'api/export-task-data/{task}/').content
    assert upload(exported) != task
    call('DELETE', f'api/delete/{task}/')
    manage('restore')
    call('DELETE', f'api/delete/{task}/')
    freed = manage('purge')['freed_bytes']
    remaining = call('GET', 'api/storage/', params=owner).json()
    assert freed > 0 and len(remaining['tasks']) == 1 and remaining['usage']['videos'] > 0
    call('POST', 'api/logout/', json={})
    call('GET', 'api/storage/', 401, params=owner)
    print(f'HTTP test passed. Compacted {compact} bytes, purged {freed} bytes, retained shared video.')


def main(folder):
    settings = json.loads((folder / 'current.json').read_text('utf-8-sig'))
    app = folder / 'releases' / settings['release']
    with tempfile.TemporaryDirectory(prefix='试用 验证') as directory:
        env = dict(os.environ, CELLTRACK_DATA_DIR=directory, CELLTRACK_FRONTEND_DIR=str(app / 'frontend/dist'),
                   PYTHONUTF8='1', PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
        proc = subprocess.Popen([settings['python'], '-s', '-B', 'launch_local.py', '--no-browser', '--port', '0'],
                                cwd=app / 'backend', env=env, stdout=subprocess.PIPE,
                                text=True, encoding='utf8')
        try:
            for line in proc.stdout:
                address = re.search(r'http://127\.0\.0\.1:\d+/', line)
                if address:
                    exercise(address[0], Path(directory))
                    return
            raise RuntimeError('Server did not report a loopback address.')
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)
            proc.stdout.close()


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
