"""名称规则与运行编号。"""

from datetime import datetime

import pytest

from odplatform.common.errors import InvalidNameError
from odplatform.common.naming import check_name, is_run_id, new_run_id


@pytest.mark.parametrize("name", ["helmet", "helmet-v2", "a", "data_2026", "0abc", "x" * 64])
def test_valid_names(name):
    """合法的名称原样返回。"""
    assert check_name(name) == name


@pytest.mark.parametrize(
    "name", ["", "Helmet", "安全帽", "helmet v2", "-abc", "_abc", "a.b", "a/b", "x" * 65]
)
def test_invalid_names(name):
    """空串、大写、中文、空格、以符号开头、超长的名称一律拒绝。"""
    with pytest.raises(InvalidNameError):
        check_name(name)


@pytest.mark.parametrize("name", ["con", "nul", "com1", "lpt9"])
def test_windows_reserved_names(name):
    """Windows 保留设备名（con、nul、com1……）拒绝，并说明原因。"""
    with pytest.raises(InvalidNameError) as info:
        check_name(name)
    assert "保留设备名" in info.value.message


def test_error_message_says_what_and_how():
    """错误信息说清是哪个名称，提示说清规则。"""
    with pytest.raises(InvalidNameError) as info:
        check_name("Helmet V2", "数据集名")
    assert "数据集名" in info.value.message
    assert info.value.hint  # 必须告诉用户规则是什么


def test_run_id_format():
    """运行编号的格式：年月日-时分秒-4 位十六进制。"""
    run_id = new_run_id(datetime(2026, 12, 14, 10, 30, 12))
    assert run_id.startswith("20261214-103012-")
    assert is_run_id(run_id)


def test_run_ids_sort_by_time():
    """运行编号按名字排序就是按时间排序。"""
    earlier = new_run_id(datetime(2026, 12, 14, 10, 0, 0))
    later = new_run_id(datetime(2026, 12, 14, 10, 0, 1))
    assert earlier < later


def test_same_second_rarely_collides():
    """同一秒生成 200 个编号，几乎不会重复（随机码有 65536 种）。"""
    moment = datetime(2026, 12, 14, 10, 0, 0)
    assert len({new_run_id(moment) for _ in range(200)}) >= 195


@pytest.mark.parametrize("text", ["20261214-1030-a7c1", "20261214-103012-A7C1", "abc", ""])
def test_is_run_id_rejects_bad_format(text):
    """格式不对的字符串不是运行编号。"""
    assert not is_run_id(text)
