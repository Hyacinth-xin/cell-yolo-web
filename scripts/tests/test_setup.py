"""Offline checks for the order of MySQL setup, without loading .env or connecting."""
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class SetupTests(unittest.TestCase):
    def run_setup(self, *args):
        script = Path(__file__).resolve().parents[2] / 'backend/scripts/init_db.py'
        mysql, data = Mock(), Mock()
        modules = {'pymysql': mysql, 'dotenv': Mock(), 'init_data': data}
        with patch.dict(sys.modules, modules), patch.object(sys, 'argv', [str(script), *args]), \
                patch('builtins.print'):
            try:
                runpy.run_path(str(script), run_name='__main__')
            except SystemExit as result:
                self.assertEqual(result.code, 0)
        connection = mysql.connect.return_value
        connection.cursor.return_value.execute.assert_called_once()
        connection.close.assert_called_once()
        return data

    def test_pre_migration_setup_only_creates_database(self):
        data = self.run_setup('--create-only')
        self.assertEqual(data.mock_calls, [])

    def test_legacy_command_still_initializes_data(self):
        data = self.run_setup()
        data.check_and_fix_table_structure.assert_called_once()
        data.init_root_user.assert_called_once()
        data.init_import_model.assert_called_once()


if __name__ == '__main__':
    unittest.main()
