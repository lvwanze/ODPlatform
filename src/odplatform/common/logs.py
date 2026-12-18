"""日志配置（ADR 0009）。

业务代码只做两件事，不做任何配置：

    logger = logging.getLogger(__name__)
    logger.info("读取了 %d 个文件", n)

配置只在命令行入口调用一次 setup_logging()：

    业务代码 logger.info(...)           第三方库 / warnings.warn(...)
            │（向上传递）                          │
            ▼                                     ▼
    日志器 odplatform（放行全部级别）  ──▶  根日志器（第三方只放行警告及以上）
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
                终端处理器（标准错误）                   文件处理器（日志文件）
                日期时间 | 级别 | 位置 | 正文            同样的格式，再加函数名
                按级别上色；按 -v / -q 过滤              调试级别，含堆栈

终端和日志文件用同一种格式，一眼能看出“什么时候、什么级别、哪一行代码、说了什么”：

    2026-12-15 14:30:48 | 信息 | run.py:155       | 开始运行 helmet/data/20261215-143048-cad4
    2026-12-15 14:30:48 | 警告 | manifest.py:88   | 有 2 张图还没有标注

交互式终端里级别带颜色；日志文件在代码位置后面再加函数名，并记录调试级别的全部信息和堆栈。

命令的“结果”用 click.echo 写标准输出；“过程信息”用日志写标准错误。
这样执行 ``odp init > init.txt`` 时，文件里只有结果。
"""

import logging
import os
import sys
from pathlib import Path

LOGGER_NAME = "odplatform"  # 平台所有模块的日志器都在它下面：odplatform.common.paths ……
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
LOCATION_WIDTH = 26  # “文件名:行号”这一栏的宽度：大多数位置一样宽，竖线就能对齐

# 终端上的中文级别名：两个字，排起来是对齐的
LEVEL_NAMES = {
    logging.DEBUG: "调试",
    logging.INFO: "信息",
    logging.WARNING: "警告",
    logging.ERROR: "错误",
    logging.CRITICAL: "严重",
}

# ANSI 颜色码：Windows Terminal、PowerShell 7、macOS 和 Linux 的终端都认识
_COLORS = {
    logging.DEBUG: "\033[90m",  # 灰
    logging.INFO: "\033[32m",  # 绿
    logging.WARNING: "\033[1;33m",  # 黄，加粗
    logging.ERROR: "\033[1;31m",  # 红，加粗
    logging.CRITICAL: "\033[1;97;41m",  # 红底白字
}
_DIM, _CYAN, _RESET = "\033[2m", "\033[36m", "\033[0m"


def use_color(stream) -> bool:
    """这个输出流要不要上色。

    设置了环境变量 NO_COLOR（约定见 no-color.org）就不上色；设置了 FORCE_COLOR 就一定上色；
    否则只在交互式终端里上色。输出被重定向到文件或管道时，文件里不会混进颜色码。
    """
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return hasattr(stream, "isatty") and stream.isatty()


def _enable_windows_ansi() -> None:
    """让老式 Windows 控制台也能显示颜色；Windows Terminal 本来就支持，这里什么都不改。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-12)  # 标准错误
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # 开启虚拟终端处理
    except (AttributeError, OSError):  # 不是控制台（比如输出被重定向）就算了
        pass


class _Formatter(logging.Formatter):
    """日志格式：日期时间 | 级别 | 文件名:行号 | 正文。

    终端和日志文件共用这一个类：终端可以上色、只在 -v 时显示堆栈；日志文件不上色、在代码位置后面加函数名、
    总是写堆栈。多行的正文从第二行起对齐到最后一条竖线后面。
    """

    def __init__(self, *, color: bool = False, func: bool = False, traceback: bool = True) -> None:
        super().__init__(datefmt=DATE_FORMAT)
        self.color, self.func, self.traceback = color, func, traceback

    def _paint(self, code: str, text: str) -> str:
        return f"{code}{text}{_RESET}" if self.color else text

    def format(self, record: logging.LogRecord) -> str:
        when = self.formatTime(record, self.datefmt)
        level = LEVEL_NAMES.get(record.levelno, record.levelname)
        where = f"{record.filename}:{record.lineno}".ljust(LOCATION_WIDTH)
        if self.func:
            where = f"{record.filename}:{record.lineno} {record.funcName}"
        width = len(when) + 3 + 2 * len(level) + 3 + len(where) + 3  # 中文级别名在终端里占两倍宽度
        body = record.getMessage()
        if self.traceback and record.exc_info:
            body += "\n" + self.formatException(record.exc_info)
        body = body.replace("\n", "\n" + " " * width)  # 多行正文对齐到最后一条竖线后面
        bar = self._paint(_DIM, " | ")
        return (
            self._paint(_DIM, when)
            + bar
            + self._paint(_COLORS.get(record.levelno, ""), level)
            + bar
            + self._paint(_CYAN, where)
            + bar
            + body
        )


class _ThirdPartyFilter(logging.Filter):
    """第三方库的日志只放行警告及以上；平台自己的日志全部放行（再由处理器按级别过滤）。"""

    def filter(self, record: logging.LogRecord) -> bool:
        ours = record.name == LOGGER_NAME or record.name.startswith(LOGGER_NAME + ".")
        return ours or record.levelno >= logging.WARNING


def setup_logging(verbosity: int = 0) -> None:
    """配置日志。只在命令行入口调用；重复调用不会让日志打印两遍。

    Args:
        verbosity: -1 只显示警告和错误（-q）；0 显示一般信息（默认）；1 及以上再显示调试信息和堆栈（-v）。
    """
    if verbosity < 0:
        level = logging.WARNING
    elif verbosity == 0:
        level = logging.INFO
    else:
        level = logging.DEBUG

    root = logging.getLogger()
    for handler in list(root.handlers):  # 移除上一次 setup_logging 装上的终端处理器
        if getattr(handler, "_odp_terminal", False):
            root.removeHandler(handler)

    color = use_color(sys.stderr)
    if color:
        _enable_windows_ansi()
    terminal = logging.StreamHandler(sys.stderr)  # 过程信息一律写标准错误
    terminal._odp_terminal = True  # 做个标记，下次调用时能认出它
    terminal.setLevel(level)
    terminal.setFormatter(_Formatter(color=color, traceback=verbosity > 0))
    terminal.addFilter(_ThirdPartyFilter())
    root.addHandler(terminal)

    root.setLevel(logging.WARNING)  # 第三方库默认只产生警告及以上
    logging.getLogger(LOGGER_NAME).setLevel(logging.DEBUG)  # 平台日志全部产生，交给处理器过滤
    logging.captureWarnings(True)  # warnings.warn(...) 也走日志


def add_file_handler(path: Path) -> logging.Handler:
    """把全部日志（调试级别，和终端同样的格式，再加函数名和堆栈）额外写进 path，返回处理器以便之后移除。"""
    pkg = logging.getLogger(LOGGER_NAME)
    # 没调用过 setup_logging（比如在测试里）：仍要把调试信息写进文件
    if pkg.level == logging.NOTSET:
        pkg.setLevel(logging.DEBUG)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(_Formatter(func=True))
    handler.addFilter(_ThirdPartyFilter())
    logging.getLogger().addHandler(handler)
    return handler


def remove_handler(handler: logging.Handler) -> None:
    """移除并关闭 add_file_handler 返回的处理器。"""
    logging.getLogger().removeHandler(handler)
    handler.close()
