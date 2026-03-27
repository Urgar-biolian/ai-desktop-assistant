import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "memory.db")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # 1. 核心记忆表 (Key-Value)
    # 用于存：user_name, user_preference 等长期事实
    c.execute('''CREATE TABLE IF NOT EXISTS core_memory
                 (key TEXT PRIMARY KEY, value TEXT, updated_at TIMESTAMP)''')
    
    # 2. 对话历史表 (History)
    # 用于存：最近的 N 轮对话，作为 Context
    c.execute('''CREATE TABLE IF NOT EXISTS chat_history
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  role TEXT, 
                  content TEXT, 
                  created_at TIMESTAMP)''')
                  
    conn.commit()
    conn.close()

def get_core_memory(key: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT value FROM core_memory WHERE key=?", (key,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else None

def set_core_memory(key: str, value: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO core_memory (key, value, updated_at) VALUES (?, ?, ?)",
              (key, value, datetime.now()))
    conn.commit()
    conn.close()

def get_recent_history(limit=10):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT role, content FROM chat_history ORDER BY id DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    # 数据库取出来是倒序，转回正序
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]

def add_history(role: str, content: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO chat_history (role, content, created_at) VALUES (?, ?, ?)",
              (role, content, datetime.now()))
    conn.commit()
    conn.close()

def clear_history():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM chat_history")
    conn.commit()
    conn.close()

# 初始化
init_db()
