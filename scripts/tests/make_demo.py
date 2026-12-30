"""Generate a model-free import package and matching MP4 in build/test-data."""
import csv
import hashlib
import io
import json
import math
import tempfile
import zipfile
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / 'build' / 'test-data'
NAME = 'CellTrack-Demo-60f'
TASK = 'synthetic-60'
WIDTH, HEIGHT, SIDE = 1024, 576, 64
COUNT, FPS = 60, 10
X0, Y0, DX, DY = 158, 435, 12, -5
SPEED = math.hypot(DX, DY)
WHITE, MINT, GOLD = (248, 245, 240), (198, 227, 90), (95, 193, 255)  # BGR


def center(index):
    return X0 + DX * index, Y0 + DY * index


def render(index, tracked):
    """The displayed frame and MOT rows are one-based. PNG file names start at zero."""
    x, y = center(index)
    frame = np.full((HEIGHT, WIDTH, 3), (35, 22, 12), dtype=np.uint8)
    frame[96:496:64, :] = (57, 40, 26)
    frame[80:496, ::64] = (57, 40, 26)
    frame[:80] = frame[496:] = (50, 33, 19)

    def text(label, pos, scale, color=WHITE, thickness=2):
        cv2.putText(frame, label, pos, cv2.FONT_HERSHEY_DUPLEX, scale, color, thickness, cv2.LINE_AA)

    accent = GOLD if tracked else MINT
    frame[23:57, 28:35] = accent
    text('TRACKED' if tracked else 'ORIGINAL', (51, 52), 1.05, accent)
    text(f'FRAME  {index + 1:02d} / {COUNT}', (321, 55), 1.35)
    text(f'{index / FPS:.1f} s', (867, 52), 1.05)
    left, top = x - SIDE // 2, y - SIDE // 2
    frame[top:top + SIDE, left:left + SIDE] = MINT
    if tracked:
        cv2.rectangle(frame, (left - 2, top - 2), (left + SIDE + 1, top + SIDE + 1), GOLD, 3)
        cv2.line(frame, center(0), (x, y), GOLD, 3, cv2.LINE_AA)
        for step in range(0, index + 1, FPS):
            cv2.circle(frame, center(step), 5, WHITE, -1, cv2.LINE_AA)
        cv2.drawMarker(frame, (x, y), (50, 33, 19), cv2.MARKER_CROSS, 19, 3)
        text('ID 1', (x + 47, y + 9), 0.95, GOLD)

    text(f'{FPS} FPS', (32, 538), 0.85)
    text('SYNTHETIC', (430, 538), 0.85)
    text(f'X {x}   Y {y}', (752, 538), 0.85)
    for step in range(COUNT):
        start = 32 + 16 * step
        frame[555:562, start:start + 13] = accent if step <= index else (96, 73, 51)
    return frame


def encode(path, tracked):
    writer = imageio_ffmpeg.write_frames(
        str(path), (WIDTH, HEIGHT), fps=FPS, codec='libx264', pix_fmt_in='bgr24',
        pix_fmt_out='yuv420p', quality=None, output_params=['-crf', '14', '-g', str(FPS), '-movflags', '+faststart'])
    try:
        writer.send(None)
        for index in range(COUNT):
            writer.send(render(index, tracked))
    finally:
        writer.close()


def add_frames(archive, path, folder):
    # Decode the final MP4 so preview pixels can be compared exactly before and after compaction.
    stream = cv2.VideoCapture(str(path))
    try:
        if not stream.isOpened() or stream.get(cv2.CAP_PROP_FPS) != FPS:
            raise ValueError(f'Unexpected video format in {path.name}')
        for index in range(COUNT):
            ok, image = stream.read()
            if not ok or image.shape != (HEIGHT, WIDTH, 3):
                raise ValueError(f'Bad frame {index} in {path.name}')
            ok, png = cv2.imencode('.png', image, [cv2.IMWRITE_PNG_COMPRESSION, 3])
            if not ok:
                raise ValueError(f'Cannot encode PNG {index}')
            archive.writestr(f'{folder}/t{index:04d}.png', png.tobytes())
        if stream.read()[0]:
            raise ValueError(f'Unexpected extra frame in {path.name}')
    finally:
        stream.release()


def metadata(archive):
    detections, labels = [], {}
    mot = ['# MOT format: frame, track_id, bb_left, bb_top, bb_width, bb_height, conf, class, visibility']
    output = io.StringIO()
    rows = csv.writer(output)
    rows.writerow(['task_id', 'frame', 'track_id', 'bb_left', 'bb_top', 'bb_width', 'bb_height',
                   'conf', 'class_id', 'visibility', 'area', 'speed', 'tracking_persistence',
                   'center_cx', 'center_cy', 'motion_vx', 'motion_vy', 'area_unit', 'speed_unit'])
    for index in range(COUNT):
        x, y = center(index)
        left, top = x - SIDE // 2, y - SIDE // 2
        detections.append({'frame': index + 1, 'track_id': 1, 'bb_left': left, 'bb_top': top,
                           'bb_width': SIDE, 'bb_height': SIDE, 'conf': None, 'class': 0, 'visibility': 1})
        mot.append(f'{index + 1},1,{left},{top},{SIDE},{SIDE},,0,1')
        rows.writerow([TASK, index + 1, 1, left, top, SIDE, SIDE, '', 0, 1, SIDE * SIDE, SPEED if index else 0,
                       1, x, y, DX if index else 0, DY if index else 0, 'px^2', 'px/frame'])
        key = f't{index:04d}'
        label = {'track_id': 1, 'class': 0, 'x_center': x / WIDTH, 'y_center': y / HEIGHT,
                 'width': SIDE / WIDTH, 'height': SIDE / HEIGHT}
        labels[key] = [label]
        archive.writestr(f'output/labels/{key}.txt', ' '.join(map(str, label.values())) + '\n')
    summary = {'总帧数': COUNT, '总检测记录数': COUNT, '唯一轨迹数 (unique track IDs)': 1}
    archive.writestr('output/tracking_results_mot.txt', '\n'.join(mot) + '\n')
    archive.writestr('output/tracking_summary.txt', ''.join(f'{k}: {v}\n' for k, v in summary.items()))
    return {'tracking_data': detections, 'frame_labels': labels, 'summary': summary}, output.getvalue().encode()


def write_test_kit():
    """Keep the task ZIP intact so testers can import it directly after unpacking the kit."""
    guide = (ROOT / 'docs/windows.md').read_text('utf-8')
    with tempfile.TemporaryDirectory(dir=DEST) as directory:
        kit = Path(directory) / 'CellTrack-QA-60f.zip'
        with zipfile.ZipFile(kit, 'w') as archive:
            archive.write(ROOT / 'docs/手工测试清单.html', '手工测试清单.html')
            archive.writestr('安装与启动说明.txt', guide.replace('**', '').replace('`', '').encode('utf-8-sig'))
            for ext in ('.zip', '.mp4'):
                archive.write(DEST / (NAME + ext), NAME + ext)
        print(kit.replace(DEST / kit.name))


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DEST) as directory:
        original = Path(directory) / f'{NAME}.mp4'
        annotated = Path(directory) / 'tracking_result.mp4'
        package = Path(directory) / f'{NAME}.zip'
        encode(original, False)
        encode(annotated, True)
        with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as archive:
            add_frames(archive, original, 'frames')
            add_frames(archive, annotated, 'output')
            result, table = metadata(archive)
            source = original.read_bytes()
            shared = dict(task_id=TASK, task_name='匀速方块 · 60 帧合成测试', parameters={'fps': FPS})
            result.update(shared, status='completed', model_name='合成轨迹', total_frames=COUNT,
                          video_duration=COUNT / FPS, video_sha256=hashlib.sha256(source).hexdigest())
            files = {f'original/{original.name}': source, 'output/tracking_result.mp4': annotated.read_bytes(),
                     f'processed_cells_{TASK}.csv': table, 'result.json': json.dumps(result, ensure_ascii=False).encode()}
            hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
            for name, data in files.items():
                archive.writestr(name, data)
            manifest = dict(shared, version=1, video_name=original.name, sha256=hashes)
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
        for item in (original, package):
            path = item.replace(DEST / item.name)
            print(f'{path} ({path.stat().st_size:,} bytes)')
    write_test_kit()


if __name__ == '__main__':
    main()
