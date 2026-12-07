"""
网络工具：抓取网页并转为纯文本
"""

import logging
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from langchain.tools import tool

from ..config import settings
from .guard import blocked_host
from .result import err, ok

logger = logging.getLogger(__name__)

# 网页抓取读取的字节上限
MAX_FETCH_BYTES = 2_000_000
USER_AGENT = "shell-agent"


class HTMLTextExtractor(HTMLParser):
    """把 HTML 抽成纯文本，丢弃脚本与样式"""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self._skip = max(self._skip - 1, 0)

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self._parts.append(data.strip())

    def text(self) -> str:
        return "\n".join(self._parts)


def to_text(body: str, content_type: str) -> str:
    """按内容类型把响应体转成纯文本"""
    if "html" not in content_type:
        return body.strip()
    parser = HTMLTextExtractor()
    parser.feed(body)
    return parser.text()


@tool
def web_fetch(url: str, max_chars: int = 12000) -> str:
    """
    抓取网页并转为纯文本返回，仅支持 http/https，拒绝本机与内网地址

    Args:
        url: 完整 URL
        max_chars: 最多返回的字符数，默认 12000
    """
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return err(f"仅支持 http/https 链接: {url}")
        blocked = blocked_host(parsed.hostname or "")
        if blocked:
            logger.warning("拦截抓取地址: %s (%s)", url, blocked)
            return err(f"目标地址被安全策略拦截（{blocked}）")
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=settings.http_timeout) as response:
            status = response.status
            body = response.read(MAX_FETCH_BYTES).decode("utf-8", errors="replace")
            content_type = response.headers.get_content_type()
        text = to_text(body, content_type)
        logger.info("抓取网页: %s (%d 字符)", url, len(text))
        return ok(
            url=url,
            status=status,
            chars=len(text),
            truncated=len(text) > max_chars,
            content=text[:max_chars],
        )
    except HTTPError as e:
        logger.warning("抓取网页失败: %s (HTTP %s)", url, e.code)
        return err(f"抓取失败: HTTP {e.code}", status=e.code)
    except URLError as e:
        logger.warning("抓取网页失败: %s (%s)", url, e.reason)
        return err(f"抓取失败: {e.reason}")
    except Exception as e:  # noqa: BLE001
        logger.warning("抓取网页异常: %s", e)
        return err(f"抓取失败: {e}")
