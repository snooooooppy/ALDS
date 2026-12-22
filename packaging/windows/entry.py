"""PyInstaller 入口：双击后启动本机工作台。"""

from __future__ import annotations

import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from alds_integration.launcher import main
    main()
