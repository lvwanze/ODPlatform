"""命令行表格输出：中英文混排也能对齐，大小写成便于阅读的样子。"""

import pytest

from odplatform.cli.table import display_width, format_table, human_size


def test_display_width_counts_wide_characters_twice():
    """汉字和全角标点占 2 格，英文、数字、半角符号占 1 格。"""
    assert display_width("helmet") == 6
    assert display_width("数据集") == 6
    assert display_width("数据集 helmet") == 13
    assert display_width("（）") == 4


def test_columns_line_up_by_display_width():
    """中文表头、英文内容混排：每一列在终端里从同一格开始。"""
    lines = format_table(["编号", "状态"], [["20261214-103012-a7c1", "成功"], ["x", "失败"]])
    second_column = [
        display_width(line[: line.rindex(cell)])
        for line, cell in zip(lines, ["状态", "成功", "失败"], strict=True)
    ]
    assert len(set(second_column)) == 1


def test_no_trailing_spaces():
    """行尾不留空格：最后一列再短也不补齐。"""
    lines = format_table(["名称", "说明"], [["a", "很长很长的说明"], ["b", "短"]])
    assert all(line == line.rstrip() for line in lines)


def test_row_with_wrong_column_count_is_rejected():
    """某一行的列数与表头不同：直接报错，而不是悄悄截断。"""
    with pytest.raises(ValueError):
        format_table(["a", "b"], [["only-one"]])


def test_human_size_uses_1024_steps():
    """按 1024 进位，保留一位小数；不到 1 KB 的直接写字节数。"""
    assert human_size(0) == "0 B"
    assert human_size(1023) == "1023 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(3 * 1024**3) == "3.0 GB"
