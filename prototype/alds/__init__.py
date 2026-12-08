"""ALDS 应用包：临床冷链箱型推荐与成本比价工作台。

分层（依赖方向单向）::

    interface -> application -> adapters -> domain
                      \\            \\          |
                       +---------- infra <-----+

冻结内核 ``boxrec`` / ``volume_sim`` / ``run_volume_sim`` 保留在 ``prototype/``
根目录（字节不可改），由 :mod:`alds.domain.engine` 统一门面导出。
"""

__all__ = ["__version__"]

__version__ = "0.9.0"
