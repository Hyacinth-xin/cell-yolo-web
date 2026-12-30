"""
数据访问与可视化视图

提供标注视频访问、帧图片获取、数据导出/导入、细胞数据查询、3D轨迹图生成等功能。
"""

import io
import json
import shutil
import tempfile
import uuid
import zipfile
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from django.db import transaction
from django.http import FileResponse, HttpResponse, HttpResponseNotFound, JsonResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import Cell, ModelFile, Task, TaskStatus, User, Video
from ..services.cleanup import FRAME, validate_video
from ..services.preprocess_data import process_and_save
from ..services.storage import OWNER_FILE, FileConflict, mark_task_directory, sha256_file


@api_view(['GET'])
def test_api(request):
    """测试接口"""
    return Response({
        'message': 'Django + Vue 前后端分离项目已启动！',
        'status': 'success'
    }, status=status.HTTP_200_OK)


class AnnotatedVideoView(APIView):
    def get(self, request, task_id):
        try:
            task = _completed_task(task_id)
            if not task.annotated_video_name:
                return HttpResponseNotFound('任务未提供标注视频')
            path = Path(task.user.output_base_path) / 'tasks' / task.task_id / 'output' / task.annotated_video_name
            return FileResponse(path.open('rb'), content_type='video/mp4')
        except (Task.DoesNotExist, FileNotFoundError):
            return HttpResponseNotFound('任务尚未完成或标注视频不存在')


def _read_position(cap, path, number):
    """读取从 0 开始的视频帧。定位不可靠时从头计数，避免返回附近的关键帧。"""
    if not path.is_file():
        return None
    try:
        if not cap.open(str(path)):
            return None
        if number:
            if cap.set(cv2.CAP_PROP_POS_FRAMES, number) and cap.get(cv2.CAP_PROP_POS_FRAMES) == number:
                ok, frame = cap.read()
                # OpenCV 的位置指向下次读取的帧。
                if ok and cap.get(cv2.CAP_PROP_POS_FRAMES) == number + 1:
                    return frame
            if not cap.open(str(path)):
                return None
            for _ in range(number):
                if not cap.grab():
                    return None
        ok, frame = cap.read()
        return frame if ok else None
    except cv2.error:
        return None


def _video_frame(path, number):
    cap = cv2.VideoCapture()
    try:
        return _read_position(cap, path, number)
    finally:
        cap.release()


def _compact_frame(task, root, number):
    state = getattr(task, 'taskstatus', None)
    total = (state and state.total_frames) or task.video.total_frames
    if number < 0 or number >= (total or 2147483647):
        return None
    paths = []
    if task.annotated_video_name:
        paths.append(root / 'output' / task.annotated_video_name)
    paths.append(Path(task.user.output_base_path) / task.video.video_path)
    for path in paths:
        frame = _video_frame(path, number)
        if frame is not None:
            ok, encoded = cv2.imencode('.png', frame)
            if ok:
                return HttpResponse(encoded.tobytes(), content_type='image/png')
    return None


def _preview_png(image):
    # Avoid encoding three identical channels on grayscale microscopy clips.
    if image.ndim == 3 and image.shape[2] == 3:
        blue = cv2.extractChannel(image, 0)
        if (np.array_equal(blue, cv2.extractChannel(image, 1)) and
                np.array_equal(blue, cv2.extractChannel(image, 2))):
            image = blue
    ok, encoded = cv2.imencode('.png', image)
    return encoded.tobytes() if ok else None


def _video_preview(video, number, count):
    """One seek for a bounded run of consecutive PNGs. Never retain an open video."""
    cap = cv2.VideoCapture()
    parts = []
    try:
        image = _read_position(cap, video, number)
        for offset in range(count):
            if offset:
                ok, image = cap.read()
                if not ok or cap.get(cv2.CAP_PROP_POS_FRAMES) != number + offset + 1:
                    break
            if image is None:
                break
            png = _preview_png(image)
            if not png:
                break
            parts.append(png)
            if sum(map(len, parts)) >= 12 * 1024 * 1024:
                break
    except cv2.error:
        pass
    finally:
        cap.release()
    if not parts:
        return HttpResponseNotFound('无法读取指定视频帧')
    if len(parts) == 1:
        return HttpResponse(parts[0], content_type='image/png')
    response = HttpResponse(b''.join(parts), content_type='application/octet-stream')
    response['X-CellTrack-Png-Lengths'] = ','.join(str(len(p)) for p in parts)
    return response


def _source_frame(task, root, number, source, prefetch=False):
    """Only serve the requested layer. Never draw new boxes over a rendered frame."""
    if source not in ('original', 'annotated'):
        return HttpResponse('未知的影像来源', status=400)
    state = getattr(task, 'taskstatus', None)
    total = (state and state.total_frames) or task.video.total_frames
    if (task.status != 'completed' or task.video.user_id != task.user_id
            or number < 0 or number >= (total or 2147483647)):
        return HttpResponseNotFound('该帧不可预览')
    original = source == 'original'
    directory = root / ('frames' if original else 'output')
    path = directory / f't{number:04d}.png'
    if not task.is_compact and path.is_file():
        try:
            response = FileResponse(path.open('rb'), content_type='image/png')
        except OSError:
            return HttpResponseNotFound('无法读取帧文件')
    else:
        # Imported/compact jobs may have no per-frame files.
        if original:
            video = Path(task.user.output_base_path) / task.video.video_path
        elif task.annotated_video_name:
            video = directory / task.annotated_video_name
        else:
            return HttpResponseNotFound('未提供算法视频')
        count = min(4, total - number) if prefetch and task.is_compact and total else 1
        response = _video_preview(video, number, count)
        if task.is_compact:
            response['X-CellTrack-Compact'] = '1'
    response['X-CellTrack-Source'] = source
    response['Cache-Control'] = 'private, no-store'
    return response


class FrameImageView(APIView):
    def get(self, request, task_id, frame_number):
        try:
            # 处理中允许查看进度预览，失败和排队中的任务不能展示残留图像。
            task = Task.objects.select_related('user', 'video', 'taskstatus').get(
                task_id=task_id, user__is_deleted=False, video__is_deleted=False,
                status__in=('processing', 'completed'))
        except Task.DoesNotExist:
            return HttpResponseNotFound('任务不可预览')
        root = Path(task.user.output_base_path) / 'tasks' / task.task_id
        if 'source' in request.query_params:
            return _source_frame(task, root, frame_number, request.query_params['source'],
                                 prefetch=request.query_params.get('prefetch') == '1')
        # 页面传入的是从 0 开始的图片序号。不得用前一帧代替缺帧。
        if task.is_compact and task.status == 'completed':
            return _compact_frame(task, root, frame_number) or HttpResponseNotFound(f'帧 {frame_number} 不存在')
        for directory in ('output', 'frames'):
            path = root / directory / f't{frame_number:04d}.png'
            if path.is_file():
                return FileResponse(path.open('rb'), content_type='image/png')
        return HttpResponseNotFound(f'帧 {frame_number} 不存在')


def _completed_task(task_id):
    return Task.objects.select_related('user', 'video').get(
        task_id=task_id, status="completed", user__is_deleted=False, video__is_deleted=False,
    )


def log_export(request, task, kind, response):
    if hasattr(task, 'project_item'):
        from .projects import record
        record(request.account, f'导出 {kind} · {task.task_id[:8]}', task.project_item.project)
    return response


class ExportDataView(APIView):
    """直接发送已生成的文件，避免把 JSON 对象再次编码为字符串。"""

    def get(self, request, task_id: str):
        kind = request.GET.get('export_format', 'csv').lower()
        if kind not in ('csv', 'json'):
            return Response({'error': '不支持的导出格式'}, status=400)
        try:
            task = _completed_task(task_id)
            root = Path(task.user.output_base_path) / 'tasks' / task.task_id
            csv_name = f'processed_cells_{task.task_id}.csv'
            return log_export(request, task, kind, FileResponse(
                (root / (csv_name if kind == 'csv' else 'result.json')).open('rb'),
                as_attachment=True,
                filename=csv_name if kind == 'csv' else f'analysis_{task.task_id}.json',
                content_type='text/csv; charset=utf-8' if kind == 'csv' else 'application/json',
            ))
        except (Task.DoesNotExist, FileNotFoundError):
            return Response({'error': '任务或结果文件不存在'}, status=404)


def _package_files(root, original):
    csv_files = list(root.glob('processed_cells_*.csv'))
    if len(csv_files) != 1:
        raise ValueError('数据包必须包含一份 processed_cells_*.csv 文件。')
    files = {
        'result.json': root / 'result.json',
        csv_files[0].name: csv_files[0],
        'output/tracking_result.mp4': root / 'output' / 'tracking_result.mp4',
        f'original/{original.name}': original,
    }
    for name, path in files.items():
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f'文件不存在或为空：{name}')
    return files


def _validate_package_media(root, original, total, compact):
    if type(total) is not int or total <= 0:
        raise ValueError('数据包中的帧数无效。')
    if compact:
        validate_video(root / 'output' / 'tracking_result.mp4', total)
        validate_video(original, total)
        return
    names = {p.name for p in (root / 'frames').glob('*.png') if p.is_file() and p.stat().st_size}
    if len(names) != total or any(f't{i:04d}.png' not in names for i in range(len(names))):
        raise ValueError('数据包中的原始帧序列不完整。')


def _contains_owner_marker(path):
    # 本机的目录归属凭证不能随包迁移。Windows 文件名忽略大小写、末尾空格及句点。
    return any(part.rstrip(' .').casefold() == OWNER_FILE for part in path.parts)


def _build_package(task, output):
    base = Path(task.user.output_base_path)
    root = base / 'tasks' / task.task_id
    original = base / task.video.video_path
    files = _package_files(root, original)
    digests = {name: sha256_file(path) for name, path in files.items()}
    result = json.loads(files['result.json'].read_text('utf-8'))
    if result.get('task_id') != task.task_id:
        raise ValueError('任务编号与结果文件不一致。')
    if result.get('video_sha256') and result['video_sha256'] != digests[f'original/{original.name}']:
        raise ValueError('视频内容与分析时不一致，已取消导出。')
    _validate_package_media(root, original, result.get('total_frames'), task.is_compact)

    # 旧的已导入任务曾写入固定参数，不能再将这些值当作原始参数导出。
    parameters = result.get('parameters')
    if parameters is None and task.task_name != '新 导入任务':
        parameters = {'conf': task.conf, 'imgsz': task.imgsz, 'fps': task.fps}
    manifest = {
        'version': 1,
        'task_id': task.task_id,
        'task_name': task.task_name,
        'task_created_at': result.get('source_created_at') or task.created_at.isoformat(),
        'video_name': task.video.video_name,
        'parameters': parameters,
        'model_sha256': result.get('model_sha256'),
        'sha256': digests,
    }
    if task.is_compact:
        manifest.update(version=2, is_compact=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in root.rglob('*'):
            rel = path.relative_to(root)
            if _contains_owner_marker(rel) or (task.is_compact and FRAME.fullmatch(rel.as_posix())):
                continue
            if path.is_file() and rel.as_posix() != 'manifest.json' and rel.parts[0] != 'original':
                archive.write(path, rel)
        archive.write(original, f'original/{original.name}')
        archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))


class ExportTaskDataView(APIView):
    """在临时文件中生成数据包，完成后再开始下载。"""

    def get(self, request, task_id):
        try:
            task = _completed_task(task_id)
            filename = ''.join(c if c.isalnum() or c in ' -_' else '_' for c in task.task_name)
            output = tempfile.TemporaryFile()
            try:
                _build_package(task, output)
                output.seek(0)
                response = FileResponse(output, as_attachment=True, content_type='application/zip',
                                        filename=f'{filename or task.task_id}_data_package.zip')
                return log_export(request, task, 'ZIP', response)
            except Exception:
                output.close()
                raise
        except Task.DoesNotExist:
            return Response({'error': '任务不存在'}, status=404)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        except Exception as exc:
            return Response({'error': f'导出数据包失败: {exc}'}, status=500)


def _parameters(values):
    """缺失的旧参数保持未知，不能用时长推算分析时选择的输出帧率。"""
    if not isinstance(values, dict):
        raise ValueError('任务参数格式错误。')
    conf = values.get('conf')
    if conf is not None and (type(conf) not in (float, int) or not 0 <= conf <= 1):
        raise ValueError('置信度阈值无效。')
    for name in ('fps', 'imgsz'):
        value = values.get(name)
        if value is not None and (type(value) is not int or not 0 < value <= 2147483647):
            raise ValueError(f'任务参数 {name} 无效。')
    return {name: values.get(name) for name in ('conf', 'imgsz', 'fps')}


def _read_package(upload, scratch):
    with zipfile.ZipFile(upload, 'r') as archive:
        archive.extractall(scratch, members=(
            entry for entry in archive.infolist() if not _contains_owner_marker(Path(entry.filename))
        ))
    root = scratch
    if not (root / 'result.json').is_file():
        wrappers = [child for child in scratch.iterdir() if (child / 'result.json').is_file()]
        if len(wrappers) != 1:
            raise ValueError('数据包中必须包含一份 result.json。')
        root = wrappers[0]

    originals = [p for p in (root / 'original').glob('*')
                 if p.suffix.lower() in ('.mp4', '.avi', '.mov', '.mkv')]
    if len(originals) != 1:
        raise ValueError('original 目录中必须有且仅有一个原视频。')
    original = originals[0]
    files = _package_files(root, original)
    result = json.loads(files['result.json'].read_text('utf-8'))
    if (not isinstance(result, dict) or not isinstance(result.get('tracking_data'), list)
            or type(result.get('total_frames')) is not int or result['total_frames'] <= 0
            or result.get('status', 'completed') != 'completed'):
        raise ValueError('数据包缺少有效的已完成任务结果。')

    digest = sha256_file(original)
    if result.get('video_sha256') and result['video_sha256'] != digest:
        raise ValueError('原视频与分析结果中的摘要不符。')
    manifest = {}
    if (root / 'manifest.json').exists():
        manifest = json.loads((root / 'manifest.json').read_text('utf-8'))
        # 旧包和 v1 都必须有完整的图片序列，不能把意外缺帧解释成精简包。
        version = manifest.get('version') if isinstance(manifest, dict) else None
        if (type(version) is not int or version not in (1, 2)
                or manifest.get('is_compact', False) is not (version == 2)):
            raise ValueError('暂不支持此数据包版本。')
        if manifest.get('task_id') != result.get('task_id'):
            raise ValueError('清单与结果文件的任务编号不一致。')
        digests = {name: digest if path == original else sha256_file(path)
                   for name, path in files.items()}
        if digests != manifest.get('sha256'):
            raise ValueError('数据包校验失败，请重新导出。')

    compact = manifest.get('is_compact', False)
    if compact and any(FRAME.fullmatch(p.relative_to(root).as_posix())
                       for folder in ('frames', 'output') for p in (root / folder).glob('*.png')):
        raise ValueError('精简包不应包含逐帧图片。')
    _validate_package_media(root, original, result['total_frames'], compact)

    result['video_sha256'] = digest
    params = _parameters(result.get('parameters') or manifest.get('parameters') or result)
    if manifest.get('parameters') is not None and _parameters(manifest['parameters']) != params:
        raise ValueError('数据包中的参数与清单不一致。')
    if manifest and manifest.get('model_sha256') != result.get('model_sha256'):
        raise ValueError('数据包中的模型摘要与清单不一致。')
    result['parameters'] = params
    return root, original, result, manifest


def _import_video(user, original, result, manifest, rollback):
    """同名文件必须逐字节一致。既有文件不加入本次回滚清单。"""
    base = Path(user.output_base_path)
    name = manifest.get('video_name') or original.name
    if not isinstance(name, str) or len(name) > Video._meta.get_field('video_name').max_length:
        raise ValueError('视频名称无效。')
    video = Video.all_objects.select_for_update().filter(user=user, video_name=name).first()
    if video:
        saved = base / video.video_path
        if (not saved.is_file() or saved.stat().st_size != original.stat().st_size
                or sha256_file(saved) != result['video_sha256']):
            raise FileConflict('已有同名视频的内容不同或文件不可用。请核对视频，改名后再导入。')
        if video.is_deleted:
            video.restore()
        return video

    video = Video.objects.create(user=user, video_name=name, file_size=original.stat().st_size,
                                 total_frames=result['total_frames'], video_duration=result.get('video_duration'))
    video.video_path = f'videos/{video.pk}/{original.name}'
    if len(video.video_path) > Video._meta.get_field('video_path').max_length:
        raise ValueError('视频文件名过长。')
    dest = base / video.video_path
    # mkdir 独占成功后才登记回滚，磁盘已有同名目录时直接停止。
    dest.parent.mkdir(parents=True)
    rollback.callback(dest.parent.rmdir)
    original.rename(dest)
    rollback.callback(dest.unlink, missing_ok=True)
    video.save(update_fields=['video_path'])
    return video


def _source_model(user, result, task_id):
    """导入记录仅标注来源，不绑定、复活或替换用户的本地可运行模型。"""
    filename = str(result.get('model_name') or result.get('model_path') or '未知模型')
    result['model_name'] = filename.replace('\\', '/').split('/')[-1]
    result.pop('model_path', None)
    digest = result.get('model_sha256')
    if digest is not None and (not isinstance(digest, str) or len(digest) != 64
                               or any(c not in '0123456789abcdef' for c in digest.lower())):
        raise ValueError('模型摘要格式错误。')
    # 无摘要的来源按本次导入单独记录，绝不按文件名猜测模型身份。
    label = f"[导入 {(digest or task_id)[:16]}] {Path(result['model_name']).stem}"[:100]
    model, _ = ModelFile.objects.get_or_create(user=user, model_name=label, model_path='')
    return model


def _publish_import(user, root, original, result, manifest, rollback):
    new_id = str(uuid.uuid4())
    base = Path(user.output_base_path)
    target = base / 'tasks' / new_id
    target.mkdir(parents=True)
    rollback.callback(shutil.rmtree, target)
    video = _import_video(user, original, result, manifest, rollback)
    model = _source_model(user, result, new_id)
    params = result['parameters']
    name = manifest.get('task_name') or result.get('task_name') or '导入任务'
    if not isinstance(name, str) or len(name) > Task._meta.get_field('task_name').max_length:
        raise ValueError('任务名称无效。')
    # 旧表不允许 NULL。负阈值和零尺寸/帧率是未知值，接口展示为 null。
    task = Task.objects.create(
        user=user, video=video, model=model, task_id=new_id, task_name=name, status='processing',
        is_compact=manifest.get('is_compact', False),
        conf=params['conf'] if params['conf'] is not None else -1,
        imgsz=params['imgsz'] or 0, fps=params['fps'] or 0, annotated_video_name='tracking_result.mp4',
    )
    # 原始报告与本机重算的结果分开保管。每次导入只增添自己的快照。
    for item in root.iterdir():
        if item.name != 'original' and not _contains_owner_marker(Path(item.name)):
            item.rename(target / item.name)
    source = target / 'source' / new_id
    source.mkdir(parents=True)
    for path in [target / 'result.json', *target.glob('processed_cells_*.csv'), target / 'manifest.json']:
        if path.is_file():
            path.rename(source / path.name)

    result.update({
        'source_task_id': result.get('source_task_id') or result.get('task_id'),
        'source_created_at': manifest.get('task_created_at') or result.get('source_created_at') or result.get('created_at'),
        'imported_at': timezone.now().isoformat(),
        'source_snapshot': source.relative_to(target).as_posix(),
        'task_id': new_id,
        'task_name': name,
        'original_video_path': str(base / video.video_path),
        'annotated_video_path': str(target / 'output' / task.annotated_video_name),
        'annotated_video_url': f'/api/video/{new_id}/',
    })
    local_json = target / 'result.json'
    with local_json.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False)
    published = process_and_save(local_json, task_id=new_id)
    if (published.get('status') != 'completed' or published.get('task_id') != new_id
            or published.get('row_count') != Cell.objects.filter(task=task).count()):
        raise ValueError('导入结果与保存的明细不一致。')
    if not (target / f'processed_cells_{new_id}.csv').stat().st_size:
        raise RuntimeError('导入后未生成明细文件。')

    task.status = 'completed'
    task.save(update_fields=['status', 'updated_at'])
    TaskStatus.objects.create(task=task, status='completed', progress=100, stage='data_processing',
                              current_frame=result['total_frames'], total_frames=result['total_frames'])
    mark_task_directory(task, target)
    return new_id


class ImportDataPackageView(APIView):
    """校验并导入任务包，所有数据库变更及文件发布作为一次操作处理。"""

    def post(self, request):
        upload = request.FILES.get('file')
        if not upload or not upload.name.lower().endswith('.zip'):
            return Response({'error': '请选择 ZIP 格式的数据包'}, status=400)
        username = request.data.get('username')
        if not username:
            return Response({'error': '未提供用户名'}, status=400)
        try:
            owner = User.objects.get(username=username)
            base = Path(owner.output_base_path)
            base.mkdir(parents=True, exist_ok=True)
            # 暂存区与目标在同一卷，文件发布只需重命名。数据库提交失败也会撤回本次新文件。
            with tempfile.TemporaryDirectory(dir=base, prefix='.import-') as scratch:
                package = _read_package(upload, Path(scratch))
                with ExitStack() as rollback:
                    with transaction.atomic():
                        user = User.objects.select_for_update().get(pk=owner.pk)
                        if user.output_base_path != owner.output_base_path:
                            raise FileConflict('导入时存储目录已改变，请重新导入。')
                        new_id = _publish_import(user, *package, rollback)
                    rollback.pop_all()
            return Response({'message': '数据包导入成功', 'task_id': new_id, 'status': 'completed'})
        except User.DoesNotExist:
            return Response({'error': '用户不存在'}, status=404)
        except (FileConflict, FileExistsError) as exc:
            return Response({'error': f'导入冲突，请核对已有文件。{exc}'}, status=409)
        except (ValueError, zipfile.BadZipFile) as exc:
            return Response({'error': f'无效的数据包。{exc}'}, status=400)
        except Exception as exc:
            return Response({'error': f'导入数据包失败: {exc}'}, status=500)


# 获取细胞数据接口
@api_view(['GET'])
def get_cells_by_task(request, task_id):
    """
    根据 task_id 查询 cells 表中的所有数据。
    """
    try:
        # 先根据 task_id 查找 Task 对象
        # Task 模型的主键是整数 id，task_id 是字符串
        task_obj = Task.objects.filter(task_id=task_id, status='completed', user__is_deleted=False).first()

        if not task_obj:
            return JsonResponse({"success": False, "error": "Task not found"}, status=404)

        # 使用 Task 对象的主键来查询 Cell 数据
        cells = Cell.objects.filter(task=task_obj.id, is_deleted=False)

        # 序列化数据
        data = [
            {
                "frame": cell.frame,
                "track_id": cell.track_id,
                "bb_left": cell.bb_left,
                "bb_top": cell.bb_top,
                "bb_width": cell.bb_width,
                "bb_height": cell.bb_height,
                "conf": cell.conf,
                "class_id": cell.class_id,
                "visibility": cell.visibility,
                "area": cell.area,
                "speed": cell.speed,
                "tracking_persistence": cell.tracking_persistence,
                "metrics_json": cell.metrics_json,
            }
            for cell in cells
        ]

        return JsonResponse({"success": True, "data": data}, status=200)
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


# 获取单个细胞详细数据接口
@api_view(['GET'])
def get_cell_detail(request, task_id, track_id):
    """
    根据 task_id 和 track_id 查询指定细胞的详细数据（所有帧）。
    """
    try:
        # 先根据 task_id 查找 Task 对象
        task_obj = Task.objects.filter(task_id=task_id, status='completed', user__is_deleted=False).first()

        if not task_obj:
            return JsonResponse({"success": False, "error": "Task not found"}, status=404)

        # 查询指定细胞的每一帧数据
        cells = Cell.objects.filter(task=task_obj.id, track_id=track_id, is_deleted=False).order_by('frame')

        if not cells.exists():
            return JsonResponse({"success": False, "error": "Cell not found"}, status=404)

        # 序列化数据
        data = [
            {
                "frame": cell.frame,
                "track_id": cell.track_id,
                "bb_left": cell.bb_left,
                "bb_top": cell.bb_top,
                "bb_width": cell.bb_width,
                "bb_height": cell.bb_height,
                "conf": cell.conf,
                "class_id": cell.class_id,
                "visibility": cell.visibility,
                "area": cell.area,
                "speed": cell.speed,
                "tracking_persistence": cell.tracking_persistence,
                "metrics_json": cell.metrics_json,
            }
            for cell in cells
        ]

        return JsonResponse({"success": True, "data": data}, status=200)
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


class Trajectory3DImageView(APIView):
    """使用后端 Python 生成 3D 轨迹图（PNG）"""

    def get(self, request, task_id):
        try:
            task_obj = Task.objects.filter(task_id=task_id, status='completed', user__is_deleted=False).first()
            if not task_obj:
                return JsonResponse({"success": False, "error": "Task not found"}, status=404)

            track_ids_param = (request.GET.get('track_ids') or '').strip()
            track_ids = []
            if track_ids_param:
                for token in track_ids_param.split(','):
                    token = token.strip()
                    if token.isdigit():
                        track_ids.append(int(token))

            cells_qs = Cell.objects.filter(task=task_obj.id, is_deleted=False)
            if track_ids:
                cells_qs = cells_qs.filter(track_id__in=track_ids)
            cells_qs = cells_qs.order_by('track_id', 'frame')

            grouped_tracks = defaultdict(list)
            for cell in cells_qs:
                metrics = cell.metrics_json or {}
                center = metrics.get('center') or {}
                cx = center.get('cx')
                cy = center.get('cy')

                x = float(cx) if cx is not None else float(cell.bb_left + cell.bb_width / 2)
                y = float(cy) if cy is not None else float(cell.bb_top + cell.bb_height / 2)
                z = float(cell.frame)
                grouped_tracks[int(cell.track_id)].append((x, y, z))

            if not grouped_tracks:
                return JsonResponse({"success": False, "error": "No trajectory data"}, status=404)

            fig = plt.figure(figsize=(10, 7), dpi=160)
            ax = fig.add_subplot(111, projection='3d')
            fig.patch.set_facecolor('white')

            max_tracks = 80
            sorted_items = sorted(grouped_tracks.items(), key=lambda kv: len(kv[1]), reverse=True)[:max_tracks]
            colors = plt.cm.tab20(np.linspace(0, 1, max(2, len(sorted_items))))

            for idx, (track_id, points) in enumerate(sorted_items):
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                zs = [p[2] for p in points]
                ax.plot(xs, ys, zs, color=colors[idx % len(colors)], linewidth=1.2, alpha=0.9)

            ax.set_title('3D Cell Trajectories', fontsize=12)
            ax.set_xlabel('X Position (px)', fontsize=10, labelpad=8)
            ax.set_ylabel('Y Position (px)', fontsize=10, labelpad=8)
            ax.set_zlabel('Time (frame)', fontsize=10, labelpad=8)

            ax.grid(True, linestyle='--', linewidth=0.6, alpha=0.35)
            ax.xaxis.pane.set_facecolor((1, 1, 1, 1))
            ax.yaxis.pane.set_facecolor((1, 1, 1, 1))
            ax.zaxis.pane.set_facecolor((1, 1, 1, 1))

            plt.tight_layout()

            # 同时落盘保存一份，便于后续复用/审计
            output_base_path = Path(task_obj.user.output_base_path)
            plot_dir = output_base_path / 'tasks' / task_id / 'plots'
            plot_dir.mkdir(parents=True, exist_ok=True)
            saved_png_path = plot_dir / 'trajectory_3d.png'
            fig.savefig(saved_png_path, format='png', facecolor='white', bbox_inches='tight')

            buffer = io.BytesIO()
            fig.savefig(buffer, format='png', facecolor='white', bbox_inches='tight')
            plt.close(fig)
            buffer.seek(0)

            response = HttpResponse(buffer.getvalue(), content_type='image/png')
            response['Cache-Control'] = 'no-store, max-age=0'
            if task_obj.user_id == request.account.pk:
                response['X-Trajectory-Image-Path'] = str(saved_png_path)
            return response

        except Exception as e:
            return JsonResponse({"success": False, "error": str(e)}, status=500)
