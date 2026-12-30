"""在临时目录和测试库中验证账号路径，避免访问实际用户文件。"""
import os
import runpy
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase

from .models import ModelFile, Task, User, Video


class AccountStorageTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / '用户 数据'
        self.credentials = {'username': '新用户', 'password': 'test-password'}

    def read_settings(self, **env):
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'path', sys.path.copy()), \
                patch.dict(sys.modules, {'dotenv': Mock(), 'pymysql': Mock()}):
            return runpy.run_path(str(settings.BASE_DIR / 'backend' / 'settings.py'))

    def register(self, **fields):
        data = {**self.credentials, **fields}
        return self.client.post('/api/register/', data, content_type='application/json')

    def test_mysql_root_default_and_invalid_config(self):
        for env in ({}, {'CELLTRACK_USER_STORAGE_ROOT': '  '}):
            config = self.read_settings(**env)
            self.assertEqual(config['USER_STORAGE_ROOT'], settings.BASE_DIR / '.user-storage')
        with self.assertRaisesRegex(ImproperlyConfigured, 'CELLTRACK_USER_STORAGE_ROOT'):
            self.read_settings(CELLTRACK_USER_STORAGE_ROOT='relative/path')

    def test_new_user_uses_configured_root_and_login_keeps_existing_paths(self):
        config = self.read_settings(CELLTRACK_USER_STORAGE_ROOT=str(self.root))
        with self.settings(LOCAL_MODE=False, USER_STORAGE_ROOT=config['USER_STORAGE_ROOT']):
            self.assertEqual(self.register().status_code, 201)
        user = User.objects.get()
        directory = self.root / user.username
        self.assertEqual(Path(user.model_base_path), directory / 'models')
        self.assertEqual(Path(user.output_base_path), directory / 'outputs')
        self.assertTrue((directory / 'models').is_dir())
        self.assertTrue((directory / 'outputs').is_dir())
        with self.settings(LOCAL_MODE=False, USER_STORAGE_ROOT=self.base / 'second'):
            login = self.client.post('/api/login/', self.credentials, content_type='application/json')
            self.assertEqual(login.json()['user']['output_base_path'], user.output_base_path)
            self.assertFalse((self.base / 'second').exists())

    def test_explicit_model_path_keeps_output_default(self):
        custom = self.base / '模型'
        with self.settings(LOCAL_MODE=False, USER_STORAGE_ROOT=self.root):
            response = self.register(model_base_path=str(custom), output_base_path=' ')
        self.assertEqual(response.status_code, 201)
        user = User.objects.get()
        self.assertEqual(Path(user.model_base_path), custom)
        self.assertTrue(custom.is_dir())
        self.assertEqual(Path(user.output_base_path), self.root / user.username / 'outputs')
        self.assertFalse((self.root / user.username / 'models').exists())

    def test_username_cannot_escape_storage_root(self):
        with self.settings(LOCAL_MODE=False, USER_STORAGE_ROOT=self.root):
            for username in ('..', '../escape', r'..\escape', 'C:escape'):
                self.assertEqual(self.register(username=username).status_code, 400)
        self.assertFalse(User.all_objects.exists())
        self.assertFalse(any(self.base.iterdir()))

    def test_local_mode_ignores_mysql_root(self):
        data = self.base / '本地'
        config = self.read_settings(CELLTRACK_DATA_DIR=str(data), CELLTRACK_USER_STORAGE_ROOT='invalid')
        with self.settings(LOCAL_MODE=config['LOCAL_MODE'], DATA_DIR=config['DATA_DIR'],
                           USER_STORAGE_ROOT=self.root):
            self.assertEqual(self.register().status_code, 201)
        user = User.objects.get()
        self.assertEqual(Path(user.model_base_path), data / 'users' / str(user.pk) / 'models')
        self.assertFalse(self.root.exists())


class PathUpdateTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.current = Path(tmp.name).resolve() / '当前'
        self.target = self.current.parent / '切换目标'
        self.user = User.objects.create(username='tester', **self.paths(self.current))
        session = self.client.session
        session['celltrack_user_id'] = self.user.pk
        session.save()
        self.model = ModelFile.objects.create(user=self.user, model_name='m', model_path='m.pt')
        self.video = Video.objects.create(user=self.user, video_name='v.mp4', video_path='videos/3/v.mp4')
        self.task = Task.objects.create(user=self.user, video=self.video, model=self.model,
                                        task_id='fixture', status='completed')
        self.files = ('models/m.pt', 'outputs/videos/3/v.mp4', 'outputs/tasks/fixture/result.json')

    @staticmethod
    def paths(root):
        return {'model_base_path': str(root / 'models'), 'output_base_path': str(root / 'outputs')}

    def update(self, **overrides):
        data = {'username': self.user.username, **self.paths(self.target), **overrides}
        return self.client.post('/api/update-user-paths/', data, content_type='application/json')

    def test_each_readable_file_must_remain_available_on_switch(self):
        for relative in self.files:
            with self.subTest(relative=relative):
                file = self.current / relative
                file.parent.mkdir(parents=True)
                file.write_bytes(b'fixture')
                response = self.update()
                self.assertEqual(response.status_code, 409)
                self.assertIn('重新登录', response.json()['error'])
                self.assertFalse(self.target.exists())
                self.user.refresh_from_db()
                self.assertEqual(Path(self.user.model_base_path), self.current / 'models')
                self.assertEqual(Path(self.user.output_base_path), self.current / 'outputs')
                file.unlink()

    def test_archived_results_preserved_but_already_missing_resources_do_not_block(self):
        for record in (self.task, self.model, self.video):
            record.soft_delete()
        original = self.current / self.files[-1]
        original.parent.mkdir(parents=True)
        original.write_bytes(b'{}')
        self.assertEqual(self.update().status_code, 409)
        copied = self.target / self.files[-1]
        copied.parent.mkdir(parents=True)
        copied.write_bytes(b'{}')
        self.assertEqual(self.update().status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(Path(self.user.output_base_path), self.target / 'outputs')
        self.assertTrue((self.target / 'models').is_dir())

    def test_running_task_holds_output_path_until_finished(self):
        for state in ('pending', 'processing'):
            Task.objects.filter(pk=self.task.pk).update(status=state)
            self.assertEqual(self.update().status_code, 409)
            self.assertFalse(self.target.exists())
        self.assertEqual(self.update(output_base_path=self.user.output_base_path).status_code, 200)
