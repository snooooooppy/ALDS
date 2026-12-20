"""命令行界面模块"""

import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .config.env_config import get_settings
from .config.settings import settings
from .core.planner import TransportPlanner
from .utils.logging_utils import setup_logging


def generate_default_output_filename(input_file: str) -> str:
    """根据输入文件名生成默认输出文件名，优先使用Excel格式"""
    input_path = Path(input_file)
    # 获取文件名（不包含扩展名）
    stem = input_path.stem
    # 生成Excel格式的文件名（更好的中文兼容性）
    return f"{stem}_plan.xlsx"

app = typer.Typer(
    name="transport-optimizer",
    help="药品多渠道配送优化模型 - 智能运输规划系统",
    add_completion=False,
)
console = Console()


@app.command()
def plan(
    config_file: str = typer.Option(
        None,
        "--config", "-c",
        help="配置文件路径 (支持 .toml, .env)"
    ),
    input_file: str = typer.Option(
        None,
        "--input", "-i",
        help="输入订单文件路径 (支持 .csv, .xlsx, .xls 格式)"
    ),
    dealers_file: str = typer.Option(
        None,
        "--dealers", "-d",
        help="经销商清单文件路径 (支持 .csv, .xlsx, .xls 格式)"
    ),
    graph_config: str = typer.Option(
        None,
        "--graph", "-g",
        help="运输网络配置文件路径"
    ),
    common_routes: str = typer.Option(
        None,
        "--common", "-c",
        help="常用路线配置文件路径"
    ),
    truck_config: str = typer.Option(
        None,
        "--truck", "-t",
        help="冷链车装载量文件路径"
    ),
    box_capacity: str = typer.Option(
        None,
        "--box-capacity", "-bc",
        help="温控箱装载量文件路径"
    ),
    box_price: str = typer.Option(
        None,
        "--box-price", "-bp",
        help="温控箱价格文件路径"
    ),
    output_file: str = typer.Option(
        None,
        "--output", "-o",
        help="输出文件路径 (默认为 {输入文件名}_plan.xlsx，支持 .xlsx/.csv 格式)"
    ),
    price_a: Optional[float] = typer.Option(None, "--price-a", help="A型温控箱单价"),
    price_b: Optional[float] = typer.Option(None, "--price-b", help="B型温控箱单价"),
    price_c: Optional[float] = typer.Option(None, "--price-c", help="C型温控箱单价"),
    price_d: Optional[float] = typer.Option(None, "--price-d", help="D型温控箱单价"),
    price_e: Optional[float] = typer.Option(None, "--price-e", help="E型温控箱单价"),
    log_level: str = typer.Option(
        "INFO",
        "--log-level",
        help="日志级别 (DEBUG, INFO, WARNING, ERROR)"
    ),
    no_console_log: bool = typer.Option(
        False,
        "--no-console-log",
        help="禁用控制台日志输出"
    ),
    log_file: str = typer.Option(
        None,
        "--log-file",
        help="日志文件路径"
    ),
):
    """执行运输规划优化"""
    
    # 加载配置（支持配置文件、环境变量等）
    config_path = Path(config_file) if config_file else None
    current_settings = get_settings(config_path)
    
    # 设置文件路径（使用默认值或用户指定）
    input_file_name = input_file or current_settings.default_input_csv
    input_path = current_settings.get_input_path(input_file_name)
    dealers_path = current_settings.get_input_path(dealers_file or current_settings.default_dealers_csv)
    graph_path = current_settings.get_input_path(graph_config or current_settings.default_graph_yaml)
    common_path = current_settings.get_input_path(common_routes or current_settings.default_common_route_yaml)
    truck_path = current_settings.get_input_path(truck_config or current_settings.default_truck_csv)
    box_cap_path = current_settings.get_input_path(box_capacity or current_settings.default_box_capacity_csv)
    box_price_path = current_settings.get_input_path(box_price or current_settings.default_box_price_csv) if box_price else None
    
    # 生成输出文件路径：如果未指定则根据输入文件名生成
    if output_file:
        output_path = current_settings.get_output_path(output_file)
    else:
        default_output_name = generate_default_output_filename(input_file_name)
        output_path = current_settings.get_output_path(default_output_name)
    
    # 初始化日志
    logger = setup_logging(
        log_file or current_settings.default_log_file,
        log_level,
        not no_console_log
    )
    
    try:
        # 验证必要文件存在
        required_files = [
            ("输入订单文件", input_path),
            ("经销商清单文件", dealers_path),
            ("运输网络配置文件", graph_path),
            ("常用路线配置文件", common_path),
            ("冷链车装载量文件", truck_path),
            ("温控箱装载量文件", box_cap_path),
        ]
        
        for name, path in required_files:
            if not path.exists():
                console.print(f"[red]错误: 未找到{name}: {path}[/red]")
                raise typer.Exit(1)
        
        console.print("[green]启动运输规划优化...[/green]")
        
        # 创建规划器
        planner = TransportPlanner.from_configs(graph_path, common_path)
        logger.info("规划器初始化完成")
        
        # 准备温控箱价格
        box_prices = {}
        if price_a is not None:
            box_prices["A"] = price_a
        if price_b is not None:
            box_prices["B"] = price_b
        if price_c is not None:
            box_prices["C"] = price_c
        if price_d is not None:
            box_prices["D"] = price_d
        if price_e is not None:
            box_prices["E"] = price_e
        
        # 执行规划
        plan = planner.plan_transport(
            input_path,
            dealers_path,
            truck_path,
            box_cap_path,
            box_price_path,
            box_prices if box_prices else None,
        )
        
        if not plan:
            console.print("[red]未生成任何规划方案[/red]")
            raise typer.Exit(1)
        
        # 保存结果
        planner.save_plan(plan, output_path)
        
        # 显示结果摘要
        _display_plan_summary(plan)
        console.print(f"[green]规划完成！结果已保存到: {output_path}[/green]")
        
    except Exception as e:
        logger.exception("规划过程中发生错误: %s", e)
        console.print(f"[red]规划失败: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def validate(
    config_dir: str = typer.Option(
        "input_tables",
        "--config-dir", "-d",
        help="配置文件目录"
    )
):
    """验证配置文件完整性"""
    console.print("[blue]验证配置文件...[/blue]")
    
    config_path = Path(config_dir)
    if not config_path.exists():
        console.print(f"[red]配置目录不存在: {config_path}[/red]")
        raise typer.Exit(1)
    
    # 检查必要文件
    required_files = [
        settings.default_input_csv,
        settings.default_dealers_csv,
        settings.default_graph_yaml,
        settings.default_common_route_yaml,
        settings.default_truck_csv,
        settings.default_box_capacity_csv,
    ]
    
    table = Table(title="配置文件验证结果")
    table.add_column("文件名", style="cyan")
    table.add_column("状态", style="magenta")
    table.add_column("路径", style="green")
    
    all_good = True
    for filename in required_files:
        file_path = config_path / filename
        if file_path.exists():
            status = "✅ 存在"
            style = "green"
        else:
            status = "❌ 缺失"
            style = "red"
            all_good = False
        
        table.add_row(filename, status, str(file_path))
    
    console.print(table)
    
    if all_good:
        console.print("[green]所有必要配置文件都存在！[/green]")
    else:
        console.print("[red]部分配置文件缺失，请检查配置[/red]")
        raise typer.Exit(1)


@app.command()
def web(
    port: int = typer.Option(8501, "--port", "-p", help="Web服务端口"),
    host: str = typer.Option("localhost", "--host", "-h", help="Web服务主机地址"),
):
    """启动Web界面应用"""
    try:
        import streamlit.web.cli as st_cli
        import importlib.util
        import sys
        
        # 通过已安装包定位 web_app 路径
        spec = importlib.util.find_spec("transport_optimizer.web_app")
        if spec is None or not getattr(spec, "origin", None):
            console.print("[red]错误: 未找到 transport_optimizer.web_app 模块，请确认包已正确安装[/red]")
            raise typer.Exit(1)
        app_path = spec.origin
        
        console.print(f"[green]启动Web界面...[/green]")
        console.print(f"[blue]访问地址: http://{host}:{port}[/blue]")
        console.print("[yellow]按 Ctrl+C 停止服务[/yellow]")
        
        # 设置Streamlit参数
        sys.argv = [
            "streamlit", "run", app_path,
            "--server.port", str(port),
            "--server.address", host,
            "--server.headless", "true",
            "--browser.gatherUsageStats", "false",
        ]
        
        st_cli.main()
        
    except ImportError:
        console.print("[red]错误: 请安装web依赖包：pip install transport-optimizer[web][/red]")
        raise typer.Exit(1)
    except KeyboardInterrupt:
        console.print("\n[yellow]Web服务已停止[/yellow]")
    except Exception as e:
        console.print(f"[red]启动Web服务失败: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def version():
    """显示版本信息"""
    from . import __version__, __author__
    console.print(f"Transport Optimizer v{__version__}")
    console.print(f"作者: {__author__}")


def _display_plan_summary(plan: list):
    """显示规划结果摘要"""
    if not plan:
        return
    
    # 统计数据
    total_cost = sum(r.get("total_cost", 0.0) for r in plan)
    truck_records = [r for r in plan if r.get("mode") == "truck"]
    box_records = [r for r in plan if r.get("mode") == "box"]
    
    cities = set(r.get("city") for r in plan)
    total_distance = sum(r.get("total_distance_km", 0.0) for r in plan)
    
    # 拼车统计
    carpool_records = [r for r in plan if r.get("carpool_optimized", False)]
    total_carpool_savings = sum(r.get("carpool_savings", 0) for r in plan)
    
    # 创建摘要表格
    table = Table(title="规划结果摘要")
    table.add_column("指标", style="cyan")
    table.add_column("数值", style="magenta")
    
    table.add_row("总成本", f"{total_cost:,.2f} 元")
    table.add_row("覆盖城市数", f"{len(cities)} 个")
    table.add_row("总距离", f"{total_distance:,.1f} 公里")
    table.add_row("冷链车方案", f"{len(truck_records)} 条")
    table.add_row("温控箱方案", f"{len(box_records)} 条")
    
    if carpool_records:
        table.add_row("🚗 拼车城市数", f"{len(carpool_records)} 个")
        table.add_row("🚗 节省配送点", f"{total_carpool_savings} 个")
        eta_savings = total_carpool_savings * 0.5
        table.add_row("🚗 节省时效", f"{eta_savings:.1f} 天")
    
    console.print(table)


def web_main():
    """Web应用主入口点"""
    try:
        import sys
        # 处理帮助请求，避免导入失败时报错
        if len(sys.argv) > 1 and sys.argv[1] in {"-h", "--help", "help"}:
            console.print("使用方法: transport-web\n\n"
                          "说明: 启动默认 Web 服务（等价于: transport-optimizer web -p 8501 -h localhost）。\n"
                          "如需自定义端口/地址，请使用: transport-optimizer web --help")
            return
        
        import streamlit.web.cli as st_cli
        import importlib.util
        
        # 通过已安装包定位 web_app 路径
        spec = importlib.util.find_spec("transport_optimizer.web_app")
        if spec is None or not getattr(spec, "origin", None):
            console.print("[red]错误: 未找到 transport_optimizer.web_app 模块，请确认包已正确安装[/red]")
            raise SystemExit(1)
        app_path = spec.origin
        
        # 默认参数（与 transport-optimizer web 一致）
        sys.argv = [
            "streamlit", "run", app_path,
            "--server.port", "8501",
            "--server.address", "localhost",
            "--server.headless", "true",
            "--browser.gatherUsageStats", "false",
        ]
        st_cli.main()
    except ImportError as e:
        console.print(f"[red]错误: 请安装web依赖包：pip install transport-optimizer[web][/red]")
        console.print(f"[red]导入错误详情: {e}[/red]")
        raise SystemExit(1)
    except Exception as e:
        console.print(f"[red]启动Web应用失败: {e}[/red]")
        raise SystemExit(1)


def main():
    """CLI主入口点"""
    try:
        app()
    except KeyboardInterrupt:
        console.print("\n[yellow]操作被用户中断[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print(f"[red]发生未预期的错误: {e}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
