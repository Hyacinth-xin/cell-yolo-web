"""纯合成坐标与隔离测试库，无需视频、权重或模型进程。"""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import TestCase

from .models import Cell, ModelFile, Task, User, Video
from .services.preprocess_data import process_and_save
from .services.video_processor import VideoProcessor


class ResultIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = User.objects.create(username='fixture', password_hash='unused')
        model = ModelFile.objects.create(user=user, model_name='fixture.pt')
        video = Video.objects.create(user=user, video_name='fixture.mp4')
        cls.task = Task.objects.create(user=user, model=model, video=video, task_id='fixture', status='processing')

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.task_dir = self.root / 'tasks' / self.task.task_id
        self.output = self.task_dir / 'output'
        self.output.mkdir(parents=True)
        self.mot = self.output / 'tracking_results_mot.txt'
        self.json_path = self.task_dir / 'result.json'
        self.csv_path = self.task_dir / 'processed_cells_fixture.csv'

    def collect(self):
        return VideoProcessor('fixture.pt', str(self.root))._generate_json_result(
            self.task.task_id, self.output, 4, 2.0, 'fixture.mp4', 'fixture.pt',
            parameters={'conf': 0.4, 'imgsz': 640, 'fps': 8}, video_sha256='a' * 64, model_sha256='b' * 64,
        )

    def prepare(self, conf=''):
        self.mot.write_text(
            f'1,1,0,0,4,6,{conf},0,1\n3,1,10,0,4,6,{conf},0,1\n4,1,15,0,4,6,{conf},0,1\n'
            f'1,2,40,0,4,6,{conf},0,1\n', encoding='utf-8',
        )
        return self.collect()

    def publish(self):
        return process_and_save(self.json_path, task_id=self.task.task_id)

    def read_csv(self):
        with self.csv_path.open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    def test_summary_and_details_agree_across_gaps_and_short_tracks(self):
        self.assertEqual(self.prepare()['status'], 'processing')
        result = self.publish()
        self.assertEqual(result, json.loads(self.json_path.read_text('utf-8')))
        self.assertEqual(result['parameters'], {'conf': 0.4, 'imgsz': 640, 'fps': 8})
        self.assertEqual(result['video_sha256'], 'a' * 64)
        self.assertEqual(result['model_sha256'], 'b' * 64)
        self.assertEqual(result['raw_cell_count'], 2)
        self.assertEqual(result['cell_count'], 1)
        self.assertEqual(result['row_count'], 3)
        self.assertEqual(len(result['tracking_data']), 4)
        track, = result['cells']
        self.assertEqual(track['cell_id'], '1')
        self.assertEqual(track['avg_velocity'], 5)
        self.assertIsNone(track['avg_conf'])
        self.assertEqual([frame['velocity']['speed'] for frame in track['frames']], [0, 5, 5])
        rows = self.read_csv()
        self.assertEqual([float(row['speed']) for row in rows], [0, 5, 5])
        self.assertEqual([row['motion_frame_gap'] for row in rows], ['0', '2', '1'])
        self.assertEqual(rows[1]['geometry'], 'bounding_box')
        self.assertEqual(rows[1]['conf'], '')
        self.assertEqual(float(rows[1]['motion_distance']), 10)
        cells = Cell.objects.order_by('frame')
        self.assertEqual(list(cells.values_list('speed', flat=True)), [0, 5, 5])
        self.assertEqual(cells[1].area, 24)
        self.assertEqual(cells[1].metrics_json['motion']['vx'], 5)
        self.assertIsNone(cells[1].conf)
        self.assertIsNone(cells[1].metrics_json['confidence'])

    def test_legacy_placeholder_is_missing_and_real_scores_are_preserved(self):
        self.prepare('1.0')
        legacy = self.publish()
        self.assertIsNone(legacy['tracking_data'][0]['conf'])
        self.assertIsNone(legacy['cells'][0]['avg_conf'])
        self.prepare('0.75')
        result = self.publish()
        self.assertEqual(result['cells'][0]['avg_conf'], 0.75)
        self.assertEqual(self.publish(), result)
        self.assertEqual(Cell.objects.count(), 3)
        self.assertEqual(Cell.objects.filter(conf=0.75).count(), 3)

    def test_no_detections_writes_empty_results_including_csv_header(self):
        self.mot.write_text('# MOT format: frame, track_id\n', encoding='utf-8')
        (self.output / 'tracking_summary.txt').write_text('总帧数: 4\n总检测记录数: 0\n', encoding='utf-8')
        self.collect()
        result = self.publish()
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['cells'], [])
        self.assertEqual(self.read_csv(), [])
        self.assertIn('track_id', self.csv_path.read_text('utf-8'))
        self.assertFalse(Cell.objects.exists())

    def test_missing_truncated_or_corrupt_input_cannot_become_a_zero_result(self):
        with self.assertRaises(FileNotFoundError):
            self.collect()
        for content in ['', '1,2,3,4', '# MOT format: frame\nnot-a-number,1,1,1,4,6,,0,1']:
            self.mot.write_text(content, encoding='utf-8')
            with self.assertRaises(ValueError):
                self.collect()
        for changes in [{'total_frames': 0}, {'tracking_data': None}, {'task_id': 'wrong'}]:
            data = self.prepare()
            data.update(changes)
            self.json_path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(ValueError):
                self.publish()
        data = self.prepare()
        data['tracking_data'].append(data['tracking_data'][0])
        self.json_path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '重复'):
            self.publish()
        self.assertFalse(self.csv_path.exists())
        self.assertFalse(Cell.objects.exists())

    def test_csv_write_failure_or_incomplete_csv_never_publishes(self):
        self.prepare()
        with patch('api.services.preprocess_data.save_to_csv', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.publish()

        def truncate(_rows, output):
            output.write_text('task_id,frame,track_id,speed,speed_unit,conf,geometry\n', encoding='utf-8')

        with patch('api.services.preprocess_data.save_to_csv', side_effect=truncate):
            with self.assertRaisesRegex(ValueError, 'CSV'):
                self.publish()
        self.assertFalse(Cell.objects.exists())
        self.assertFalse(self.csv_path.exists())
        self.assertEqual(json.loads(self.json_path.read_text('utf-8'))['status'], 'processing')

    def test_publish_error_rolls_back_rows_and_restores_previous_files(self):
        self.prepare('0.75')
        self.publish()
        csv_before = self.csv_path.read_bytes()
        self.prepare()
        json_before = self.json_path.read_bytes()
        replace = Path.replace

        def fail_json(source, destination):
            if destination == self.json_path and source.name == self.json_path.name:
                raise OSError('failed to publish result')
            return replace(source, destination)

        with patch.object(Path, 'replace', fail_json):
            with self.assertRaisesRegex(OSError, 'failed to publish'):
                self.publish()
        self.assertEqual(self.json_path.read_bytes(), json_before)
        self.assertEqual(self.csv_path.read_bytes(), csv_before)
        self.assertEqual(Cell.objects.filter(conf=0.75).count(), 3)
