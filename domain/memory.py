"""领域记忆端口：只转发到已注入的 repository，不 import infrastructure。"""
from domain import ports

def __getattr__(name):
    return getattr(ports.memory(), name)
