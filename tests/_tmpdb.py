"""测试辅助：把 domain.memory 和 infrastructure.db 的 DB 指到临时文件，避免单测碰真实 lore.db。

另外提供 fake_dns()：出网相关的单测一律不联网，连 DNS 解析都用查表桩掉。
"""
import ipaddress, os, socket, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import infrastructure.sqlite_memory as memory
from domain.ports import set_memory, set_tasks
import infrastructure.sqlite_tasks as tasks
from infrastructure.bootstrap import configure
configure(); set_memory(memory); set_tasks(tasks)
import infrastructure.db as db


class TempDbMixin:
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self._old_db = memory.DB
        self._old_db_path = db.DB_PATH
        memory.DB = Path(self._tmp.name) / "test.db"
        db.DB_PATH = memory.DB
        # 案例库也指到临时目录：单测里被审稿/闸门插手的轮次不能写进仓库 logs/cases
        self._old_cases = os.environ.get("XIAOMAN_CASES_DIR")
        os.environ["XIAOMAN_CASES_DIR"] = str(Path(self._tmp.name) / "cases")
        configure(); set_memory(memory); set_tasks(tasks)
        memory.build()

    def tearDown(self):
        memory.DB = self._old_db
        db.DB_PATH = self._old_db_path
        if self._old_cases is None:
            os.environ.pop("XIAOMAN_CASES_DIR", None)
        else:
            os.environ["XIAOMAN_CASES_DIR"] = self._old_cases
        self._tmp.cleanup()
        super().tearDown()


def fake_dns(table=None):
    """返回一个替身 getaddrinfo：主机名查表，字面 IP 直接返回，表外主机名直接报错。

    netguard.safe_url/fetch 都先解析再判内网；用它打桩，单测既不发 HTTP 也不做真实 DNS。
    """
    table = dict(table or {})

    def _getaddrinfo(host, port=0, *args, **kwargs):
        try:
            ip = str(ipaddress.ip_address(host))     # 字面 IP：真实实现也不查 DNS
        except ValueError:
            if host not in table:
                raise AssertionError(f"测试不该解析这个主机名：{host}")
            ip = table[host]
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, int(port or 0)))]

    return _getaddrinfo
