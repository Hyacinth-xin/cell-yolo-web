"""
视频处理服务
将上传的视频分解为帧，调用 YOLO 模型进行细胞分割和追踪，返回 JSON 结果
"""

import os
from collections import deque
import cv2
import json
import sys
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional, Dict, Any, Tuple
from datetime import datetime
from .preprocess_data import process_and_save
from ..models import Task
from .storage import mark_task_directory, sha256_file


# 线程标识辅助函数
def get_thread_prefix(task_id: str = None):
    """获取线程标识前缀，格式: [task_id|T线程ID] 或 [T线程ID]（带颜色）"""
    thread_id = f"T{threading.current_thread().ident}"
    # ANSI 颜色码
    BLUE = '\033[94m'      # 亮蓝色
    CYAN = '\033[96m'      # 青色
    RESET = '\033[0m'      # 重置颜色

    if task_id:
        return f"{BLUE}[{task_id}|{CYAN}{thread_id}{BLUE}]{RESET}"
    return f"{BLUE}[{CYAN}{thread_id}{BLUE}]{RESET}"

# 添加模型路径到 sys.path
# 从 web/backend/api/services/video_processor.py 到 backend 目录需要 3 个 parent
BACKEND_DIR = Path(__file__).parent.parent.parent
MODEL_DIR = BACKEND_DIR / 'models'
YOLO_SOURCE_DIR = BACKEND_DIR  # YOLO 源码在 backend 目录下
MODEL_NAME = 'best_split.pt' # 选择模型名称，从models文件夹挑选

# 添加 backend 目录到 sys.path，以便导入 ultralytics
sys.path.insert(0, str(YOLO_SOURCE_DIR))


class VideoProcessor:
    """视频处理器"""

    def __init__(self, model_path: str, output_base_dir: str):
        self.model_path = model_path
        self.output_base_dir = Path(output_base_dir)
        self.output_base_dir.mkdir(parents=True, exist_ok=True)

    def extract_frames(self, video_path: str, output_dir: Path, progress_callback: Optional[Callable[[int, int], None]] = None) -> Tuple[int, float]:
        """
        将视频分解为帧图像

        Args:
            video_path: 视频文件路径
            output_dir: 输出目录
            progress_callback: 进度回调函数 (current_frame, total_frames)

        Returns:
            (提取的帧数, 视频时长秒数)
        """
        cap = cv2.VideoCapture(video_path)
        try:
            if not cap.isOpened():
                raise ValueError(f"无法打开视频文件: {video_path}")
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            video_fps = cap.get(cv2.CAP_PROP_FPS)
            output_dir.mkdir(parents=True, exist_ok=True)
            frame_count = 0
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                frame_filename = output_dir / f"t{frame_count:04d}.png"
                if not cv2.imwrite(str(frame_filename), frame):
                    raise OSError(f"无法写入第 {frame_count + 1} 帧，请检查磁盘空间。")
                frame_count += 1
                if progress_callback:
                    progress_callback(frame_count, total_frames)
            if frame_count == 0:
                raise ValueError("视频未能解码出有效帧。")
            if total_frames > 0 and frame_count < total_frames:
                raise ValueError(f"视频解码提前结束，只读取到 {frame_count}/{total_frames} 帧。")
            return frame_count, frame_count / video_fps if video_fps > 0 else 0
        finally:
            cap.release()

    @staticmethod
    def _check_video(path: Path, total_frames: int):
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened() or not cap.read()[0]:
                raise ValueError('缺少可读取的标注视频。')
            if int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) != total_frames:
                raise ValueError('标注视频帧数与输入不一致。')
        finally:
            cap.release()

    def process_video(
        self,
        video_path: str,
        task_id: str,
        conf: float = 0.3,
        imgsz: int = 1024,
        fps: int = 10,
        model_path: str = None,
        progress_callback: Optional[Callable[[str, int, Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        处理视频：分解帧 -> 调用模型 -> 生成 JSON 结果

        Args:
            video_path: 视频文件路径
            task_id: 任务ID
            conf: 置信度阈值
            imgsz: 图像尺寸
            fps: 输出视频帧率
            model_path: 模型完整路径
            progress_callback: 进度回调函数 (stage, progress, data)

        Returns:
            处理结果 JSON
        """
        model_path = model_path or self.model_path or str(MODEL_DIR / MODEL_NAME)
        task_dir = self.output_base_dir / 'tasks' / task_id
        # 一项任务独占一个新目录，不把以前运行留下的产物当成本次结果。
        task_dir.mkdir(parents=True, exist_ok=False)
        mark_task_directory(Task.objects.get(task_id=task_id), task_dir)
        model_name = Path(model_path).name
        video_hash = sha256_file(Path(video_path))
        model_hash = sha256_file(Path(model_path))

        # 阶段1: 分解视频为帧
        if progress_callback:
            progress_callback('extracting', 0, {'message': '开始分解视频...'})

        frames_dir = task_dir / 'frames'
        total_frames, video_duration = self.extract_frames(
            video_path,
            frames_dir,
            progress_callback=lambda current, total: progress_callback(
                'extracting',
                int(current / total * 100) if total > 0 else 0,
                {'message': f'分解帧 {current}/{total}', 'current_frame': current, 'total_frames': total}
            ) if progress_callback else None
        )

        if progress_callback:
            progress_callback('extracting', 100, {'message': f'视频分解完成，共 {total_frames} 帧'})

        # 阶段2: 调用 convert_results.py
        if progress_callback:
            progress_callback('processing', 0, {'message': '开始 YOLO 推理和追踪...'})

        # 构建输出目录
        output_dir = task_dir / 'output'
        output_dir.mkdir(parents=True, exist_ok=True)

        # 构建命令
        convert_script = Path(__file__).parent / 'convert_results.py'
        cmd = [
            sys.executable,
            str(convert_script),
            '--model', model_path,
            '--source', str(frames_dir),
            '--output', str(output_dir),
            '--conf', str(conf),
            '--imgsz', str(imgsz),
            '--fps', str(fps),
            '--task_id', task_id
        ]

        # 运行命令
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            env={**os.environ, 'PYTHONUTF8': '1'},
            cwd=str(YOLO_SOURCE_DIR)
        )

        # 读取输出以更新进度
        output_lines = deque(maxlen=50)
        try:
            for raw_line in process.stdout:
                line = raw_line.strip()
                output_lines.append(line)
                if not line.startswith("PROGRESS:"):
                    print(f"{get_thread_prefix(task_id)} [YOLO] {line}")
                    continue
                try:
                    frame_info, percent = line.partition(':')[2].split('|')
                    current, expected = map(int, frame_info.split('/'))
                    percent = int(percent)
                except ValueError:
                    continue
                if progress_callback:
                    progress_callback('processing', percent, {
                        'message': f'处理帧 {current}/{expected}',
                        'current_frame': current, 'total_frames': expected,
                    })
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()

        if process.returncode != 0:
            raise RuntimeError("视频处理失败: " + "\n".join(output_lines))

        self._check_video(output_dir / 'tracking_result.mp4', total_frames)
        if progress_callback:
            progress_callback('packaging', 0, {'message': '生成分析结果...'})
        self._generate_json_result(
            task_id, output_dir, total_frames, video_duration, video_path, model_name,
            parameters={'conf': conf, 'imgsz': imgsz, 'fps': fps},
            video_sha256=video_hash, model_sha256=model_hash,
        )
        if progress_callback:
            progress_callback('data_processing', 0, {'message': '校验明细并保存...'})
        # 不吞掉预处理、入库或写文件错误。由调用者统一提交任务终态。
        return process_and_save(task_dir / 'result.json', task_id=task_id)

    def _generate_json_result(
        self,
        task_id: str,
        output_dir: Path,
        total_frames: int,
        video_duration: float,
        video_path: str,
        model_name: str,
        progress_callback: Optional[Callable[[int], None]] = None,
        *,
        parameters: Optional[Dict[str, Any]] = None,
        video_sha256: Optional[str] = None,
        model_sha256: Optional[str] = None,
    ) -> Dict[str, Any]:
        """汇集原始输出。process_and_save 统一计算明细和汇总后才发布完成状态。"""
        summary = self._parse_summary(output_dir / 'tracking_summary.txt')
        if total_frames <= 0 or summary.get('总帧数', total_frames) != total_frames:
            raise ValueError("视频帧数无效或与处理摘要不一致")

        tracking_data = self._parse_mot_file(output_dir / 'tracking_results_mot.txt')
        if summary.get('总检测记录数', len(tracking_data)) != len(tracking_data):
            raise ValueError("轨迹记录数与处理摘要不一致")

        result = {
            'task_id': task_id,
            'status': 'processing',
            'total_frames': total_frames,
            'video_duration': video_duration,
            'model_name': model_name,
            'parameters': parameters or {},
            'video_sha256': video_sha256,
            'model_sha256': model_sha256,
            'annotated_video_path': str(output_dir / 'tracking_result.mp4'),
            'annotated_video_url': f"/api/video/{task_id}/",
            'original_video_path': video_path,
            'created_at': datetime.now().astimezone().isoformat(),
            'summary': summary,
            'tracking_data': tracking_data,
            'frame_labels': self._parse_labels(output_dir / 'labels'),
        }
        json_path = output_dir.parent / 'result.json'
        with json_path.open('w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, allow_nan=False)

        if progress_callback:
            progress_callback(100)
        return result

    def _parse_summary(self, summary_path: Path) -> Dict[str, Any]:
        """解析 tracking_summary.txt"""
        if not summary_path.exists():
            return {}

        summary = {}
        with open(summary_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        for line in lines:
            line = line.strip()
            if not line or line.startswith('-'):
                continue

            if ':' in line:
                key, value = line.split(':', 1)
                key = key.strip()
                value = value.strip()

                # 尝试转换为数字
                if '(' in value:
                    # 复杂值，保留字符串
                    summary[key] = value
                elif value.isdigit():
                    summary[key] = int(value)
                elif value.replace('.', '').isdigit():
                    summary[key] = float(value)
                else:
                    summary[key] = value

        return summary

    def _parse_mot_file(self, mot_path: Path) -> list:
        """完整处理但没有检出时，MOT 文件中仍应有格式声明。"""
        tracking_data = []
        has_header = False
        with mot_path.open(encoding='utf-8') as f:
            for line_number, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                if line.startswith('#'):
                    if line.startswith('# MOT format:'):
                        has_header = True
                    continue

                parts = line.split(',')
                if len(parts) != 9:
                    raise ValueError(f"轨迹文件第 {line_number} 行字段数不正确")
                tracking_data.append({
                    'frame': int(parts[0]),
                    'track_id': int(parts[1]),
                    'bb_left': float(parts[2]),
                    'bb_top': float(parts[3]),
                    'bb_width': float(parts[4]),
                    'bb_height': float(parts[5]),
                    'conf': float(parts[6]) if parts[6].strip() else None,
                    'class': int(parts[7]),
                    'visibility': float(parts[8])
                })
        if not tracking_data and not has_header:
            raise ValueError("未生成有效的轨迹文件")
        return tracking_data

    def _parse_labels(self, labels_dir: Path) -> Dict[str, list]:
        """解析每帧的 label 文件"""
        if not labels_dir.exists():
            return {}

        frame_labels = {}

        for label_file in labels_dir.glob('*.txt'):
            frame_name = label_file.stem
            labels = []

            with open(label_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            for line in lines:
                line = line.strip()
                if line:
                    parts = line.split()
                    if len(parts) >= 6:
                        labels.append({
                            'track_id': int(parts[0]),
                            'class': int(parts[1]),
                            'x_center': float(parts[2]),
                            'y_center': float(parts[3]),
                            'width': float(parts[4]),
                            'height': float(parts[5])
                        })

            frame_labels[frame_name] = labels

        return frame_labels
