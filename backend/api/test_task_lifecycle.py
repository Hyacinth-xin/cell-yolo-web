"""任务端到端状态测试，使用临时数据、假处理子进程和真实 Django ORM。"""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import cv2
import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile

from django.test import TestCase

from .models import ModelFile, Task, TaskStatus, User, Video
from .services.video_processor import VideoProcessor
from .views.task import _owner_exited, _worker_owner


class TaskLifecycleTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.user = User.objects.create(username='test', password_hash='unused',
                                        model_base_path=str(self.base), output_base_path=str(self.base))
        (self.base / 'test.mp4').write_bytes(b'fake video')
        (self.base / 'test.pt').write_bytes(b'fake weights')
        video = Video.objects.create(user=self.user, video_name='test.mp4', video_path='test.mp4')
        self.model = ModelFile.objects.create(user=self.user, model_name='test', model_path='test.pt')
        self.post = dict(username='test', video_id=video.pk, task_id='demo', model_name='test')
        self.output = self.base / 'tasks' / 'demo' / 'output'
        session = self.client.session
        session['celltrack_user_id'] = self.user.pk
        session.save()
        self.submit = self.enter_patch('api.views.task._workers.submit')

    def enter_patch(self, target, **options):
        patcher = patch(target, **options)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def enqueue(self):
        response = self.client.post('/api/process/', self.post, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['status'], 'pending')
        self.assertEqual(self.status()['status'], 'pending')
        self.assertEqual(self.history()['status'], 'pending')
        self.assertFalse(_owner_exited(TaskStatus.objects.get().worker_owner))

    def status(self):
        return self.client.get('/api/status/demo/').json()

    def history(self):
        return self.client.get('/api/tasks/', {'username': 'test'}).json()['tasks'][0]

    def run_job(self):
        def simulate(*args, **kwargs):
            self.assertEqual(Task.objects.get().status, 'processing')
            self.assertLess(TaskStatus.objects.get().progress, 100)
            (self.output / 'tracking_results_mot.txt').write_text(
                '# MOT format: frame, track_id\n', encoding='utf8')
            (self.output / 'tracking_result.mp4').write_bytes(b'video')
            child = Mock(returncode=0, stdout=io.StringIO('PROGRESS: 1/1|100\n'))
            child.poll.return_value = 0
            return child

        def extract(*args, **kwargs):
            kwargs['progress_callback'](1, 1)
            return 1, 0.1

        func, *args = self.submit.call_args.args
        with patch.object(VideoProcessor, 'extract_frames', side_effect=extract), \
             patch.object(VideoProcessor, '_check_video'), \
             patch('api.services.video_processor.subprocess.Popen', side_effect=simulate):
            func(*args)

    def test_ready_only_after_artifacts_and_status_commit(self):
        self.enqueue()
        self.run_job()
        for payload in (self.status(), self.history()):
            self.assertEqual(payload['status'], 'completed', payload)
            self.assertEqual(payload['progress'], 100)
            self.assertEqual(payload['result']['row_count'], 0)
            self.assertEqual(payload['result']['parameters'], {'conf': 0.3, 'imgsz': 1024, 'fps': 10})
        self.assertEqual(TaskStatus.objects.get().status, 'completed')
        self.assertIsNone(TaskStatus.objects.get().worker_owner)
        path = self.output.parent / 'result.json'
        csv_file = self.output.parent / 'processed_cells_demo.csv'
        summary = csv_file.read_bytes()
        csv_file.write_bytes(b'')
        self.assertTrue(self.status()['result_unavailable'])
        csv_file.write_bytes(summary)
        self.assertEqual(self.status()['status'], 'completed')
        path.write_text('broken', encoding='utf8')
        self.assertTrue(self.status()['result_unavailable'])
        self.assertEqual(self.history()['status'], 'failed')
        self.assertEqual(Task.objects.get().status, 'completed')

    def test_video_upload_to_export_and_import_with_fake_tracking(self):
        # 使用普通色块验证真实的视频读写、文件路径、上传、汇总和分享流程。
        # 只替换模型子进程，不加载任何模型或用户数据。
        def write_video(path, codec):
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), 10, (64, 64))
            try:
                self.assertTrue(writer.isOpened(), codec)
                for n in (10, 30, 50):
                    writer.write(np.full((64, 64, 3), n, dtype=np.uint8))
            finally:
                writer.release()

        path = self.base / 'sample.avi'
        write_video(path, 'MJPG')
        response = self.client.post('/api/upload/', {
            'username': 'test', 'video': SimpleUploadedFile('样例 测试.avi', path.read_bytes())})
        self.assertEqual(response.status_code, 201, response.content)
        self.post['video_id'] = response.json()['video_id']
        self.enqueue()

        def simulate(*args, **kwargs):
            write_video(self.output / 'tracking_result.mp4', 'mp4v')
            (self.output / 'tracking_summary.txt').write_text('总帧数: 3\n总检测记录数: 3\n', encoding='utf8')
            (self.output / 'tracking_results_mot.txt').write_text(
                ''.join(f'{n},1,{n},0,4,5,,0,1\n' for n in (1, 2, 3)), encoding='utf8')
            child = Mock(returncode=0, stdout=io.StringIO('PROGRESS: 3/3|99\n'))
            child.poll.return_value = 0
            return child

        func, *args = self.submit.call_args.args
        with patch('api.services.video_processor.subprocess.Popen', side_effect=simulate):
            func(*args)
        current = self.status()
        self.assertEqual(current['status'], 'completed', current)
        self.assertEqual(current['result']['cell_count'], 1)
        self.assertEqual(current['result']['row_count'], 3)
        self.assertEqual(current['result']['cells'][0]['avg_velocity'], 1)
        exported = self.client.get('/api/export-task-data/demo/')
        self.assertEqual(exported.status_code, 200)
        package = b''.join(exported.streaming_content)
        exported.close()
        imported = self.client.post('/api/import/', {
            'username': 'test', 'file': SimpleUploadedFile('example.zip', package)})
        self.assertEqual(imported.status_code, 200, imported.content)
        second = self.client.get('/api/result/' + imported.json()['task_id'] + '/').json()
        self.assertEqual(second['cells'], current['result']['cells'])
        self.assertEqual(second['parameters'], current['result']['parameters'])
        self.assertEqual(second['video_sha256'], current['result']['video_sha256'])
        self.assertEqual(Task.objects.get(task_id='demo').video_id,
                         Task.objects.get(task_id=second['task_id']).video_id)

    def test_database_or_csv_failure_is_never_completed(self):
        self.enqueue()
        with patch('api.services.preprocess_data.save_to_csv', side_effect=OSError('disk full')), \
             self.assertLogs('api.views.task', level='ERROR'):
            self.run_job()
        for payload in (self.status(), self.history()):
            self.assertEqual(payload['status'], 'failed')
            self.assertLess(payload['progress'], 100)
            self.assertIn('disk full', payload['error_message'])
            self.assertNotIn('result', payload)
        self.assertEqual(TaskStatus.objects.get().status, 'failed')
        result = json.loads((self.output.parent / 'result.json').read_text('utf8'))
        self.assertNotEqual(result['status'], 'completed')
        for path in ('result/demo/', 'video/demo/', 'export/demo/', 'export-task-data/demo/',
                     'cells/demo/', 'frame/demo/0/'):
            self.assertGreaterEqual(self.client.get('/api/' + path).status_code, 400, path)

    def test_pre_existing_directory_and_historical_models_cannot_start_jobs(self):
        self.output.mkdir(parents=True)
        note = self.output / 'note'
        note.write_bytes(b'keep')
        self.assertEqual(self.client.post('/api/process/', self.post).status_code, 409)
        self.assertEqual(note.read_bytes(), b'keep')
        self.model.model_path = ''
        self.model.save()
        self.assertEqual(self.client.post('/api/process/', dict(self.post, task_id='another')).status_code, 404)
        self.assertFalse(Task.objects.exists())
        self.submit.assert_not_called()

    def test_queue_failure_and_duplicate_cannot_overwrite(self):
        self.submit.side_effect = RuntimeError('queue unavailable')
        self.assertEqual(self.client.post('/api/process/', self.post).status_code, 500)
        self.assertEqual(self.client.post('/api/process/', self.post).status_code, 409)
        self.assertEqual(self.status()['status'], 'failed')
        self.assertEqual(TaskStatus.objects.get().status, 'failed')
        self.assertEqual(Task.objects.count(), 1)

    def test_orphaned_job_is_reported_as_interrupted_after_restart(self):
        self.enqueue()
        self.assertFalse(_owner_exited(None))
        self.assertFalse(_owner_exited(_worker_owner()))
        self.assertFalse(_owner_exited('other-host:1:0'))
        # 同一个 PID 的启动时间已变，原工作进程已退出。
        TaskStatus.objects.update(worker_owner=_worker_owner().rsplit(':', 1)[0] + ':0')
        self.assertIn('中断', self.history()['error_message'])
        self.assertEqual(self.status()['status'], 'failed')
        self.assertEqual(TaskStatus.objects.get().status, 'failed')
