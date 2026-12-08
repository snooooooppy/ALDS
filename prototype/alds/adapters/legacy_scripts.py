"""旧脚本边界：``/api/selftest`` 需要时才加载通道 S 的演示/扩展性脚本。

生产模块启动图不再 import ``run_demo`` / ``verify_extensibility``；
只有自检请求会走到这里（函数内 import）。
"""
from __future__ import annotations


def demo_regression() -> dict:
    """实测 run_demo 的 35/35（纯内存，不改数据目录）。"""
    try:
        import run_demo as RD

        ctx = RD.load_all()
        r = RD.run_pipeline(ctx, {"O004": "S1"})
        r2 = RD.run_pipeline(ctx, {"O004": "S1"})
        checks = RD.verify(ctx, r, r2)
        return {"passed": sum(1 for x in checks if x["pass"]), "total": len(checks)}
    except Exception as exc:  # 自检不得抛
        return {"passed": 0, "total": 35, "error": str(exc)}


def ext_regression() -> dict:
    """实测 verify_extensibility 的 5/5（临时文件由其 finally 清理）。"""
    try:
        import verify_extensibility as VE

        rc = VE.main()
        return {"passed": 5 if rc == 0 else 0, "total": 5}
    except Exception as exc:  # 自检不得抛
        return {"passed": 0, "total": 5, "error": str(exc)}


__all__ = ["demo_regression", "ext_regression"]
