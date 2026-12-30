"""所有上传与移除测试仅操作临时目录中的替身文件。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from .models import ModelFile, Task, TaskStatus, User, Video


class ResourceSafetyTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name) / '共享 目录'
        self.user = User.objects.create(
            username='owner', password_hash='test',
            model_base_path=str(self.base), output_base_path=str(self.base))
        self.video = Video.objects.create(user=self.user, video_name='x.mp4', video_path='videos/1/x.mp4')
        self.model = ModelFile.objects.create(user=self.user, model_name='a', model_path='a.pt')
        self.original = self.base / self.video.video_path
        self.original.parent.mkdir(parents=True)
        self.original.write_bytes(b'original')
        (self.base / 'a.pt').write_bytes(b'model')
        (self.base / 'other.txt').write_bytes(b'unrelated')
        session = self.client.session
        session['celltrack_user_id'] = self.user.pk
        session.save()
        self.owner = {'username': self.user.username}

    def upload(self, name, content):
        is_video = name.endswith('.mp4')
        url = '/api/upload/' if is_video else '/api/models/upload/'
        key = 'video' if is_video else 'model'
        return self.client.post(url, {**self.owner, key: SimpleUploadedFile(name, content)})

    def remove(self, resource):
        paths = {
            'model': ('/api/models/delete/', {'model_name': self.model.model_name}),
            'video': ('/api/videos/delete/', {'video_id': self.video.pk}),
            'account': ('/api/users/delete/', {}),
            'task': ('/api/delete/check/', {}),
        }
        url, params = paths[resource]
        from urllib.parse import urlencode
        return self.client.delete(url + '?' + urlencode({**self.owner, **params}))

    def task(self, state):
        task = Task.objects.create(
            user=self.user, video=self.video, model=self.model, task_id='check', task_name='check', status=state)
        TaskStatus.objects.create(task=task, status=state)
        directory = self.base / 'tasks' / 'check'
        directory.mkdir(parents=True)
        (directory / 'note.txt').write_bytes(b'keep')
        return task

    def test_no_overwrite_on_name_collision_or_resubmission(self):
        for name, expected in [('x.mp4', b'original'), ('a.pt', b'model')]:
            # 等长，但内容不同。
            self.assertEqual(self.upload(name, expected[::-1]).status_code, 409)
            self.assertIn(self.upload(name, expected).status_code, (200, 201))
        self.assertEqual(self.original.read_bytes(), b'original')
        self.assertEqual((self.base / 'a.pt').read_bytes(), b'model')
        self.assertEqual(Video.objects.count(), 1)
        self.assertEqual(ModelFile.objects.count(), 1)

    def test_unregistered_file_is_not_replaced_even_on_db_error(self):
        file = self.base / 'shared.pt'
        file.write_bytes(b'keep')
        self.assertEqual(self.upload(file.name, b'other').status_code, 409)
        with patch.object(ModelFile.objects, 'create', side_effect=OSError('test')):
            self.assertEqual(self.upload(file.name, b'keep').status_code, 500)
            self.assertEqual(self.upload('new.pt', b'new').status_code, 500)
        self.assertEqual(file.read_bytes(), b'keep')
        self.assertFalse((self.base / 'new.pt').exists())

    def test_invalid_upload_is_rolled_back(self):
        with patch('api.views.video.cv2.VideoCapture') as capture:
            capture.return_value.isOpened.return_value = False
            self.assertEqual(self.upload('bad.mp4', b'bad').status_code, 400)
            capture.return_value.release.assert_called_once()
        self.assertFalse(Video.all_objects.filter(video_name='bad.mp4').exists())
        self.assertFalse(list(self.base.rglob('bad.mp4')))

    def test_account_removal_keeps_shared_directory_and_archives_relations(self):
        self.task('completed')
        self.assertEqual(self.remove('account').status_code, 200)
        for model in (Task, TaskStatus, User, Video, ModelFile):
            self.assertFalse(model.objects.exists())
            self.assertTrue(model.all_objects.get().is_deleted)
        self.assertEqual((self.base / 'other.txt').read_bytes(), b'unrelated')
        self.assertEqual((self.base / 'a.pt').read_bytes(), b'model')
        self.assertEqual(self.original.read_bytes(), b'original')
        self.assertEqual((self.base / 'tasks/check/note.txt').read_bytes(), b'keep')

    def test_queued_task_cannot_be_removed_with_its_inputs(self):
        self.task('pending')
        for resource in ('task', 'video', 'model', 'account'):
            self.assertEqual(self.remove(resource).status_code, 409)
        self.assertTrue(Task.objects.exists())

    def test_soft_delete_then_upload_cannot_replace_the_original(self):
        self.task('completed')
        self.assertEqual(self.remove('video').status_code, 409)
        self.assertEqual(self.remove('model').status_code, 409)
        for resource in ('task', 'video', 'model'):
            self.assertEqual(self.remove(resource).status_code, 200)
        self.assertEqual((self.base / 'tasks/check/note.txt').read_bytes(), b'keep')
        self.assertEqual(self.client.get('/api/models/', self.owner).json()['models'], [])
        self.assertEqual(self.upload('a.pt', b'changed').status_code, 409)
        self.assertEqual(self.upload('x.mp4', b'changed').status_code, 409)
        self.assertFalse(Video.objects.exists())
        self.assertFalse(ModelFile.objects.exists())
        self.assertEqual(self.upload('a.pt', b'model').status_code, 201)
        self.assertEqual(self.upload('x.mp4', b'original').status_code, 200)
        self.assertEqual(Video.objects.get().pk, self.video.pk)
        self.assertEqual(ModelFile.objects.get().pk, self.model.pk)
