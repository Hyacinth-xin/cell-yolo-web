"""仅用于 manage.py test api，隔离测试库，不复用应用的 MySQL 配置。"""
from .settings import *  # noqa: F403

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
DEEPSEEK_API_KEY = ''
