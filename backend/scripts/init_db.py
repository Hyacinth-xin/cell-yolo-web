#!/usr/bin/env python3
"""
MySQL 数据库初始化脚本
用于创建数据库
"""

import argparse
import os
import sys
import pymysql
from dotenv import load_dotenv
from init_data import init_root_user, check_and_fix_table_structure, init_import_model # 导入数据初始化函数

# 加载环境变量（从上一级目录加载 .env）
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))


class DatabaseInitializer:
    """数据库初始化类"""

    def __init__(self):
        """初始化数据库连接参数"""
        self.host = os.getenv('DB_HOST', 'localhost')
        self.port = int(os.getenv('DB_PORT', 3306))
        self.user = os.getenv('DB_USER', 'root')
        self.password = os.getenv('DB_PASSWORD', '')
        self.database = os.getenv('DB_NAME', 'cell_tracking')
        self.connection = None

    def connect(self):
        """连接到 MySQL 服务器"""
        try:
            self.connection = pymysql.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password
            )
            print(f"✓ 成功连接到 MySQL 服务器 ({self.host}:{self.port})")
            return True
        except pymysql.Error as e:
            print(f"✗ 连接 MySQL 服务器失败: {e}")
            return False

    def disconnect(self):
        """断开数据库连接"""
        if self.connection:
            try:
                self.connection.close()
                print("✓ 数据库连接已关闭")
            except Exception as e:
                print(f"关闭连接时出错: {e}")

    def create_database(self):
        """创建数据库（如果不存在）"""
        try:
            cursor = self.connection.cursor()
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS {self.database} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            print(f"✓ 数据库 '{self.database}' 创建成功或已存在")
            cursor.close()
            return True
        except pymysql.Error as e:
            print(f"✗ 创建数据库失败: {e}")
            return False

    def initialize(self, create_only=False):
        """执行完整的初始化流程"""
        print("=" * 50)
        print("开始初始化 MySQL 数据库")
        print("=" * 50)

        # 步骤 1: 连接到 MySQL 服务器
        if not self.connect():
            sys.exit(1)

        try:
            if not self.create_database():
                sys.exit(1)
        finally:
            self.disconnect()
        # 新装时先由 Django 迁移建表，之后再用 init_data.py 初始化。
        if create_only:
            return
        check_and_fix_table_structure()
        success = init_root_user()
        if success:
            success = init_import_model()
        sys.exit(0 if success else 1)


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--create-only', action='store_true', help='仅创建数据库，供迁移前使用')
    args = parser.parse_args()
    initializer = DatabaseInitializer()
    initializer.initialize(create_only=args.create_only)


if __name__ == "__main__":
    main()
