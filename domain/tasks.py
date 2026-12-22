"""任务端口：只转发到已注入的 task repository。"""
from domain import ports

def __getattr__(name):
    return getattr(ports.tasks(), name)
