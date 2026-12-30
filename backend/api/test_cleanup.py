"""用临时目录和 Django 测试库验证回收站，不访问研究数据。"""
import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bcrypt
from django.db import DatabaseError
from django.test import Client, TestCase
from django.utils import timezone

from .models import Cell, ModelFile, Task, TaskStatus, User, Video
from .services.storage import OWNER_FILE, mark_task_directory


class CleanupTests(TestCase):
    url = '/api/storage/'

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name) / '测试 空间'
        self.owner = User.objects.create(
            username='researcher', password_hash=bcrypt.hashpw(b'example', bcrypt.gensalt(4)).decode(),
            output_base_path=str(self.base), model_base_path=str(self.base / 'models'))
        self.video = Video.objects.create(user=self.owner, video_name='input.mp4', video_path='videos/1/input.mp4')
        self.model = ModelFile.objects.create(user=self.owner, model_name='model', model_path='model.pt')
        self.original = self.base / self.video.video_path
        self.weights = Path(self.owner.model_base_path) / self.model.model_path
        for path in (self.original, self.weights):
            path.parent.mkdir(parents=True)
            path.write_bytes(b'keep')
        response = self.client.post('/api/login/', {'username': self.owner.username, 'password': 'example'},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session['celltrack_user_id'], self.owner.pk)

    def directory(self, task):
        return self.base / 'tasks' / task.task_id

    def archive(self, task):
        response = self.client.delete(f'/api/delete/{task.task_id}/')
        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)

    def task(self, name, *, deleted=True, age=None, marker=True, annotated=True):
        task = Task.objects.create(user=self.owner, video=self.video, model=self.model, task_id=name,
                                   task_name=name, status='completed', annotated_video_name='tracking_result.mp4')
        TaskStatus.objects.create(task=task, status='completed', total_frames=1, current_frame=1)
        Cell.objects.create(task=task, frame=1, track_id=1, bb_left=0, bb_top=0, bb_width=4, bb_height=4)
        root = self.directory(task)
        (root / 'frames').mkdir(parents=True)
        (root / 'output' / 'labels').mkdir(parents=True)
        if marker:
            mark_task_directory(task, root)
        result = dict(task_id=name, status='completed', cells=[{}], cell_count=1, row_count=1, total_frames=1)
        (root / 'result.json').write_text(json.dumps(result), encoding='utf-8')
        (root / f'processed_cells_{name}.csv').write_bytes(b'rows')
        (root / 'frames' / 't0000.png').write_bytes(b'frame')
        (root / 'output' / 't0000.png').write_bytes(b'preview')
        (root / 'output' / 'labels' / 't0000.txt').write_bytes(b'label')
        if annotated:
            (root / 'output' / 'tracking_result.mp4').write_bytes(b'video')
        if deleted:
            self.archive(task)
            if age is not None:
                Task.all_objects.filter(pk=task.pk).update(deleted_at=timezone.now() - timedelta(days=age))
        return task

    def overview(self):
        response = self.client.get(self.url, {'username': self.owner.username})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def post(self, action, task=None, **fields):
        data = dict(username=self.owner.username, action=action)
        if action != 'restore':
            data['confirm'] = True
        if task:
            data['task_id'] = task.task_id
        return self.client.post(self.url, {**data, **fields}, content_type='application/json')

    def snapshot(self, task):
        root = self.directory(task)
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def test_logout_ends_storage_session(self):
        task = self.task('before-logout')
        self.assertEqual(self.client.post('/api/logout/').status_code, 200)
        self.assertEqual(self.post('purge', task).status_code, 401)
        self.assertTrue(self.directory(task).exists())

    def test_current_login_and_explicit_confirmation_are_required(self):
        task = self.task('bound')
        anonymous = Client()
        data = dict(username=self.owner.username, action='purge', task_id=task.task_id, confirm=True)
        self.assertEqual(anonymous.get(self.url, data).status_code, 401)
        self.assertEqual(anonymous.post(self.url, data, content_type='application/json').status_code, 401)
        for value in (False, None, 1, 'true'):
            self.assertEqual(self.post('purge', task, confirm=value).status_code, 400)
        self.assertEqual(self.post('retention', retention_days=7, confirm=False).status_code, 400)
        self.assertTrue(self.directory(task).is_dir())
        self.assertTrue(Task.all_objects.get(pk=task.pk).is_deleted)

    def test_switching_login_keeps_the_previous_accounts_trash_private(self):
        task = self.task('private')
        other = User.objects.create(username='other', password_hash=self.owner.password_hash,
                                    output_base_path=str(self.base), model_base_path=str(self.base / 'other'))
        self.assertEqual(self.post('purge', task, username=other.username).status_code, 401)
        login = self.client.post('/api/login/', {'username': other.username, 'password': 'example'},
                                 content_type='application/json')
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.session['celltrack_user_id'], other.pk)
        self.assertEqual(self.client.get(self.url, {'username': other.username}).json()['tasks'], [])
        self.assertEqual(self.post('purge', task).status_code, 401)
        self.assertEqual(self.post('purge', task, username=other.username).status_code, 409)
        self.assertTrue(self.directory(task).is_dir())

    def test_restore_only_revives_rows_archived_together(self):
        task = self.task('restore', deleted=False)
        earlier = Cell.objects.get(task=task)
        earlier.pk = None
        earlier.track_id = 2
        earlier.save()
        earlier.soft_delete()
        Cell.all_objects.filter(pk=earlier.pk).update(deleted_at=timezone.now() - timedelta(days=1))
        self.archive(task)
        self.assertFalse(Cell.objects.filter(task=task).exists())
        self.assertFalse(TaskStatus.objects.filter(task=task).exists())
        before = self.snapshot(task)
        self.model.soft_delete()
        with self.assertLogs('api.views.storage', 'WARNING'):
            self.assertEqual(self.post('restore', task).status_code, 409)
        self.model.restore()
        response = self.post('restore', task)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['freed_bytes'], 0)
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())
        self.assertTrue(TaskStatus.objects.filter(task=task).exists())
        self.assertEqual(Cell.objects.get(task=task).track_id, 1)
        self.assertTrue(Cell.all_objects.get(pk=earlier.pk).is_deleted)
        self.assertEqual(self.snapshot(task), before)
        self.assertEqual(self.post('purge', task).status_code, 409)

    def test_purge_reclaims_only_task_files_and_related_rows(self):
        task = self.task('remove')
        sibling = self.task('keep', deleted=False)
        unchanged = self.snapshot(sibling)
        size = sum(map(len, self.snapshot(task).values()))
        usage = self.overview()['usage']
        self.assertEqual(usage['trash'], size)
        self.assertEqual(usage['intermediate'], len(b'framepreview'))
        response = self.post('purge', task)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['freed_bytes'], size)
        self.assertFalse(Task.all_objects.filter(pk=task.pk).exists())
        self.assertFalse(Cell.all_objects.filter(task=task).exists())
        self.assertFalse(TaskStatus.all_objects.filter(task=task).exists())
        self.assertFalse(self.directory(task).exists())
        self.assertEqual(self.snapshot(sibling), unchanged)
        self.assertEqual(self.original.read_bytes(), b'keep')
        self.assertEqual(self.weights.read_bytes(), b'keep')
        self.assertEqual(self.overview()['usage']['trash'], 0)

    def test_legacy_trajectory_plot_survives_compaction_and_is_purged_with_its_task(self):
        task = self.task('legacy-plot', deleted=False, marker=False)
        root = self.directory(task)
        plot = root / 'plots' / 'trajectory_3d.png'
        plot.parent.mkdir()
        plot.write_bytes(b'trajectory')
        before = self.snapshot(task)
        overview = self.overview()
        self.assertTrue(overview['tasks'][0]['can_compact'])
        self.assertEqual(overview['usage']['tasks'], sum(map(len, before.values())))
        self.assertEqual(overview['usage']['intermediate'], len(b'framepreview'))

        with patch('api.services.cleanup.validate_video'):
            response = self.post('compact', task)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['freed_bytes'], len(b'framepreview'))
        del before['frames/t0000.png'], before['output/t0000.png']
        self.assertEqual(self.snapshot(task), before)

        self.archive(task)
        self.assertTrue(self.overview()['tasks'][0]['can_purge'])
        response = self.post('purge', task)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['freed_bytes'], sum(map(len, before.values())))
        self.assertFalse(root.exists())
        self.assertFalse(Task.all_objects.filter(pk=task.pk).exists())
        self.assertEqual(self.original.read_bytes(), b'keep')
        self.assertEqual(self.weights.read_bytes(), b'keep')

    def test_unknown_plot_files_and_wrong_directory_shapes_block_cleanup(self):
        cases = ('plots/other.png', 'plots/notes.txt', 'plots/sub/trajectory_3d.png',
                 'plots', 'plots/trajectory_3d.png/')
        for index, name in enumerate(cases):
            with self.subTest(path=name):
                task = self.task(f'unexpected-plot-{index}', deleted=False)
                path = self.directory(task) / name
                if name.endswith('/'):
                    path.mkdir(parents=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'private')
                before = self.snapshot(task)
                with self.assertLogs('api.views.storage', 'WARNING'), patch('api.services.cleanup.validate_video'):
                    self.assertEqual(self.post('compact', task).status_code, 409)
                    self.archive(task)
                    self.assertEqual(self.post('purge', task).status_code, 409)
                self.assertTrue(path.exists())
                self.assertEqual(self.snapshot(task), before)
                self.assertTrue(Task.all_objects.get(pk=task.pk).is_deleted)

    def test_empty_uses_confirmed_list_and_preserves_new_and_mixed_directories(self):
        first = self.task('first', marker=False)
        second = self.task('second')
        ids = [t['task_id'] for t in self.overview()['tasks'] if t['can_purge']]
        self.assertCountEqual(ids, ['first', 'second'])
        late = self.task('later')
        # 确认界面打开后，用户把笔记放进了其中一个目录。
        notes = self.directory(second) / 'notes.txt'
        notes.write_bytes(b'private notes')
        for values, status in (([], 400), (['first', 'first'], 400), (['first', 'missing'], 409)):
            self.assertEqual(self.post('empty', task_ids=values).status_code, status)
            self.assertTrue(self.directory(first).exists())
        with self.assertLogs('api.views.storage', 'WARNING'):
            response = self.post('empty', task_ids=ids)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['warnings'])
        self.assertFalse(self.directory(first).exists())
        self.assertEqual(notes.read_bytes(), b'private notes')
        self.assertTrue(self.directory(late).is_dir())
        self.assertCountEqual(Task.all_objects.values_list('task_id', flat=True), ['second', 'later'])

    def test_retention_is_opt_in_and_applies_only_to_expired_entries(self):
        self.task('old', age=40)
        self.task('middle', age=9)
        self.task('recent', age=3)
        initial = self.overview()
        self.assertEqual(initial['retention_days'], 0)
        self.assertEqual(len(initial['tasks']), 3)
        for value in (True, -1, 14, '7'):
            self.assertEqual(self.post('retention', retention_days=value).status_code, 400)
        for days, expected in ((30, ['middle', 'recent']), (7, ['recent']), (0, ['recent', 'keep'])):
            self.assertEqual(self.post('retention', retention_days=days).status_code, 200)
            if days == 0:
                self.task('keep', age=100)
            overview = self.overview()
            self.assertEqual(overview['retention_days'], days)
            self.assertCountEqual([item['task_id'] for item in overview['tasks']], expected)
            self.assertCountEqual([p.name for p in (self.base / 'tasks').iterdir()], expected)

    def test_foreign_marker_and_paths_used_as_another_accounts_inputs_are_protected(self):
        foreign = self.task('foreign')
        (self.directory(foreign) / OWNER_FILE).write_text('{}', encoding='utf-8')
        shared = self.task('shared')
        other = User.objects.create(username='other', password_hash='unused',
                                    output_base_path=str(self.base), model_base_path=str(self.base / 'other'))
        video = self.directory(shared) / 'output' / 'tracking_result.mp4'
        Video.objects.create(user=other, video_name='reference.mp4', video_path=str(video))
        for item in self.overview()['tasks']:
            self.assertFalse(item['can_purge'])
        for task in (foreign, shared):
            before = self.snapshot(task)
            with self.assertLogs('api.views.storage', 'WARNING'):
                self.assertEqual(self.post('purge', task).status_code, 409)
            self.assertEqual(self.snapshot(task), before)
            self.assertTrue(Task.all_objects.filter(pk=task.pk).exists())

    def test_database_failure_restores_staged_task_files_and_all_rows(self):
        task = self.task('undo')
        before = self.snapshot(task)
        with self.assertLogs('api.views.storage', 'WARNING'), patch.object(
                Task, 'delete', side_effect=DatabaseError('failed commit')) as delete:
            self.assertEqual(self.post('purge', task).status_code, 409)
        delete.assert_called_once()
        self.assertEqual(self.snapshot(task), before)
        self.assertEqual(list((self.base / 'tasks').iterdir()), [self.directory(task)])
        self.assertTrue(Task.all_objects.get(pk=task.pk).is_deleted)
        self.assertTrue(TaskStatus.all_objects.get(task=task).is_deleted)
        self.assertTrue(Cell.all_objects.get(task=task).is_deleted)

    def test_compact_keeps_all_frames_when_a_video_is_missing(self):
        missing_output = self.task('no-output', deleted=False, annotated=False)
        missing_input = self.task('no-input', deleted=False)
        for task in (missing_output, missing_input):
            if task == missing_input:
                Video.objects.filter(pk=self.video.pk).update(video_path='missing.mp4')
            before = self.snapshot(task)
            with self.assertLogs('api.views.storage', 'WARNING'):
                self.assertEqual(self.post('compact', task).status_code, 409)
            self.assertEqual(self.snapshot(task), before)
            self.assertFalse(Task.objects.get(pk=task.pk).is_compact)

    def test_compact_restores_staged_frames_on_database_failure(self):
        task = self.task('undo-compact', deleted=False)
        before = self.snapshot(task)
        with self.assertLogs('api.views.storage', 'WARNING'), patch('api.services.cleanup.validate_video'), patch.object(
                Task, 'save', side_effect=DatabaseError('failed update')) as save:
            self.assertEqual(self.post('compact', task).status_code, 409)
        save.assert_called_once()
        self.assertEqual(self.snapshot(task), before)
        self.assertFalse(Task.objects.get(pk=task.pk).is_compact)
        self.assertEqual(list((self.base / 'tasks').iterdir()), [self.directory(task)])
