"""Only the worker imports the native extension."""

from math import gcd, prod

from alds.domain.packing3d.geometry import Row, Size


def pack(
    size: Size, items: list[Row], seconds: float, *, low: bool = False
) -> tuple[str, list[Row]]:
    import packingsolver.box as ps  # type: ignore[import-untyped]

    # Reduce the integer grid without rounding so common mm inputs stay small.
    factor = gcd(*size, *(v for item in items for v in item["size"]))
    grid = tuple(d // factor for d in size)
    if prod(grid) > 2**63 - 1:
        return "INVALID_INPUT", []
    builder = ps.InstanceBuilder()
    builder.set_objective(ps.Objective.OpenDimensionZ if low else ps.Objective.BinPacking)
    builder.add_bin_type(*grid, copies=1)
    weighted = all(i.get("weight_g") for i in items)
    if weighted:
        builder.set_static_stability(True)
    for i in items:
        builder.add_item_type(
            *(d // factor for d in i["size"]),
            copies=i["qty"],
            rotations=[getattr(ps.Rotation, k) for k in i["rotations"]],
            weight=i.get("weight_g") if weighted else None,
            maximum_weight_above=i.get("max_above_g") if weighted else None,
        )
    params = ps.OptimizeParameters()
    params.optimization_mode = ps.OptimizationMode.NotAnytimeSequential
    params.not_anytime_tree_search_queue_size = 16
    params.verbosity_level = 0
    params.time_limit = seconds
    out = ps.optimize(builder.build(), params)
    s = out.solution
    if not s.full() or not s.feasible() or s.number_of_bins() != 1:
        return ("INFEASIBLE" if out.is_proven_infeasible else "UNKNOWN"), []
    if weighted and (not s.stable() or not s.maximum_weight_above_feasible()):
        return "VALIDATION_FAILED", []
    return "FEASIBLE", [
        dict(
            type=r.item_type_id,
            pos=(r.x * factor, r.y * factor, r.z * factor),
            rotation=r.rotation.name,
        )
        for r in s.bin(0).items
    ]
