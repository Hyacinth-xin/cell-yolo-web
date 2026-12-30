"""单机试用版入口。仅在用户指定的独立 SQLite 数据目录中运行。"""
import argparse
import errno
import os
import sqlite3
import sys
import webbrowser
from contextlib import closing
from datetime import datetime
from pathlib import Path

from filelock import FileLock, Timeout


HOST = '127.0.0.1'
DEFAULT_PORT = 8765


def _backup_before_migrate(connection):
    """仅在升级已有业务库时保留升级前快照，包括尚未合并的 WAL 数据。"""
    from django.apps import apps
    from django.db.migrations.executor import MigrationExecutor

    database = Path(connection.settings_dict['NAME'])
    if not database.is_file() or not database.stat().st_size:
        return
    tables = {model._meta.db_table for model in apps.get_app_config('api').get_models()}
    if tables.isdisjoint(connection.introspection.table_names()):
        return
    executor = MigrationExecutor(connection)
    if not executor.migration_plan(executor.loader.graph.leaf_nodes()):
        return

    folder = database.parent / 'backups'
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / f'db-before-migrate-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3'
    target.touch(mode=0o600, exist_ok=False)
    try:
        with closing(sqlite3.connect(target)) as backup:
            connection.connection.backup(backup)
            if backup.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise RuntimeError('数据库备份校验失败，已停止升级。')
    except Exception:
        target.unlink()
        raise
    print(f'升级前已备份数据库至 {target}', flush=True)


def _bind(port):
    # 使用 Django 自带的线程服务器，限本机试用，无调试、自动重载或对外监听。
    from django.core.servers.basehttp import ThreadedWSGIServer, WSGIRequestHandler

    def bind(value):
        return ThreadedWSGIServer((HOST, value), WSGIRequestHandler, allow_reuse_address=False)

    try:
        return bind(DEFAULT_PORT if port is None else port)
    except OSError as exc:
        if port is not None or exc.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise
        return bind(0)


def _run(args):
    from django.conf import settings
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connection

    from backend.local_web import check_frontend

    application = get_wsgi_application()
    if not settings.LOCAL_MODE or connection.vendor != 'sqlite':
        raise RuntimeError('单机模式必须使用独立 SQLite 数据库。')
    try:
        check_frontend()
    except (ValueError, OSError, RuntimeError) as exc:
        raise RuntimeError(f'前端构建文件缺失或不完整，请重新安装。目录 {settings.FRONTEND_DIR}，{exc}') from exc
    call_command('check', databases=['default'])
    _backup_before_migrate(connection)
    call_command('migrate', interactive=False, verbosity=0)
    print(f'本地数据库和前端检查通过。数据目录 {settings.DATA_DIR}', flush=True)
    if args.check:
        return

    from api.services.cleanup import cleanup_expired

    with _bind(args.port) as server:
        for warning in cleanup_expired():
            print(warning, file=sys.stderr)
        connection.close()
        server.set_app(application)
        url = f'http://{HOST}:{server.server_port}/'
        print(f'慧眼识胞已启动 {url}  按 Ctrl+C 停止服务。', flush=True)
        if not args.no_browser:
            try:
                webbrowser.open(url)
            except (OSError, webbrowser.Error):
                print(f'请在浏览器打开 {url}', file=sys.stderr)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='检查前端和后端，迁移本地数据库后退出')
    parser.add_argument('--no-browser', action='store_true', help='不自动打开浏览器')
    parser.add_argument('--port', type=int, help=f'本地端口，默认 {DEFAULT_PORT}，0 为自动选择')
    args = parser.parse_args()
    if args.port is not None and not 0 <= args.port <= 65535:
        parser.error('端口必须在 0 到 65535 之间。')
    directory = Path(os.environ.get('CELLTRACK_DATA_DIR', ''))
    if not directory.is_absolute():
        parser.error('请通过安装脚本启动，或将 CELLTRACK_DATA_DIR 设置为绝对路径。')
    os.environ['DJANGO_SETTINGS_MODULE'] = 'backend.settings'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        # 避免两次双击引发并发迁移或启动两套任务队列。
        with FileLock(str(directory / '.celltrack.lock'), timeout=0):
            _run(args)
    except Timeout:
        parser.error('此数据目录已有程序在运行，请使用原窗口或关闭后重试。')
    except KeyboardInterrupt:
        print('本地服务已停止。')


if __name__ == '__main__':
    main()
