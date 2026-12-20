"""
药品多渠道配送优化模型

一个用于优化药品配送成本的智能运输规划系统，支持冷链车和温控箱两种运输方式。

版本: 2.0.0
作者: Transport Optimizer Team
许可证: MIT
"""

__version__ = "2.0.0"
__author__ = "Transport Optimizer Team"
__license__ = "MIT"

from .core.planner import TransportPlanner
from .core.graph import Graph
from .core.demands import DemandLoader
from .config.settings import Settings

__all__ = [
    "TransportPlanner",
    "Graph", 
    "DemandLoader",
    "Settings",
]
