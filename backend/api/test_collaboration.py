"""隔离验证会话、项目访问、结果保留与实验室开关。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.test import Client, TestCase

from .models import Activity, ModelFile, ProjectTask, Submission, Task, User, Video


class CollaborationTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.alice, self.bob, self.admin = [self.account(n) for n in ('alice', 'bob', 'admin')]
        self.a, self.b, self.c = [self.browser(u) for u in (self.alice, self.bob, self.admin)]
        self.task = self.fixture(self.alice, 'private')
        self.fixture(self.bob, 'second')
        call_command('set_lab_admin', 'admin')
        response = self.post(self.a, '/api/projects/', name='轨迹研究')
        self.assertEqual(response.status_code, 201)
        self.project = '/api/projects/%s/' % response.json()['id']

    def account(self, name):
        home = self.root / name
        return User.objects.create(username=name, model_base_path=str(home / 'models'),
                                   output_base_path=str(home / 'outputs'))

    def browser(self, user):
        browser = Client()
        session = browser.session
        session['celltrack_user_id'] = user.pk
        session.save()
        return browser

    def fixture(self, user, tid):
        v = Video.objects.create(user=user, video_path='input.mp4', video_name='input')
        m = ModelFile.objects.create(user=user, model_path='valid.pt', model_name='valid')
        t = Task.objects.create(user=user, task_name='实验', task_id=tid, status='completed',
                                model=m, video=v, annotated_video_name='tracking_result.mp4')
        root = Path(user.output_base_path) / 'tasks' / tid
        (root / 'output').mkdir(parents=True)
        (root / 'output/tracking_result.mp4').write_bytes(b'video')
        (root / 'output/t0000.png').write_bytes(b'frame')
        (root / ('processed_cells_' + tid + '.csv')).write_bytes(b'data')
        (root / 'result.json').write_text(json.dumps(dict(task_id=tid, status='completed', cells=[],
                                           cell_count=0, total_frames=1, original_video_path='hidden')))
        Path(user.model_base_path).mkdir()
        (Path(user.model_base_path) / m.model_path).write_bytes(b'weight')
        (Path(user.output_base_path) / v.video_path).write_bytes(b'original')
        return t

    def post(self, browser, path, **values):
        return browser.post(path, values, content_type='application/json')

    def change(self, action, browser=None, status=200, **values):
        r = self.post(browser or self.a, self.project, action=action, **values)
        self.assertEqual(r.status_code, status, (action, r.content))
        return r

    def attach(self):
        self.change('add', member='bob')
        self.change('group', name='对照组')
        group_id = self.a.get(self.project).json()['groups'][0]['id']
        self.change('attach', task_id='private', sample='HT22-01', group_id=group_id)
        return ProjectTask.objects.get().pk

    def test_default_deny_with_lab_off_and_identity_from_cookie(self):
        for route in ('tasks/', 'lab/', 'projects/', 'models/', 'result/private/', 'ai/roles/'):
            self.assertEqual(Client().get('/api/' + route).status_code, 401)
        self.assertEqual(self.b.get('/api/tasks/?username=alice').status_code, 403)
        self.assertEqual([t['task_id'] for t in self.b.get('/api/tasks/').json()['tasks']], ['second'])
        self.assertEqual(self.b.delete('/api/users/delete/?username=alice').status_code, 403)
        self.assertEqual(self.post(self.b, '/api/update-user/', username='alice', dark_mode=True).status_code, 403)
        self.assertEqual(self.post(self.b, '/api/update-user-paths/', username='bob',
                         model_base_path=self.alice.model_base_path, output_base_path=self.bob.output_base_path).status_code, 400)
        self.assertEqual(self.b.get(self.project).status_code, 404)
        self.assertEqual(self.c.get('/api/result/private/').status_code, 404)
        self.assertEqual(self.a.post('/api/projects/', {'name':'X'}, HTTP_ORIGIN='https://invalid.example').status_code, 403)
        self.a.post('/api/logout/')
        self.assertEqual(self.a.get('/api/projects/').status_code, 401)

    def test_grants_do_not_leak_through_alternate_routes(self):
        item = self.attach()
        self.assertEqual(self.b.get(self.project).json()['items'], [])
        paths = ['status/private/', 'video/private/', 'original-video/private/', 'result/private/',
                 'frame/private/0/', 'cells/private/', 'cells/private/1/', 'trajectory-3d/private/']
        for path in paths:
            self.assertEqual(self.b.get('/api/' + path).status_code, 404, path)
        self.change('grant', item_id=item, member='bob', mode='view')
        for path in paths[:6]:
            response = self.b.get('/api/' + path)
            self.assertEqual(response.status_code, 200)
            response.close()
        self.assertNotIn('original_video_path', self.b.get('/api/result/private/').json())
        self.assertEqual(self.b.delete('/api/delete/private/').status_code, 404)
        for kind in ('export','export-task-data'):
            self.assertEqual(self.b.get(f'/api/{kind}/private/').status_code, 404)
        self.change('grant', item_id=item, member='bob', mode='export')
        r = self.b.get('/api/export/private/')
        self.assertEqual(r.status_code, 200)
        r.close()
        self.assertTrue(Activity.objects.filter(actor=self.bob, action__startswith='导出').exists())
        self.change('remove', member='bob')
        self.assertEqual(self.b.get('/api/result/private/').status_code, 404)
        self.assertEqual(self.b.get('/api/export/private/').status_code, 404)
        self.change('add', member='bob')
        self.assertEqual(self.b.get(self.project).json()['items'], [])

    def test_project_path_change_checks_content(self):
        from shutil import copytree
        self.attach()
        target = copytree(self.alice.output_base_path, self.root / 'moved')
        path = target / 'tasks/private/output/tracking_result.mp4'
        values = dict(username='alice', model_base_path=self.alice.model_base_path, output_base_path=str(target))
        path.write_bytes(b'other')
        self.assertEqual(self.post(self.a, '/api/update-user-paths/', **values).status_code, 400)
        path.write_bytes(b'video')
        self.assertEqual(self.post(self.a, '/api/update-user-paths/', **values).status_code, 200)

    def test_archived_grants_can_only_be_revoked(self):
        item = self.attach()
        self.change('grant', item_id=item, member='bob', mode='view')
        self.change('archive')
        self.assertEqual(self.b.get('/api/result/private/').status_code, 200)
        self.change('grant', item_id=item, member='bob', mode='export', status=409)
        self.change('grant', item_id=item, member='bob', mode='none')
        self.assertEqual(self.b.get('/api/result/private/').status_code, 404)
        self.change('grant', item_id=item, member='bob', mode='view', status=409)

    def test_departing_author_closes_pending_review_and_grants(self):
        self.change('add', member='bob')
        self.change('attach', self.b, task_id='second')
        item = ProjectTask.objects.get().pk
        self.change('grant', self.b, item_id=item, member='alice', mode='export')
        self.change('submit', self.b, item_id=item, member='alice')
        self.change('remove', member='bob')
        self.assertEqual(Submission.objects.get().status, 'returned')
        self.assertEqual(self.a.get('/api/result/second/').status_code, 404)
        self.assertEqual(self.b.get('/api/result/second/').status_code, 200)

    def test_review_rounds_and_frozen_state(self):
        item = self.attach()
        self.change('submit', item_id=item, member='alice', status=400)
        self.change('submit', item_id=item, member='bob')
        self.change('submit', item_id=item, member='bob', status=409)
        self.change('archive', status=409)
        first = Submission.objects.get().pk
        frame = self.b.get('/api/frame/private/0/')
        self.assertEqual(frame.status_code, 200)
        frame.close()
        self.assertEqual(self.b.get('/api/export/private/').status_code, 404)
        self.change('decide', item_id=item, version_id=first, decision='approved', status=403)
        self.change('decide', self.b, 400, item_id=item, version_id=first, decision='returned')
        self.change('decide', self.b, item_id=item, version_id=first, decision='returned', comment='复查首帧')
        self.assertEqual(self.b.get('/api/video/private/').status_code, 404)
        self.change('submit', item_id=item, member='bob', note='已核对')
        second = Submission.objects.latest('pk')
        self.assertEqual(second.number, 2)
        self.change('decide', self.b, item_id=item, version_id=second.pk, decision='approved')
        self.change('decide', self.b, 409, item_id=item, version_id=second.pk, decision='approved')
        self.change('detach', item_id=item, status=409)
        self.assertEqual(self.a.delete('/api/delete/private/').status_code, 409)
        self.assertEqual(self.post(self.a, '/api/storage/', username='alice', action='compact',
                                   task_id='private', confirm=True).status_code, 409)
        self.change('archive')
        self.change('group', name='实验组', status=409)
        self.assertEqual(self.a.get(self.project).json()['items'][0]['versions'][1]['comment'], '复查首帧')

    def test_lab_toggle_preserves_data_but_blocks_routes(self):
        self.assertFalse(self.c.get('/api/session/').json()['lab']['enabled'])
        self.assertEqual(self.c.get('/api/lab/').status_code, 404)
        self.assertEqual(self.post(self.b, '/api/lab/switch/', enabled=True).status_code, 404)
        self.assertEqual(self.post(self.c, '/api/lab/switch/', enabled=True).status_code, 200)
        self.assertEqual(self.b.get('/api/lab/').status_code, 403)
        for name in ('alice','bob'):
            self.assertEqual(self.post(self.c, '/api/lab/', action='member', member=name,
                                       curator=name=='alice').status_code, 200)
        self.assertEqual(self.post(self.b, '/api/lab/', action='publish', id=self.task.model_id).status_code, 403)
        self.assertEqual(self.post(self.a, '/api/lab/', action='publish', id=self.task.model_id).status_code, 200)
        mid = self.b.get('/api/lab/').json()['models'][0]['id']
        path = f'/api/lab/models/{mid}/'
        r = self.b.get(path)
        self.assertEqual(b''.join(r.streaming_content), b'weight')
        self.post(self.c, '/api/lab/switch/', enabled=False)
        self.assertEqual(self.b.get(path).status_code, 404)
        self.assertEqual(self.post(self.c, '/api/lab/', action='remove', member='bob').status_code, 404)
        self.assertEqual(self.a.get(self.project).status_code, 200)
        self.assertEqual(self.b.get('/api/video/private/').status_code, 404)
        self.post(self.c, '/api/lab/switch/', enabled=True)
        self.assertEqual(len(self.c.get('/api/lab/').json()['members']), 2)
        r = self.b.get(path)
        self.assertEqual(r.status_code, 200)
        r.close()

    @patch('api.views.task._workers.submit')
    def test_optional_project_on_submit_and_private_default(self, submit):
        pid = self.a.get(self.project).json()['id']
        self.change('group', name='对照组')
        group_id = self.a.get(self.project).json()['groups'][0]['id']
        args = dict(username='alice', video_id=self.task.video_id, model_name='valid')
        for tid, project, code in [('personal', None, 200), ('grouped', pid, 200), ('invalid', 900, 404)]:
            meta = dict(group_id=group_id, sample='S-1', conditions='对照') if project else {}
            r = self.post(self.a, '/api/process/', task_id=tid, project_id=project, **meta, **args)
            self.assertEqual(r.status_code, code, r.content)
        self.assertFalse(Task.all_objects.filter(task_id='invalid').exists())
        entry = ProjectTask.objects.get()
        self.assertEqual((entry.task.task_id, entry.sample, entry.conditions, entry.group_id),
                         ('grouped', 'S-1', '对照', group_id))
        r = self.post(self.a, '/api/process/', task_id='badgroup', project_id=pid, group_id=900, **args)
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Task.all_objects.filter(task_id='badgroup').exists())
        self.assertEqual(submit.call_count, 2)
