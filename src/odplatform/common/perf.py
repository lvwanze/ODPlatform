"""计时工具（ADR 0011）：先量，再改。

| 工具 | 用途 | 会不会重复执行被测代码 |
| --- | --- | --- |
| ``with timer("名称"):`` | 计一段代码 | 不会 |
| ``@timed("模板")`` | 计每次函数调用，名称可以从参数取值 | 不会 |
| ``benchmark(函数, repeat=)`` | 性能测试：预热后重复执行，看耗时分布 | 会 |

在一次运行之中计时，每条记录写进该运行目录的 perf.jsonl；运行结束时按名称汇总，
写进 run.json 的 summary.perf。计时一律用 time.perf_counter：它是专门用来计时的高精度时钟，
不受系统改时间的影响。
"""

import functools
import inspect
import logging
import math
import statistics
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from odplatform.common.fileio import append_jsonl, read_jsonl
from odplatform.common.run import Run, current_run

logger = logging.getLogger(__name__)

PERF_FILE = "perf.jsonl"


@dataclass
class Timing:
    """一次计时的结果。with 块结束后 seconds 才有值。"""

    name: str
    seconds: float = 0.0
    ok: bool = True  # 被计时的代码是否正常结束（抛异常时为 False）


@contextmanager
def timer(name: str) -> Iterator[Timing]:
    """计一段代码的耗时。

    用法::

        with timer("读取标注") as t:
            samples = read_all(files)
        logger.info("读取用了 %s", format_seconds(t.seconds))

    Args:
        name: 计时项的名称。在循环里可以拼接，例如 f"读取:{fmt}"，让每一项有自己的名字。

    Yields:
        Timing 对象；with 块结束后 seconds 才有值。
    """
    timing = Timing(name)
    start = time.perf_counter()
    try:
        yield timing
    except BaseException:
        timing.ok = False  # 出错也要记下用了多久，排查问题时有用
        raise
    finally:
        timing.seconds = time.perf_counter() - start
        logger.debug("%s 用时 %s", name, format_seconds(timing.seconds))
        run = current_run()
        if run is not None:  # 在一次运行之中：记进这次运行的 perf.jsonl
            _record(run, timing)


def timed(template: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """计时装饰器：每次调用被装饰的函数都计一次时。

    用法::

        @timed("读取:{fmt}")          # {fmt} 取自调用时的实参
        def read(path, fmt): ...

    Args:
        template: 计时项名称的模板，可以用 {参数名} 引用函数的参数（包括默认值）。
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        signature = inspect.signature(func)

        @functools.wraps(func)  # 保留原函数的名字和文档
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = signature.bind(*args, **kwargs)  # 把实参对应到参数名上
            bound.apply_defaults()
            with timer(template.format(**bound.arguments)):
                return func(*args, **kwargs)

        return wrapper

    return decorator


def benchmark(
    func: Callable[..., Any], *args: Any, repeat: int = 20, warmup: int = 3, **kwargs: Any
) -> dict[str, float]:
    """性能测试：先预热 warmup 次，再重复执行 repeat 次，统计耗时分布（秒）。

    预热是为了排除第一次调用的额外开销（导入、缓存、显卡初始化等）。
    benchmark 会重复执行被测代码，所以不写进运行记录，由调用者决定怎么保存结果。

    Returns:
        {"repeat", "mean_s", "median_s", "p95_s", "min_s", "max_s"}
    """
    for _ in range(warmup):
        func(*args, **kwargs)
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        func(*args, **kwargs)
        times.append(time.perf_counter() - start)
    times.sort()
    return {
        "repeat": repeat,
        "mean_s": statistics.fmean(times),
        "median_s": statistics.median(times),
        "p95_s": _percentile(times, 0.95),
        "min_s": times[0],
        "max_s": times[-1],
    }


def summarize_perf(path: Path) -> dict[str, dict[str, float]]:
    """把 perf.jsonl 里的记录按名称汇总：次数、总耗时、平均、P95、最大（秒）。"""
    groups: dict[str, list[float]] = {}
    for record in read_jsonl(path):
        groups.setdefault(record["name"], []).append(record["seconds"])
    summary = {}
    for name, values in groups.items():
        values.sort()
        summary[name] = {
            "count": len(values),
            "total_s": round(sum(values), 6),
            "mean_s": round(statistics.fmean(values), 6),
            "p95_s": round(_percentile(values, 0.95), 6),
            "max_s": round(values[-1], 6),
        }
    return summary


def format_seconds(seconds: float) -> str:
    """把秒数写成人好读的样子：0.000012 -> "12 µs"，0.0123 -> "12.3 ms"，75 -> "1 分 15 秒"。"""
    if seconds < 1e-3:
        return f"{seconds * 1e6:.0f} µs"
    if seconds < 1:
        return f"{seconds * 1e3:.1f} ms"
    if seconds < 60:
        return f"{seconds:.2f} 秒"
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes)} 分 {rest:.0f} 秒"


def _percentile(sorted_values: list[float], q: float) -> float:
    """最近秩法求分位数：排好序的列表里第 ceil(q·n) 个值。"""
    rank = max(1, math.ceil(q * len(sorted_values)))
    return sorted_values[rank - 1]


def _record(run: Run, timing: Timing) -> None:
    """把一次计时写进运行的 perf.jsonl，并登记“运行结束时汇总”的回调。"""
    append_jsonl(
        run.path(PERF_FILE),
        {"name": timing.name, "seconds": round(timing.seconds, 6), "ok": timing.ok},
    )
    run.on_close(_summarize_into)  # 重复登记只算一次


def _summarize_into(run: Run) -> None:
    """运行结束时调用：把计时汇总写进 summary.perf。"""
    run.summary["perf"] = summarize_perf(run.path(PERF_FILE))
