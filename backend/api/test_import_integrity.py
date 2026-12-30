"""包的原件、来源和失败回滚。试验只写临时目录及 Django 测试库。"""
import hashlib
import io
import json
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from .models import Cell, ModelFile, Task, TaskStatus, User, Video
from .services.cleanup import cleanup_task
from .services.storage import OWNER_FILE, owner_record
from .views.data import ExportDataView, ExportTaskDataView, FrameImageView, ImportDataPackageView


class OwnerFactory(APIRequestFactory):
    def request(self, **kwargs):
        request = super().request(**kwargs)
        request.session = {'celltrack_user_id': self.owner.pk}
        return request


class ImportIntegrityTests(TestCase):
    def setUp(self):
        self.factory = OwnerFactory()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.owner = User.objects.create(
            username='researcher', password_hash='unused',
            output_base_path=str(self.root), model_base_path=str(self.root / 'models'),
        )
        self.factory.owner = self.owner
        self.result = {
            'task_id': 'source', 'task_name': '研究任务', 'created_at': '2026-10-01T08:30:00',
            'status': 'completed', 'total_frames': 3, 'video_duration': 1,
            'model_name': 'example.pt', 'model_path': 'old-project/models/example.pt',
            'tracking_data': [
                {'frame': n, 'track_id': 1, 'bb_left': n, 'bb_top': 0, 'bb_width': 4,
                 'bb_height': 4, 'conf': 1.0, 'class': 0, 'visibility': 1}
                for n in (1, 2, 3)
            ],
        }

    def archive(self, video=b'example', omit=None, extra=None):
        files = {
            'original/example.mp4': video,
            'output/tracking_result.mp4': b'output',
            'result.json': json.dumps(self.result),
            'processed_cells_source.csv': b'original records',
            **{f'frames/t{n:04}.png': b'frame' for n in range(3)},
        }
        if omit:
            files.pop(omit)
        files.update(extra or {})
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        return buf.getvalue()

    def submit(self, payload):
        request = self.factory.post('/api/import/', {
            'username': self.owner.username,
            'file': SimpleUploadedFile('archive.zip', payload, content_type='application/zip'),
        }, format='multipart')
        return ImportDataPackageView.as_view()(request)

    def success(self, payload):
        response = self.submit(payload)
        self.assertEqual(response.status_code, 200, response.data)
        task = Task.objects.get(task_id=response.data['task_id'])
        self.assertEqual(task.status, 'completed')
        self.assertEqual(TaskStatus.objects.get(task=task).progress, 100)
        return task

    def download(self, task, view=ExportTaskDataView, **params):
        response = view.as_view()(self.factory.get('/', params), task_id=task.task_id)
        self.addCleanup(response.close)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        return b''.join(response.streaming_content)

    def existing_video(self):
        relative = 'videos/old/example.mp4'
        existing = self.root / relative
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b'example')
        video = Video.objects.create(user=self.owner, video_path=relative, video_name=existing.name)
        return video, existing

    def assert_no_import(self):
        self.assertFalse(list(self.root.glob('.import-*')))
        self.assertFalse(list(self.root.glob('tasks/*')))
        for model in (Task, TaskStatus, ModelFile, Cell):
            self.assertFalse(model.all_objects.exists(), model.__name__)

    def test_different_contents_same_name_and_size_are_rejected(self):
        video, path = self.existing_video()
        response = self.submit(self.archive(video=b'changed'))
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Video.objects.filter(pk=video.pk).exists())
        self.assertEqual(path.read_bytes(), b'example')
        self.assert_no_import()

    def test_failure_after_reuse_keeps_existing_file_record_and_siblings(self):
        video, path = self.existing_video()
        notes = path.with_name('notes.txt')
        notes.write_bytes(b'notes')
        with patch('api.views.data.process_and_save', side_effect=OSError('write failed')) as save:
            response = self.submit(self.archive())
        save.assert_called_once()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(path.read_bytes(), b'example')
        self.assertEqual(notes.read_bytes(), b'notes')
        self.assertTrue(Video.objects.filter(pk=video.pk).exists())
        self.assert_no_import()

    def test_failure_after_recalculation_rolls_back_files_rows_and_derived_data(self):
        with patch.object(TaskStatus.objects, 'create', side_effect=OSError('write failed')) as insert:
            response = self.submit(self.archive())
        insert.assert_called_once()
        self.assertEqual(response.status_code, 500)
        self.assertFalse(Video.all_objects.exists())
        self.assertFalse(list(self.root.glob('videos/*')))
        self.assert_no_import()

    def test_directory_marker_failure_rolls_back_the_entire_import(self):
        with patch('api.views.data.mark_task_directory', side_effect=OSError('write failed')):
            response = self.submit(self.archive())
        self.assertEqual(response.status_code, 500)
        self.assertFalse(Video.all_objects.exists())
        self.assertFalse(list(self.root.glob('videos/*')))
        self.assert_no_import()

    def test_existing_task_directory_is_not_cleaned_up_on_collision(self):
        directory = self.root / 'tasks' / 'already-exists'
        directory.mkdir(parents=True)
        notes = directory / 'notes.txt'
        notes.write_bytes(b'notes')
        with patch('api.views.data.uuid.uuid4', return_value=directory.name):
            response = self.submit(self.archive())
        self.assertEqual(response.status_code, 409)
        self.assertEqual(notes.read_bytes(), b'notes')
        self.assertFalse(Video.all_objects.exists())

    def test_incomplete_or_inconsistent_input_is_rejected_before_publication(self):
        missing_output = self.archive(omit='output/tracking_result.mp4')
        self.result['video_sha256'] = 'f' * 64
        for data in (missing_output, self.archive(omit="frames/t0001.png"), self.archive(), b'bad zip'):
            with self.subTest(size=len(data)):
                response = self.submit(data)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(Video.all_objects.exists())
                self.assert_no_import()

    def test_legacy_import_preserves_source_and_marks_missing_parameters_unknown(self):
        model = ModelFile.objects.create(user=self.owner, model_name='example', model_path='local.pt')
        task = self.success(self.archive())
        self.assertNotEqual(task.model_id, model.pk)
        self.assertEqual(task.model.model_path, '')
        self.assertEqual((task.conf, task.imgsz, task.fps), (-1, 0, 0))
        result = json.loads(self.download(task, ExportDataView, export_format='json'))
        self.assertEqual(result['parameters'], {'conf': None, 'imgsz': None, 'fps': None})
        self.assertNotIn('model_path', result)
        source = self.root / 'tasks' / task.task_id / result['source_snapshot']
        self.assertEqual(json.loads((source / 'result.json').read_text('utf-8')), self.result)
        self.assertEqual((source / 'processed_cells_source.csv').read_bytes(), b'original records')
        self.assertEqual(Cell.objects.filter(task=task).count(), 3)
        self.assertIn(task.task_id.encode(), self.download(task, ExportDataView, export_format='csv'))

    def test_corrupt_manifest_or_artifact_is_rejected_without_affecting_existing_task(self):
        task = self.success(self.archive())
        package = self.download(task)
        for filename in ('output/tracking_result.mp4', 'manifest.json'):
            output = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(package)) as source, zipfile.ZipFile(output, 'w') as changed:
                for name in source.namelist():
                    data = source.read(name)
                    if name == filename:
                        if name == 'manifest.json':
                            manifest = json.loads(data)
                            manifest['parameters']['fps'] = 123
                            data = json.dumps(manifest)
                        else:
                            data = b'changed'
                    changed.writestr(name, data)
            self.assertEqual(self.submit(output.getvalue()).status_code, 400)
            self.assertEqual(Task.objects.get().pk, task.pk)
            self.assertEqual((self.root / task.video.video_path).read_bytes(), b'example')

    def test_export_import_round_trip_keeps_identity_times_and_parameters(self):
        self.result.update(parameters={'conf': 0.45, 'imgsz': 640, 'fps': 12}, model_sha256='a' * 64)
        first = self.success(self.archive(extra={OWNER_FILE: b'foreign', f'source/{OWNER_FILE}': b'old'}))
        first_dir = self.root / 'tasks' / first.task_id
        self.assertFalse(first.is_compact)
        self.assertEqual(json.loads((first_dir / OWNER_FILE).read_bytes()), owner_record(first))
        self.assertFalse((first_dir / 'source' / OWNER_FILE).exists())
        package = self.download(first)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertNotIn(OWNER_FILE, archive.namelist())
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['version'], 1)
            self.assertEqual(manifest['parameters'], self.result['parameters'])
            for name, digest in manifest['sha256'].items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
        second = self.success(package)
        self.assertEqual(second.video_id, first.video_id)
        self.assertEqual(second.task_name, self.result['task_name'])
        self.assertEqual((second.conf, second.imgsz, second.fps), (0.45, 640, 12))
        result = json.loads(self.download(second, ExportDataView, export_format='json'))
        self.assertEqual(result['created_at'], self.result['created_at'])
        self.assertEqual(result['source_task_id'], 'source')
        self.assertEqual(result['model_sha256'], 'a' * 64)
        self.assertIn('imported_at', result)
        self.assertFalse(list(self.root.glob('.import-*')))

    def movie(self, levels):
        path = self.root / 'test.mp4'
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), 10, (64, 64))
        try:
            self.assertTrue(writer.isOpened())
            for level in levels:
                writer.write(np.full((64, 64, 3), level, dtype=np.uint8))
        finally:
            writer.release()
        return path.read_bytes()

    def compact_source(self):
        task = self.success(self.archive(video=self.movie([20, 80, 140]), extra={
            'output/tracking_result.mp4': self.movie([65, 155, 230]),
            'output/t0001.png': b'old cache',
            'output/labels/t0001.txt': b'keep',
        }))
        freed, warning = cleanup_task(self.owner, task.task_id, compact=True)
        self.assertGreater(freed, 0)
        self.assertFalse(warning)
        task.refresh_from_db()
        self.assertTrue(task.is_compact)
        # 模拟重新出现的旧缓存，确保精简任务的预览和导出均以视频为准。
        (self.root / 'tasks' / task.task_id / 'output' / 't0001.png').write_bytes(b'stale')
        return task

    def frame(self, task, index, expected_level=None):
        response = FrameImageView.as_view()(self.factory.get('/'), task_id=task.task_id, frame_number=index)
        self.addCleanup(response.close)
        if expected_level is None:
            self.assertEqual(response.status_code, 404)
            return
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        image = cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)
        self.assertAlmostEqual(image.mean(), expected_level, delta=8)

    def source_frame(self, task, source, index=1):
        response = FrameImageView.as_view()(self.factory.get('/', {'source': source}),
                                            task_id=task.task_id, frame_number=index)
        self.addCleanup(response.close)
        return response

    def test_requested_frame_source_is_strict_and_default_stays_annotated(self):
        task = self.success(self.archive(extra={'output/t0001.png': b'marked'}))
        for source, image in [('original', b'frame'), ('annotated', b'marked')]:
            response = self.source_frame(task, source)
            self.assertEqual(b''.join(response.streaming_content), image)
            self.assertEqual(response['X-CellTrack-Source'], source)
        self.assertEqual(self.source_frame(task, 'unknown').status_code, 400)
        self.assertEqual(self.source_frame(task, 'original', 3).status_code, 404)
        other = User.objects.create(username='another', password_hash='unused')
        self.factory.owner = other
        self.assertEqual(self.source_frame(task, 'original').status_code, 404)

    def test_compact_overlay_uses_original_and_never_substitutes_annotated(self):
        task = self.compact_source()
        for source, level in [('original', 80), ('annotated', 155)]:
            response = self.source_frame(task, source)
            self.assertEqual(response.status_code, 200)
            image = cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)
            self.assertAlmostEqual(image.mean(), level, delta=8)
        (self.root / task.video.video_path).unlink()
        self.assertEqual(self.source_frame(task, 'original').status_code, 404)
        self.frame(task, 1, 155)

    def test_compact_preview_batch_is_consecutive_and_stops_at_end(self):
        task = self.compact_source()
        for source, levels in [('original', [80, 140]), ('annotated', [155, 230])]:
            response = FrameImageView.as_view()(
                self.factory.get('/', {'source': source, 'prefetch': '1'}),
                task_id=task.task_id, frame_number=1)
            self.addCleanup(response.close)
            self.assertEqual(response['X-CellTrack-Source'], source)
            self.assertEqual(response['X-CellTrack-Compact'], '1')
            sizes = [int(s) for s in response['X-CellTrack-Png-Lengths'].split(',')]
            self.assertEqual(len(sizes), len(levels))
            offset = 0
            for size, level in zip(sizes, levels):
                part = response.content[offset:offset + size]
                image = cv2.imdecode(np.frombuffer(part, np.uint8), cv2.IMREAD_COLOR)
                self.assertAlmostEqual(image.mean(), level, delta=8)
                offset += size
            self.assertEqual(offset, len(response.content))

    def test_compact_round_trip_keeps_zero_based_annotated_frames_without_png_cache(self):
        first = self.compact_source()
        package = self.download(first)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['version'], 2)
            self.assertIs(manifest['is_compact'], True)
            self.assertNotIn(OWNER_FILE, archive.namelist())
            self.assertNotIn('output/t0001.png', archive.namelist())
            self.assertEqual(archive.read('output/labels/t0001.txt'), b'keep')
            self.assertFalse(any(name.startswith('frames/') for name in archive.namelist()))
        task = self.success(package)
        self.assertTrue(task.is_compact)
        directory = self.root / 'tasks' / task.task_id
        self.assertEqual(json.loads((directory / OWNER_FILE).read_bytes()), owner_record(task))
        self.assertEqual(task.video_id, first.video_id)
        self.assertEqual(Cell.objects.filter(task=task).count(), 3)
        for index, level in enumerate((65, 155, 230)):
            self.frame(task, index, level)
        self.frame(task, 3)
        self.assertFalse((directory / 'frames').exists())
        self.assertTrue(self.success(self.download(task)).is_compact)

    def test_compact_frame_fallback_preserves_index_and_never_uses_stale_images(self):
        task = self.compact_source()
        self.frame(task, 1, 155)
        # 模拟解码器报告已跳帧，但实际位置停在前一个关键帧。
        decoder = Mock(wraps=cv2.VideoCapture())
        decoder.get.return_value = 0
        with patch('api.views.data.cv2.VideoCapture', return_value=decoder):
            self.frame(task, 2, 230)
        self.assertEqual(decoder.grab.call_count, 2)
        decoder.release.assert_called_once()
        task.annotated_video_name = 'unavailable.mp4'
        task.save(update_fields=['annotated_video_name'])
        self.frame(task, 1, 80)
        task.video.video_path = 'unavailable.mp4'
        task.video.save(update_fields=['video_path'])
        self.frame(task, 1)

    def test_normal_tasks_keep_png_preview_and_do_not_substitute_neighboring_frames(self):
        task = self.success(self.archive(extra={'output/t0000.png': b'annotated'}))
        for index, content in ((0, b'annotated'), (1, b'frame')):
            response = FrameImageView.as_view()(self.factory.get('/'), task_id=task.task_id, frame_number=index)
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b''.join(response.streaming_content), content)
        self.frame(task, 3)
        task.soft_delete()
        self.frame(task, 0)

    def test_compact_package_requires_explicit_marker_digests_and_matching_videos(self):
        task = self.compact_source()
        with zipfile.ZipFile(io.BytesIO(self.download(task))) as archive:
            files = {name: archive.read(name) for name in archive.namelist()}
        manifest = json.loads(files['manifest.json'])
        video = 'output/tracking_result.mp4'
        short = self.movie([10, 100])
        digests = dict(manifest['sha256'])
        digests[video] = hashlib.sha256(short).hexdigest()
        for change in (
            {'manifest.json': None},
            {'manifest.json': json.dumps(dict(manifest, version=1))},
            {'manifest.json': json.dumps(dict(manifest, is_compact='true'))},
            {'frames/t0000.png': b'partial cache'},
            {video: b'changed'},
            {video: short, 'manifest.json': json.dumps(dict(manifest, sha256=digests))},
        ):
            with self.subTest(changed=list(change)):
                output = io.BytesIO()
                with zipfile.ZipFile(output, 'w') as archive:
                    for name, data in {**files, **change}.items():
                        if data is not None:
                            archive.writestr(name, data)
                self.assertEqual(self.submit(output.getvalue()).status_code, 400)
                self.assertEqual(Task.objects.get().pk, task.pk)
                self.assertFalse(list(self.root.glob('.import-*')))
