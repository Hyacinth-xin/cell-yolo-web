"""单机版测试只使用临时目录和 Django 测试数据库。"""
import os
import runpy
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase, override_settings

from backend.local_web import check_frontend
from launch_local import _backup_before_migrate
from .models import ModelFile, Task, User, Video


class ModeTests(SimpleTestCase):
    def read_settings(self, env):
        dotenv, driver = Mock(), Mock()
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'path', sys.path.copy()), \
                patch.dict(sys.modules, {'dotenv': dotenv, 'pymysql': driver}):
            config = runpy.run_path(str(settings.BASE_DIR / 'backend' / 'settings.py'))
        if config['LOCAL_MODE']:
            dotenv.load_dotenv.assert_not_called()
            driver.install_as_MySQLdb.assert_not_called()
        return config

    def test_local_secret_and_database_belong_to_the_selected_directory(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp).resolve() / '本地 数据'
            env = {'CELLTRACK_DATA_DIR': str(data), 'SECRET_KEY': 'dev-only'}
            config = self.read_settings(env)
            self.assertFalse(config['DEBUG'])
            self.assertEqual(config['DATABASES']['default']['NAME'], data / 'db.sqlite3')
            self.assertFalse(config['DEEPSEEK_API_KEY'])
            self.assertNotEqual(config['SECRET_KEY'], env['SECRET_KEY'])
            self.assertEqual(config['SECRET_KEY'], self.read_settings(env)['SECRET_KEY'])
            other = self.read_settings({'CELLTRACK_DATA_DIR': str(data.parent / 'second')})
            self.assertNotEqual(config['SECRET_KEY'], other['SECRET_KEY'])
        for value in ('', 'relative'):
            with self.assertRaises(ImproperlyConfigured):
                self.read_settings({'CELLTRACK_DATA_DIR': value})

    def test_mysql_configuration_still_available_without_local_mode(self):
        config = self.read_settings({'DB_NAME': 'fixture'})
        database = config['DATABASES']['default']
        self.assertEqual(database['ENGINE'], 'django.db.backends.mysql')
        self.assertEqual(database['NAME'], 'fixture')

    @patch('django.db.migrations.executor.MigrationExecutor')
    def test_only_an_existing_app_database_with_pending_migrations_is_backed_up(self, executor):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / 'db.sqlite3'
            folder = db.parent / 'backups'
            connection = Mock(settings_dict={'NAME': db})
            _backup_before_migrate(connection)
            self.assertFalse(folder.exists())
            with closing(sqlite3.connect(db)) as source:
                source.execute('CREATE TABLE users (username TEXT)')
                source.execute("INSERT INTO users VALUES ('fixture')")
                source.commit()
                connection.connection = source
                connection.introspection.table_names.return_value = ['users']
                executor.return_value.migration_plan.side_effect = [[('migration', False)], []]
                _backup_before_migrate(connection)
                _backup_before_migrate(connection)
            copy, = folder.glob('*.sqlite3')
            with closing(sqlite3.connect(copy)) as snapshot:
                self.assertEqual(snapshot.execute('SELECT * FROM users').fetchone(), ('fixture',))

    @override_settings(ROOT_URLCONF='backend.local_web', MIDDLEWARE=['backend.local_web.same_origin'])
    def test_frontend_entry_assets_and_vue_history(self):
        with TemporaryDirectory() as tmp, self.settings(FRONTEND_DIR=Path(tmp).resolve()):
            root = settings.FRONTEND_DIR
            (root / 'assets').mkdir()
            html = b'<script type="module" src="/assets/app.js"></script>'
            (root / 'index.html').write_bytes(html)
            with self.assertRaises(FileNotFoundError):
                check_frontend()
            (root / 'assets' / 'app.js').write_bytes(b'// fixture')
            check_frontend()
            for url in ('/', '/login', '/progress/test'):
                response = self.client.get(url)
                self.assertEqual(b''.join(response.streaming_content), html)
            js = self.client.get('/assets/app.js')
            self.assertEqual(js['Content-Type'], 'text/javascript')
            self.assertEqual(b''.join(js.streaming_content), b'// fixture')
            for url in ('/api/unknown/', '/assets/missing.js', '/assets/../index.html', '/media/'):
                self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post('/', HTTP_ORIGIN='http://localhost:5173').status_code, 403)


class AccountAndResourceTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve() / '安装 数据'
        mode = self.settings(LOCAL_MODE=True, DATA_DIR=self.base)
        mode.enable()
        self.addCleanup(mode.disable)
        self.signup = {'username': 'tester', 'password': 'local-test'}

    def post(self, path, data):
        return self.client.post('/api/' + path + '/', data, content_type='application/json')

    def test_register_login_preferences_and_deleted_account(self):
        signup = self.post('register', self.signup)
        self.assertEqual(signup.status_code, 201)
        user = signup.json()['user']
        self.assertEqual(self.client.session['celltrack_user_id'], user['id'])
        key = self.client.session.session_key
        for field in ('model_base_path', 'output_base_path'):
            path = Path(user[field])
            self.assertTrue(path.is_dir())
            self.assertIn(self.base, path.parents)
        self.assertEqual(self.post('login', self.signup).json()['user'], user)
        self.assertNotEqual(self.client.session.session_key, key)
        self.assertEqual(self.post('login', dict(self.signup, password='incorrect')).status_code, 401)
        self.assertEqual(self.post('update-user', {'username': 'tester', 'dark_mode': False}).status_code, 200)
        paths = {'username': 'tester', 'model_base_path': str(self.base / '模型'),
                 'output_base_path': str(self.base / '输出')}
        self.assertEqual(self.post('update-user-paths', paths).status_code, 200)
        updated = User.objects.get()
        self.assertFalse(updated.dark_mode)
        self.assertEqual(updated.model_base_path, paths['model_base_path'])
        self.assertEqual(updated.output_base_path, paths['output_base_path'])
        self.assertEqual(self.client.delete('/api/users/delete/?username=tester').status_code, 200)
        self.assertNotIn('celltrack_user_id', self.client.session)
        self.assertEqual(self.post('register', self.signup).status_code, 400)
        self.assertEqual(self.post('login', self.signup).status_code, 401)
        self.assertTrue(User.all_objects.get().is_deleted)

    def test_renames_preserve_paths_and_respect_deleted_resources(self):
        owner = User.objects.create(username='tester', output_base_path=str(self.base))
        session = self.client.session
        session['celltrack_user_id'] = owner.pk
        session.save()
        model = ModelFile.objects.create(user=owner, model_name='before', model_path='old.pt')
        video = Video.objects.create(user=owner, video_name='before.mp4', video_path='videos/1/old.mp4',
                                     total_frames=23, video_duration=2, file_size=123)
        path = self.base / video.video_path
        path.parent.mkdir(parents=True)
        path.write_bytes(b'original')
        Task.objects.create(user=owner, model=model, video=video, task_id='fixture')
        self.assertEqual(self.post('models/rename', dict(username='tester', old_model_name='before',
                                                         new_model_name='after')).status_code, 200)
        self.assertEqual(self.post('videos/rename', dict(username='tester', video_id=video.pk,
                                                         new_video_name='after.mp4')).status_code, 200)
        model.refresh_from_db()
        video.refresh_from_db()
        self.assertEqual((model.model_name, model.model_path), ('after', 'old.pt'))
        self.assertEqual((video.video_name, video.video_path), ('after.mp4', 'videos/1/old.mp4'))
        listing = self.client.get('/api/videos/?username=tester').json()['videos']
        self.assertEqual(listing[0]['total_frames'], 23)
        original = self.client.get('/api/original-video/fixture/')
        self.assertEqual(b''.join(original.streaming_content), b'original')
        video.soft_delete()
        self.assertEqual(self.client.get('/api/original-video/fixture/').status_code, 404)
        self.assertEqual(self.client.get('/api/videos/?username=tester').json()['videos'], [])
