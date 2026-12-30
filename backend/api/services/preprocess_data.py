import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, Optional, Tuple

from django.db import transaction

from ..models import Cell, Task


MIN_TRACK_FRAMES = 3
METRICS_VERSION = 2

# ==================== 1. 数据类定义 ====================

@dataclass
class RawDetection:
    """原始检测数据 - 对应 JSON 中的单条记录"""
    frame: int
    track_id: int
    bb_left: float
    bb_top: float
    bb_width: float
    bb_height: float
    conf: Optional[float]
    class_id: int
    visibility: float

@dataclass
class ProcessedCell:
    """处理后的细胞数据 - 对应 Cell 表的一条记录"""
    task_id: str
    frame: int
    track_id: int
    bb_left: float
    bb_top: float
    bb_width: float
    bb_height: float
    conf: Optional[float]
    class_id: int
    visibility: float
    area: float
    speed: float
    tracking_persistence: float
    metrics_json: Dict[str, Any]

# ==================== 2. 工具函数 ====================

def calculate_area(bb_width: float, bb_height: float) -> float:
    return bb_width * bb_height

def calculate_center(bb_left: float, bb_top: float, bb_width: float, bb_height: float) -> Dict[str, float]:
    return {
        'cx': bb_left + bb_width / 2,
        'cy': bb_top + bb_height / 2
    }

def calculate_shape_metrics(bb_width: float, bb_height: float, area: float) -> Dict[str, float]:
    perimeter = 2 * (bb_width + bb_height)
    aspect_ratio = bb_width / bb_height if bb_height > 0 else 0
    circularity = (4 * math.pi * area) / (perimeter ** 2) if perimeter > 0 else 0
    return {
        'perimeter': perimeter,
        'aspect_ratio': aspect_ratio,
        'circularity': circularity
    }

def calculate_motion_between_frames(prev: Dict, curr: Dict) -> Dict[str, float]:
    gap = curr['frame'] - prev['frame']
    if gap <= 0:
        raise ValueError('同一轨迹的帧号必须严格递增')
    prev_center = calculate_center(prev['bb_left'], prev['bb_top'], prev['bb_width'], prev['bb_height'])
    curr_center = calculate_center(curr['bb_left'], curr['bb_top'], curr['bb_width'], curr['bb_height'])
    dx = curr_center['cx'] - prev_center['cx']
    dy = curr_center['cy'] - prev_center['cy']
    distance = math.hypot(dx, dy)
    return {
        'frame_gap': gap,
        'vx': dx / gap,
        'vy': dy / gap,
        'distance': distance,
        'migration_speed': distance / gap,
    }

def calculate_tracking_persistence(total_frames: int, detected_frames: int) -> float:
    """
    计算持续追踪度
    公式: tracking_persistence = detected_frames / total_frames
    """
    return detected_frames / total_frames if total_frames > 0 else 0.0

def _finite_number(value):
    return type(value) in (float, int) and math.isfinite(value)


def parse_json_data(json_path: Path) -> Tuple[Dict, List[RawDetection], int]:
    """保留源字段。缺帧允许，缺少轨迹字段、重复帧或无效数值则拒绝发布。"""
    with json_path.open(encoding='utf-8') as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError('结果文件格式错误')
    total_frames = data.get('total_frames')
    if type(total_frames) is not int or total_frames <= 0:
        raise ValueError('任务缺少有效的总帧数')
    rows = data.get('tracking_data')
    if not isinstance(rows, list):
        raise ValueError('任务缺少 tracking_data 轨迹列表')
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError('轨迹记录格式错误')
    summary = data.get('summary') or {}
    if (not isinstance(summary, dict) or summary.get('总帧数', total_frames) != total_frames
            or summary.get('总检测记录数', len(rows)) != len(rows)):
        raise ValueError('任务记录数与原始摘要不一致')
    if not rows and (data.get('cell_count') or data.get('cells') or data.get('raw_cell_count')):
        raise ValueError('任务包含汇总信息但原始轨迹为空')

    # 旧跟踪器的 MOT 文件给每行固定写 1.0。未标明版本且全为 1 时，
    # 不将它解释为真实检测分数。原始导入包由导入流程另存。
    legacy_placeholder = not data.get('metrics_version') and all(row.get('conf') == 1 for row in rows)
    detections = []
    seen = set()
    for index, row in enumerate(rows, 1):
        frame = row.get('frame')
        track_id = row.get('track_id')
        if (type(frame) is not int or not 1 <= frame <= total_frames
                or type(track_id) is not int or track_id < 0):
            raise ValueError(f'第 {index} 条轨迹的帧号或编号无效')
        if (track_id, frame) in seen:
            raise ValueError(f'轨迹 {track_id} 的第 {frame} 帧重复')
        seen.add((track_id, frame))
        if (not all(_finite_number(row.get(key)) for key in ('bb_left', 'bb_top', 'bb_width', 'bb_height'))
                or row['bb_width'] <= 0 or row['bb_height'] <= 0):
            raise ValueError(f'第 {index} 条轨迹的外接框无效')
        conf = None if legacy_placeholder else row.get('conf')
        if conf is not None and (not _finite_number(conf) or not 0 <= conf <= 1):
            raise ValueError(f'第 {index} 条轨迹的置信度无效')
        row['conf'] = conf
        detections.append(RawDetection(
            frame=frame,
            track_id=track_id,
            bb_left=row['bb_left'],
            bb_top=row['bb_top'],
            bb_width=row['bb_width'],
            bb_height=row['bb_height'],
            conf=conf,
            class_id=row.get('class', 0),
            visibility=row.get('visibility', 1.0),
        ))
    return data, detections, total_frames

# 添加角度归一化
def normalize_angle(angle):
    """将角度归一化到[-π, π]区间"""
    while angle > math.pi:
        angle -= 2 * math.pi
    while angle < -math.pi:
        angle += 2 * math.pi
    return angle

def process_all_detections(
    detections: List[RawDetection], task_id: str, total_frames: int,
) -> List[ProcessedCell]:
    """同一批明细用于数据库、CSV、JSON，按实际观测次数过滤短轨迹。"""
    track_groups = defaultdict(list)
    for det in detections:
        track_groups[det.track_id].append(det)

    processed_cells = []
    for track_id in sorted(track_groups):
        trajectory = track_groups[track_id]
        if len(trajectory) < MIN_TRACK_FRAMES:
            continue

        trajectory.sort(key=lambda x: x.frame)
        tracking_persistence = calculate_tracking_persistence(total_frames, len(trajectory))
        initial_area = calculate_area(trajectory[0].bb_width, trajectory[0].bb_height)

        for i, det in enumerate(trajectory):
            area = calculate_area(det.bb_width, det.bb_height)
            center = calculate_center(det.bb_left, det.bb_top, det.bb_width, det.bb_height)
            shape_metrics = calculate_shape_metrics(det.bb_width, det.bb_height, area)

            # 首次观测没有前一帧。保留 0 以兼容逐帧绘图，均值只使用后续观测。
            motion = {
                'frame_gap': 0,
                'vx': 0.0,
                'vy': 0.0,
                'distance': 0.0,
                'migration_speed': 0.0,
                'mean_square_displacement': 0.0,
                'turning_angle': 0.0,
                'persistence_index': tracking_persistence
            }
            if i > 0:
                prev_det = trajectory[i - 1]
                motion.update(calculate_motion_between_frames(vars(prev_det), vars(det)))
                # 沿用历史定义：相邻观测间外接框左上角位移的平方。
                motion['mean_square_displacement'] = (
                    (det.bb_left - prev_det.bb_left) ** 2 + (det.bb_top - prev_det.bb_top) ** 2
                )
                if i >= 2:
                    previous = processed_cells[-1].metrics_json['motion']
                    angle_diff = math.atan2(motion['vy'], motion['vx']) - math.atan2(previous['vy'], previous['vx'])
                    motion['turning_angle'] = normalize_angle(angle_diff)

            metrics_json = {
                'metrics_version': METRICS_VERSION,
                'geometry': 'bounding_box',
                'bbox': {
                    'left': det.bb_left,
                    'top': det.bb_top,
                    'width': det.bb_width,
                    'height': det.bb_height
                },
                'center': center,
                'shape': {
                    'perimeter': shape_metrics['perimeter'],
                    'circularity': shape_metrics['circularity'],
                    'circularity_increment': 0.0,  
                    'aspect_ratio': shape_metrics['aspect_ratio'],
                    'shape_change_rate': 0.0,  
                    'spreading_index': area / initial_area if initial_area > 0 else 1.0,
                    'protrusion_activity_index': 0.0  
                },
                'motion': motion,
                'visibility': det.visibility,
                'cell_class': det.class_id,
                'confidence': det.conf
            }

            if i > 0:
                prev_area = calculate_area(prev_det.bb_width, prev_det.bb_height)
                prev_shape_metrics = calculate_shape_metrics(prev_det.bb_width, prev_det.bb_height, prev_area)
                # 计算突起活动指数（相对变化率）
                if prev_shape_metrics['perimeter'] > 0:
                    protrusion_index = (shape_metrics['perimeter'] - prev_shape_metrics['perimeter']) / prev_shape_metrics['perimeter']
                else:
                    protrusion_index = 0.0

                metrics_json['shape'].update({
                    'circularity_increment': shape_metrics['circularity'] - prev_shape_metrics['circularity'],
                    'shape_change_rate': (area - prev_area) / prev_area if prev_area > 0 else 0.0,
                    'protrusion_activity_index': protrusion_index
                })

            processed_cells.append(ProcessedCell(
                task_id=task_id,
                frame=det.frame,
                track_id=det.track_id,
                bb_left=det.bb_left,
                bb_top=det.bb_top,
                bb_width=det.bb_width,
                bb_height=det.bb_height,
                conf=det.conf,
                class_id=det.class_id,
                visibility=det.visibility,
                area=area,
                speed=motion['migration_speed'],
                tracking_persistence=tracking_persistence,
                metrics_json=metrics_json
            ))

    return processed_cells


def build_track_summaries(cells: List[ProcessedCell]) -> list:
    """从已过滤、排序的明细生成页面数据，不再以第二套公式从原始记录重算。"""
    tracks = defaultdict(list)
    for cell in cells:
        tracks[cell.track_id].append(cell)

    summaries = []
    for track_id, observations in tracks.items():
        n = len(observations)
        scores = [cell.conf for cell in observations if cell.conf is not None]
        frames = []
        for cell in observations:
            center = cell.metrics_json['center']
            motion = cell.metrics_json['motion']
            frames.append({
                'frame_number': cell.frame,
                'position': {'x': center['cx'], 'y': center['cy']},
                'area': cell.area,
                'velocity': {'vx': motion['vx'], 'vy': motion['vy'], 'speed': cell.speed},
                'bounding_box': {
                    'x': cell.bb_left, 'y': cell.bb_top,
                    'width': cell.bb_width, 'height': cell.bb_height,
                },
            })
        summaries.append({
            'cell_id': str(track_id),
            'first_frame': observations[0].frame,
            'last_frame': observations[-1].frame,
            'frame_count': n,
            'avg_width': sum(cell.bb_width for cell in observations) / n,
            'avg_height': sum(cell.bb_height for cell in observations) / n,
            'avg_conf': sum(scores) / len(scores) if scores else None,
            'avg_velocity': sum(cell.speed for cell in observations[1:]) / (n - 1),
            'frames': frames,
        })
    return summaries


def save_to_database(task_id: str, cells: List[ProcessedCell]):
    """在调用方的事务内锁定一次任务，重试只替换本任务的活动明细。"""
    task = Task.objects.select_for_update().get(task_id=task_id)
    Cell.objects.filter(task=task).delete()
    for start in range(0, len(cells), 500):
        batch = []
        for cell in cells[start:start + 500]:
            fields = vars(cell).copy()
            del fields['task_id']  # ProcessedCell 使用公开任务编号，外键使用数据库主键。
            batch.append(Cell(task=task, **fields))
        Cell.objects.bulk_create(batch)
    if Cell.objects.filter(task=task).count() != len(cells):
        raise RuntimeError("写入的明细数量与预期不符")

def save_to_csv(cells: List[ProcessedCell], output_path: Path):
    """
    将处理后的细胞数据保存为 CSV 文件。

    参数:
        cells: 处理后的细胞数据列表。
        output_path: CSV 文件的保存路径。
    """
    with open(output_path, mode='w', newline='', encoding='utf-8') as csvfile:
        fieldnames = [
            'task_id', 'frame', 'track_id', 'bb_left', 'bb_top', 'bb_width', 'bb_height',
            'conf', 'class_id', 'visibility', 'area', 'speed', 'tracking_persistence',
            'bbox_left', 'bbox_top', 'bbox_width', 'bbox_height',
            'center_cx', 'center_cy',
            'shape_perimeter', 'shape_circularity', 'shape_circularity_increment',
            'shape_aspect_ratio', 'shape_shape_change_rate', 'shape_spreading_index',
            'shape_protrusion_activity_index',
            'motion_vx', 'motion_vy', 'motion_distance', 'motion_migration_speed',
            'motion_mean_square_displacement', 'motion_turning_angle', 'motion_persistence_index',
            'motion_frame_gap', 'metrics_version', 'geometry', 'area_unit', 'speed_unit',
        ]

        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()

        for cell in cells:
            row = {
                'task_id': cell.task_id,
                'frame': cell.frame,
                'track_id': cell.track_id,
                'bb_left': cell.bb_left,
                'bb_top': cell.bb_top,
                'bb_width': cell.bb_width,
                'bb_height': cell.bb_height,
                'conf': cell.conf,
                'class_id': cell.class_id,
                'visibility': cell.visibility,
                'area': cell.area,
                'speed': cell.speed,
                'tracking_persistence': cell.tracking_persistence,
                'bbox_left': cell.metrics_json['bbox']['left'],
                'bbox_top': cell.metrics_json['bbox']['top'],
                'bbox_width': cell.metrics_json['bbox']['width'],
                'bbox_height': cell.metrics_json['bbox']['height'],
                'center_cx': cell.metrics_json['center']['cx'],
                'center_cy': cell.metrics_json['center']['cy'],
                'shape_perimeter': cell.metrics_json['shape']['perimeter'],
                'shape_circularity': cell.metrics_json['shape']['circularity'],
                'shape_circularity_increment': cell.metrics_json['shape']['circularity_increment'],
                'shape_aspect_ratio': cell.metrics_json['shape']['aspect_ratio'],
                'shape_shape_change_rate': cell.metrics_json['shape']['shape_change_rate'],
                'shape_spreading_index': cell.metrics_json['shape']['spreading_index'],
                'shape_protrusion_activity_index': cell.metrics_json['shape']['protrusion_activity_index'],
                'motion_vx': cell.metrics_json['motion']['vx'],
                'motion_vy': cell.metrics_json['motion']['vy'],
                'motion_distance': cell.metrics_json['motion']['distance'],
                'motion_migration_speed': cell.metrics_json['motion']['migration_speed'],
                'motion_mean_square_displacement': cell.metrics_json['motion']['mean_square_displacement'],
                'motion_turning_angle': cell.metrics_json['motion']['turning_angle'],
                'motion_persistence_index': cell.metrics_json['motion']['persistence_index'],
                'motion_frame_gap': cell.metrics_json['motion']['frame_gap'],
                'metrics_version': METRICS_VERSION,
                'geometry': 'bounding_box',
                'area_unit': 'px^2',
                'speed_unit': 'px/frame',
            }
            writer.writerow(row)

def _check_csv(csv_path: Path, cells: List[ProcessedCell]):
    with csv_path.open(encoding='utf-8', newline='') as stream:
        rows = csv.DictReader(stream)
        if not {'task_id', 'frame', 'track_id', 'speed', 'speed_unit', 'conf', 'geometry'}.issubset(rows.fieldnames or []):
            raise ValueError('CSV 缺少必要字段')
        for cell in cells:
            row = next(rows, None)
            if (not row or row['task_id'] != cell.task_id or row['frame'] != str(cell.frame)
                    or row['track_id'] != str(cell.track_id) or row['speed_unit'] != 'px/frame'):
                raise ValueError('CSV 明细缺失或与分析结果不一致')
        if next(rows, None) is not None:
            raise ValueError('CSV 包含多余的明细行')


def _publish_results(json_path: Path, result: dict, cells: List[ProcessedCell]):
    """同目录暂存后逐一替换，写入/提交失败时恢复已替换的文件。"""
    task_id = result['task_id']
    csv_path = json_path.with_name(f'processed_cells_{task_id}.csv')
    with TemporaryDirectory(dir=json_path.parent) as directory:
        staging = Path(directory)
        save_to_csv(cells, staging / csv_path.name)
        _check_csv(staging / csv_path.name, cells)
        with (staging / json_path.name).open('w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, allow_nan=False)

        previous = {}
        try:
            with transaction.atomic():
                save_to_database(task_id, cells)
                # 最后发布 JSON，确保此前下载读不到“完成”的新摘要。
                for destination in (csv_path, json_path):
                    if destination.exists():
                        if not destination.is_file():
                            raise ValueError(f'结果文件被同名目录占用: {destination.name}')
                        previous[destination] = destination.replace(staging / (destination.name + '.bak'))
                    else:
                        previous[destination] = None
                    (staging / destination.name).replace(destination)
        except Exception:
            for destination, backup in previous.items():
                if backup is None:
                    destination.unlink(missing_ok=True)
                else:
                    backup.replace(destination)
            raise


def process_and_save(json_path: Path, task_id: str) -> dict:
    """处理新任务或导入副本，返回与 result.json 一致的最终结果。"""
    data, detections, total_frames = parse_json_data(json_path)
    if data.get('task_id') != task_id:
        raise ValueError("结果中的任务编号与保存目标不一致")
    cells = process_all_detections(detections, task_id, total_frames)
    summaries = build_track_summaries(cells)
    data.update({
        'cells': summaries,
        'cell_count': len(summaries),
        'raw_cell_count': len({det.track_id for det in detections}),
        'row_count': len(cells),
        'metrics_version': METRICS_VERSION,
        'metrics_definition': {
            'min_track_frames': MIN_TRACK_FRAMES,
            'tracking_data': 'raw',
            'cells': 'filtered',
            'geometry': 'bounding_box',
            'area_unit': 'px^2',
            'perimeter_unit': 'px',
            'speed_unit': 'px/frame',
            'speed': 'center_distance / frame_gap',
            'avg_velocity': 'mean excluding first observation',
            'confidence': 'null when unavailable',
        },
        'status': 'completed',
        'progress': 100,
    })
    _publish_results(json_path, data, cells)
    return data


if __name__ == "__main__":
    json_file_path = Path(__file__).parent / 'temp_files' / 'result.json'

    if json_file_path.exists():
        process_and_save(json_file_path, task_id="example_task_id")
    else:
        print(f"文件不存在: {json_file_path}")
