"""命令行的表格输出：中英文混排时按显示宽度对齐，字节数写成便于阅读的大小。

终端里汉字等全角字符占两格，按字符个数补空格，中文表头和英文内容就会错位。
需要输出表格或列出大小的命令（例如 odp runs list、odp reset）都用这里的函数排版，不要各写一份。
"""

import unicodedata


def display_width(text: str) -> int:
    """字符串在终端里占几格：汉字等全角字符占 2 格，其他字符占 1 格。

    例如 ``display_width("helmet") == 6``，``display_width("数据集") == 6``。
    """
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def format_table(header: list[str], rows: list[list[str]]) -> list[str]:
    """把表头和各行排成左对齐的文本，列之间空两格，行尾不留空格。

    Args:
        header: 表头，每列一个字符串。
        rows: 各行，每行的列数必须与表头相同。

    Returns:
        排好的文本行：第一行是表头，之后每行对应 rows 中的一行。

    Raises:
        ValueError: 某一行的列数与表头不同。
    """
    for row in rows:  # 先检查列数：否则下面取 row[c] 时抛出的是看不懂的 IndexError
        if len(row) != len(header):
            raise ValueError(f"每行应有 {len(header)} 列，这一行有 {len(row)} 列：{row}")
    table = [header, *rows]
    widths = [max(display_width(row[c]) for row in table) for c in range(len(header))]
    return [
        "  ".join(
            cell + " " * (width - display_width(cell))  # 按显示宽度补空格，而不是按字符个数
            for cell, width in zip(row, widths, strict=True)
        ).rstrip()
        for row in table
    ]


def human_size(n: int) -> str:
    """字节数换成便于阅读的写法，按 1024 进位：1536 -> "1.5 KB"，不到 1 KB 的写整数。"""
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{n} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"
