"""领域端口：领域层只依赖这里，不 import infrastructure。"""
_llm = None

def set_llm(fn):
    global _llm
    _llm = fn

def chat(messages, **kwargs):
    if _llm is None:
        raise RuntimeError("LLM adapter not configured")
    return _llm(messages, **kwargs)

_memory = None

def set_memory(repo):
    global _memory
    _memory = repo

def memory():
    if _memory is None:
        raise RuntimeError("memory repository not configured")
    return _memory

_tasks = None

def set_tasks(repo):
    global _tasks
    _tasks = repo

def tasks():
    if _tasks is None:
        raise RuntimeError("task repository not configured")
    return _tasks
