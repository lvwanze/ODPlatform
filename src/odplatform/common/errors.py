"""错误类型与退出码（ADR 0004）。

两类错误要分开处理：

- 用户能自己处理的错误（配置写错、名称不合法、找不到工作区……）：抛 OdpError 的子类。
  命令行只显示“错误：……”和“提示：……”，不显示堆栈。
- 程序缺陷：其他所有异常。保持原样抛出，保留完整堆栈，方便开发者定位。
"""

from enum import IntEnum


class ExitCode(IntEnum):
    """命令的退出码。脚本和持续集成服务器只看退出码，所以全项目统一约定。"""

    OK = 0  # 成功
    USER_ERROR = 1  # 用户能处理的错误
    USAGE = 2  # 命令用法错误（由 click 产生，比如参数写错）
    INTERRUPTED = 130  # 用户按了 Ctrl+C（Unix 惯例：128 + 信号编号 2）


class OdpError(Exception):
    """用户能自己处理的错误。

    Args:
        message: 发生了什么，一句话说清楚，例如“名称“Helmet”不合法”。
        hint: 怎么改，尽量给出可以照着做的提示；确实没有时可以省略。

    Attributes:
        exit_code: 命令行捕获后使用的退出码。子类一般不需要修改。
    """

    exit_code: int = ExitCode.USER_ERROR

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class WorkspaceError(OdpError):
    """找不到工作区，或者工作区不存在"""


class InvalidNameError(OdpError):
    """名称不符合命名规则。"""


class ConfigError(OdpError):
    """人写的配置文件有问题：语法错误，重复的键，顶层不是映射等。"""


class FileFormatError(OdpError):
    """程序生成的数据文件损坏或者格式不对，例如写一半被终端"""


class RunNotFoundError(OdpError):
    """按引用编号找不到运行，或者匹配到多个"""
