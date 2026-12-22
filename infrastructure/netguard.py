"""出网防护：只允许 http(s) 公网地址，解析后再判内网，默认不跟随重定向。

tools/web.py 和 interfaces/qq_adapter.py 共用这一份，避免两套 SSRF 规则各自漂移。
"""
from __future__ import annotations
import ipaddress, socket, urllib.error, urllib.parse, urllib.request

BLOCKED_HOSTS = ("localhost", "metadata.google.internal")
DEFAULT_TIMEOUT = 8.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_NoRedirect)


def _addr_blocked(addr) -> bool:
    return bool(addr.is_private or addr.is_loopback or addr.is_link_local
                or addr.is_reserved or addr.is_multicast or addr.is_unspecified)


def safe_url(url: str, allow_local_ports: tuple = (), require_ext: str = "") -> bool:
    """公网 http(s) 才放行。

    allow_local_ports：显式允许的本机端口（例如 NapCat 自己的图片服务）；
    require_ext：非空时要求路径以它结尾（例如 ".jpg"）。
    """
    try:
        p = urllib.parse.urlparse(url or "")
    except Exception:
        return False
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    host = p.hostname.lower()
    if host in BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return False
    port = p.port or (443 if p.scheme == "https" else 80)
    loopback_ok = port in tuple(allow_local_ports or ())
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError):
        return False          # 解析不出来就不出网
    for info in infos:
        try:
            addr = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if _addr_blocked(addr) and not (loopback_ok and addr.is_loopback):
            return False
    if require_ext and not p.path.lower().endswith(require_ext):
        return False
    return True


def fetch(url: str, timeout: float = DEFAULT_TIMEOUT, limit: int = 200_000,
          headers: dict | None = None, allow_local_ports: tuple = ()):
    """不跟随重定向地取一次；返回 (status, content_type, bytes)。失败返回 (0, "", b"")。"""
    if not safe_url(url, allow_local_ports=allow_local_ports):
        return 0, "", b""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with OPENER.open(req, timeout=timeout) as r:
            return r.status, (r.headers.get("Content-Type") or ""), r.read(limit + 1)
    except urllib.error.HTTPError as exc:
        return exc.code, (exc.headers.get("Content-Type") or "" if exc.headers else ""), b""
    except Exception:
        return 0, "", b""
