"""启动装配：把具体实现注入领域端口。"""
from domain.ports import set_llm, set_memory, set_tasks
from infrastructure.llm import chat
from infrastructure import sqlite_memory
from infrastructure import sqlite_tasks

def configure():
    set_llm(chat)
    set_memory(sqlite_memory)
    set_tasks(sqlite_tasks)
