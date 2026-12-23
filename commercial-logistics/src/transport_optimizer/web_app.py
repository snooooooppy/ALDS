import streamlit as st
import pandas as pd
import time
import io
import sys
from pathlib import Path
from datetime import datetime
import tempfile
import os
import logging
from threading import get_ident
from urllib.request import Request, urlopen
from urllib.parse import unquote
from io import StringIO
import inspect
import importlib.util, streamlit.web.cli as st_cli, sys
from openpyxl import load_workbook
from openpyxl.styles import PatternFill

# 导入运输优化模块
try:
    # 尝试相对导入（当作为包运行时）
    from .core.planner import TransportPlanner
    from .utils.logging_utils import setup_logging
    from .user_config import UserConfig
except ImportError:
    # 如果相对导入失败，尝试绝对导入（当直接运行时或从源码运行）
    try:
        # 先尝试已安装包的导入路径
        from transport_optimizer.core.planner import TransportPlanner
        from transport_optimizer.utils.logging_utils import setup_logging
        from transport_optimizer.user_config import UserConfig
    except ImportError:
        # 最后回退到源码布局（仅用于开发环境）
        import sys
        from pathlib import Path
        
        # 添加项目根目录到路径
        project_root = Path(__file__).parent.parent.parent
        sys.path.insert(0, str(project_root))
        
        from src.transport_optimizer.core.planner import TransportPlanner
        from src.transport_optimizer.utils.logging_utils import setup_logging
        from src.transport_optimizer.user_config import UserConfig

# 页面配置
st.set_page_config(
    page_title="物流运输优化系统",
    page_icon="🚛",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 自定义CSS样式
def load_custom_css():
    st.markdown("""
    <style>
    /* 主要颜色变量 */
    :root {
        --primary-blue: rgb(0, 89, 156);
        --secondary-blue: rgb(0, 181, 226);
        --light-blue: rgba(0, 181, 226, 0.1);
        --dark-blue: rgba(0, 89, 156, 0.9);
    }
    
    /* 主容器样式 */
    .main > div {
        padding-top: 2rem;
    }
    
    /* 标题样式 */
    .main-title {
        color: var(--primary-blue);
        font-size: 2.5rem;
        font-weight: 700;
        text-align: center;
        margin-bottom: 0.5rem;
        text-shadow: 2px 2px 4px rgba(0,0,0,0.1);
    }
    
    .sub-title {
        color: var(--secondary-blue);
        font-size: 1.2rem;
        text-align: center;
        margin-bottom: 2rem;
        font-weight: 400;
    }
    
    /* 卡片样式 */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }
    
    .stTabs [data-baseweb="tab"] {
        height: 60px;
        background-color: var(--light-blue);
        border-radius: 10px;
        color: var(--primary-blue);
        font-weight: 600;
        border: 2px solid transparent;
        transition: all 0.3s ease;
    }
    
    .stTabs [data-baseweb="tab"]:hover {
        background-color: var(--secondary-blue);
        color: white;
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(0, 181, 226, 0.3);
    }
    
    .stTabs [aria-selected="true"] {
        background-color: var(--primary-blue);
        color: white;
        border-color: var(--secondary-blue);
    }
    
    /* 文件上传区域样式 */
    .uploadedFile {
        border: 2px dashed var(--secondary-blue);
        border-radius: 10px;
        padding: 2rem;
        text-align: center;
        background-color: var(--light-blue);
        transition: all 0.3s ease;
    }
    
    .uploadedFile:hover {
        border-color: var(--primary-blue);
        background-color: rgba(0, 89, 156, 0.05);
    }
    
    /* 按钮样式 */
    .stButton > button {
        background: linear-gradient(45deg, var(--primary-blue), var(--secondary-blue));
        color: white;
        border: none;
        border-radius: 25px;
        padding: 0.5rem 2rem;
        font-weight: 600;
        transition: all 0.3s ease;
        box-shadow: 0 4px 15px rgba(0, 181, 226, 0.3);
    }
    
    .stButton > button:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 20px rgba(0, 181, 226, 0.4);
    }
    
    /* 指标卡片样式 */
    [data-testid="metric-container"] {
        background: linear-gradient(135deg, var(--light-blue), white);
        border: 1px solid var(--secondary-blue);
        padding: 1rem;
        border-radius: 15px;
        box-shadow: 0 4px 12px rgba(0, 181, 226, 0.1);
        transition: all 0.3s ease;
    }
    
    [data-testid="metric-container"]:hover {
        transform: translateY(-3px);
        box-shadow: 0 8px 25px rgba(0, 181, 226, 0.2);
    }
    
    /* 进度条样式 */
    .stProgress .st-bo {
        background: linear-gradient(90deg, var(--primary-blue), var(--secondary-blue));
    }
    
    /* 侧边栏样式 */
    .css-1d391kg {
        background: linear-gradient(180deg, var(--light-blue), white);
        border-right: 2px solid var(--secondary-blue);
    }
    
    /* 成功消息样式 */
    .stSuccess {
        background-color: rgba(0, 181, 226, 0.1);
        border-left: 4px solid var(--secondary-blue);
        border-radius: 5px;
    }
    
    /* 错误消息样式 */
    .stError {
        background-color: rgba(255, 99, 99, 0.1);
        border-left: 4px solid #ff6b6b;
        border-radius: 5px;
    }
    
    /* 表格样式 */
    .stDataFrame {
        border-radius: 10px;
        overflow: hidden;
        box-shadow: 0 4px 12px rgba(0, 181, 226, 0.1);
    }
    
    /* 信息框样式 */
    .stInfo {
        background: linear-gradient(135deg, var(--light-blue), rgba(0, 181, 226, 0.05));
        border-left: 4px solid var(--secondary-blue);
        border-radius: 5px;
    }
    </style>
    """, unsafe_allow_html=True)

class LogCapture:
    """日志捕获类"""
    def __init__(self):
        self.log_stream = StringIO()
        self.handler = logging.StreamHandler(self.log_stream)
        self.handler.setLevel(logging.INFO)
        formatter = logging.Formatter('%(asctime)s | %(levelname)s | %(name)s | %(message)s')
        self.handler.setFormatter(formatter)
        
    def get_logs(self):
        return self.log_stream.getvalue()
    
    def clear_logs(self):
        self.log_stream.truncate(0)
        self.log_stream.seek(0)

def calculate_direct_truck_cost(plan_result):
    """计算全部用冷链车直达不拼车的成本"""
    direct_cost = 0.0
    cost_per_km = 7.0  # 固定冷链车直达单价（不拼车基准）
    
    for result in plan_result:
        city = result.get("city")
        if not city:
            continue
        
        distance_km = result.get("total_distance_km", 0) or 0.0
        vehicles = result.get("vehicles_count", 1) or 1
        
        # 基准假设：全部城市冷链车直达、不拼车，按固定单价计
        direct_cost += distance_km * cost_per_km * vehicles
    
    return direct_cost


def count_carpool_cities(detailed_result):
    """
    从detailed_result中统计拼车城市数
    
    Args:
        detailed_result: 详细结果列表，包含"编号"和"订单号"列
        
    Returns:
        (拼车车辆数, 节省订单数) - 编号对应2+个订单的车辆数，以及节省的订单数
    """
    if not detailed_result:
        return 0, 0
    
    # 按编号分组，统计每个编号对应的订单数
    id_orders = {}  # {编号: set(订单号)}
    for record in detailed_result:
        identifier = record.get("编号", "")
        order_no = record.get("订单号", "")
        if identifier and identifier != "/" and order_no:
            if identifier not in id_orders:
                id_orders[identifier] = set()
            id_orders[identifier].add(order_no)
    
    # 统计编号对应2+个订单的数量（拼车车辆）
    carpool_ids = [k for k, v in id_orders.items() if len(v) >= 2]
    # 节省的订单数 = 拼车订单总数 - 拼车车辆数
    savings = sum(len(v) - 1 for k, v in id_orders.items() if len(v) >= 2)
    return len(carpool_ids), savings


def calculate_mode_savings(plan_result):
    """
    计算运输模式节约（选用温控箱相较于冷链车节约的成本）
    
    Args:
        plan_result: 规划结果列表
        
    Returns:
        运输模式节约金额
    """
    # 运输模式节约 = 温控箱方案中冷链车备选成本 - 实际温控箱成本
    box_records = [r for r in plan_result if r.get("mode") == "box"]
    mode_savings = sum(
        r.get("truck_cost_alternative", 0) - r.get("total_cost", 0)
        for r in box_records
    )
    return max(mode_savings, 0)


def calculate_carpool_cost_savings(plan_result, detailed_result):
    """
    计算拼车节约的成本
    
    Args:
        plan_result: 规划结果列表
        detailed_result: 详细结果列表
        
    Returns:
        拼车节约金额
    """
    if not detailed_result:
        return 0
    
    # 统计每个编号对应的订单数和城市
    id_info = {}  # {编号: {"orders": set(), "city": str}}
    for record in detailed_result:
        identifier = record.get("编号", "")
        order_no = record.get("订单号", "")
        city = record.get("目的城市", "")
        if identifier and identifier != "/" and order_no:
            if identifier not in id_info:
                id_info[identifier] = {"orders": set(), "city": city}
            id_info[identifier]["orders"].add(order_no)
    
    # 从plan_result获取每个城市的单趟成本
    city_unit_cost = {}  # {城市: 单趟成本}
    for r in plan_result:
        city = r.get("city", "")
        cost = r.get("total_cost", 0) or 0
        vehicles = r.get("vehicles_count", 1) or 1
        if city and cost > 0:
            city_unit_cost[city] = cost / vehicles  # 单车成本
    
    # 计算拼车节约
    carpool_savings = 0
    for identifier, info in id_info.items():
        order_count = len(info["orders"])
        if order_count >= 2:
            city = info["city"]
            unit_cost = city_unit_cost.get(city, 0)
            # 不拼车成本 = 订单数 × 单趟成本
            no_carpool_cost = order_count * unit_cost
            # 拼车成本 = 1 × 单趟成本
            carpool_cost = unit_cost
            carpool_savings += (no_carpool_cost - carpool_cost)
    
    return max(carpool_savings, 0)


def calculate_supplier_selection_savings(plan_result, supplier_truck_prices, supplier_box_prices):
    """
    计算供应商选择节约：当前最低报价 vs 最贵供应商报价的差额。

    Args:
        plan_result: 规划结果列表
        supplier_truck_prices: {城市: {供应商: 整车价格}}
        supplier_box_prices: {城市: {供应商: 箱单价}}

    Returns:
        (truck_savings, box_savings) 冷链车节约金额, 温控箱节约金额
    """
    truck_savings = 0.0
    box_savings = 0.0

    for r in plan_result:
        city = r.get("city", "")
        mode = r.get("mode", "")
        vehicles = r.get("vehicles_count", 1) or 1

        if mode == "truck" and supplier_truck_prices:
            city_prices = supplier_truck_prices.get(city, {})
            vals = [v for v in city_prices.values() if v is not None and v > 0]
            if len(vals) >= 2:
                truck_savings += (max(vals) - min(vals)) * vehicles

        elif mode == "box" and supplier_box_prices:
            city_prices = supplier_box_prices.get(city, {})
            vals = [v for v in city_prices.values() if v is not None and v > 0]
            if len(vals) >= 2:
                box_savings += (max(vals) - min(vals)) * vehicles

    return truck_savings, box_savings


# 认证配置
ADMIN_CREDENTIALS = {}

def check_authentication():
    """检查用户认证状态"""
    return st.session_state.get('authenticated', False)

def authenticate_user(username, password):
    """验证用户凭据，优先使用用户配置文件，其次回退到内置管理员。"""
    # 优先使用本地用户配置
    try:
        user_config = UserConfig()
        if user_config.authenticate(username, password):
            return True
    except Exception:
        # 配置不可用时，回退到内置账户
        pass
    
    # 兜底：内置管理员凭据
    return ADMIN_CREDENTIALS.get(username) == password

def show_login_page():
    """显示登录页面"""
    st.markdown('<h1 class="main-title">🚛 物流运输优化系统</h1>', unsafe_allow_html=True)
    
    # 创建居中的登录表单
    col1, col2, col3 = st.columns([1, 1, 1])
    
    with col2:
        with st.form("login_form"):
            username = st.text_input("用户名", key="login_username")
            password = st.text_input("密码", type="password", key="login_password")
            submitted = st.form_submit_button("登录", use_container_width=True)
            
            if submitted:
                if authenticate_user(username, password):
                    st.session_state.authenticated = True
                    st.session_state.username = username
                    st.rerun()
                else:
                    st.session_state.authenticated = False

def init_session_state():
    """初始化会话状态"""
    if 'authenticated' not in st.session_state:
        st.session_state.authenticated = False
    if 'username' not in st.session_state:
        st.session_state.username = None
    if 'optimization_result' not in st.session_state:
        st.session_state.optimization_result = None
    if 'log_capture' not in st.session_state:
        st.session_state.log_capture = LogCapture()
    if 'optimization_running' not in st.session_state:
        st.session_state.optimization_running = False

def create_header():
    """创建页面头部"""
    # 添加登出按钮在右上角
    col1, col2 = st.columns([5, 1])
    with col1:
        st.markdown('<h1 class="main-title">🚛 物流运输优化系统</h1>', unsafe_allow_html=True)
        st.markdown('<p class="sub-title">智能拼车 · 成本优化 · 时效保障</p>', unsafe_allow_html=True)
    with col2:
        if st.session_state.get("portal_owner"):
            st.link_button("返回门户 / 退出登录", "/")
        elif st.button("登出", key="logout_button"):
            st.session_state.authenticated = False
            st.session_state.username = None
            st.rerun()
    st.markdown("---")

def file_upload_section():
    """文件上传区域"""
    st.header("📁 数据文件上传")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.subheader("🎯 必需文件")
        input_file = st.file_uploader(
            "输入订单文件",
            type=['csv', 'xlsx'],
            help="请上传input_sample_0724.csv或相关格式文件",
            key="input_file"
        )
        
        picking_details_file = st.file_uploader(
            "拣货单详情文件",
            type=['csv'],
            help="如果提供，系统将优先使用拣货单详情中的数量信息",
            key="picking_details_file"
        )
        
        st.info("💡 其他文件将使用input_tables文件夹中的默认配置文件")
    
    with col2:
        st.subheader("⚙️ 可选配置文件（留空使用默认）")
        dealers_file = st.file_uploader(
            "经销商清单 (可选)",
            type=['txt', 'csv'],
            help="不上传将使用input_tables/dealers.csv",
            key="dealers_file"
        )
        
        truck_file = st.file_uploader(
            "冷链车装载量配置 (可选)",
            type=['csv'],
            help="不上传将使用input_tables/truck_capacity.csv",
            key="truck_file"
        )
        
        box_capacity_file = st.file_uploader(
            "温控箱装载量配置 (可选)",
            type=['csv'],
            help="不上传将使用input_tables/box_capacity.csv",
            key="box_capacity_file"
        )
    
    with col3:
        st.subheader("💰 供应商报价文件")
        supplier_box_price_file = st.file_uploader(
            "温控箱供应商报价 (可选)",
            type=['xlsx', 'xls', 'csv'],
            help="按路线列出各供应商温控箱报价，不上传将使用默认文件",
            key="supplier_box_price_file"
        )
        
        supplier_truck_price_file = st.file_uploader(
            "冷链车供应商报价 (可选)",
            type=['xlsx', 'xls', 'csv'],
            help="按路线列出各供应商冷链车报价，不上传将使用默认文件",
            key="supplier_truck_price_file"
        )
        
        st.info("📋 报价文件格式：起点城市、目的城市、华欣价格、生生价格、点通价格、中集价格")
    
    # 文件预览
    if input_file is not None and hasattr(input_file, 'getvalue'):
        st.subheader("📊 数据预览")
        try:
            if input_file.name.endswith('.csv'):
                # 使用改进的编码检测功能读取CSV文件
                from .utils.file_utils import read_csv_with_pandas_encoding_detection
                file_content = input_file.getvalue()
                df = read_csv_with_pandas_encoding_detection(file_content, input_file.name)
            else:
                df = pd.read_excel(input_file)
            
            st.info(f"✅ 成功加载 {len(df)} 条订单记录")
            with st.expander("查看数据详情", expanded=False):
                st.dataframe(df.head(10), use_container_width=True)
                
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("总记录数", len(df))
                with col2:
                    st.metric("列数", len(df.columns))
                with col3:
                    unique_dealers = df.iloc[:, 1].nunique() if len(df.columns) > 1 else 0
                    st.metric("经销商数", unique_dealers)
                    
        except Exception as e:
            # 改进错误提示，提供更友好的解决建议
            error_msg = str(e)
            if "编码" in error_msg or "codec" in error_msg.lower() or "decode" in error_msg.lower():
                st.error(f"❌ CSV文件编码读取失败")
                st.error("**解决建议:**")
                st.error("1. 请确保CSV文件编码为UTF-8或GBK")
                st.error("2. 如果使用Excel保存CSV，请选择'UTF-8 CSV'格式")
                st.error("3. 可以用记事本打开文件，选择'另存为'并设置编码为UTF-8")
                st.error("4. 检查文件是否包含特殊字符或损坏")
                
                with st.expander("查看详细错误信息"):
                    st.error(f"详细错误: {error_msg}")
            else:
                st.error(f"❌ 文件读取失败: {error_msg}")
                st.error("**解决建议:**")
                st.error("1. 检查文件格式是否正确")
                st.error("2. 确保文件内容完整且未损坏")
                st.error("3. 检查文件是否正在被其他程序占用")
    
    return input_file, dealers_file, truck_file, box_capacity_file, picking_details_file, supplier_box_price_file, supplier_truck_price_file

def parameter_config_section():
    """参数配置区域"""
    st.header("⚙️ 优化参数配置")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("🚗 拼车设置")
        enable_carpool = st.checkbox("启用拼车优化", value=True, help="开启后会自动优化同城市配送路线")
        max_stops = st.slider("单车最大配送点", 1, 10, 5, help="单辆车最多可配送的地点数量")
        
        st.subheader("📈 成本优化")
        cost_optimization = st.selectbox(
            "优化目标",
            ["最小成本", "最短时效", "成本时效平衡"],
            index=0,
            help="选择优化的主要目标"
        )
    
    with col2:
        st.subheader("⏰ 时效配置")
        base_eta = st.number_input("基础时效 (天)", value=3.0, step=0.5, min_value=0.5)
        extra_eta = st.number_input("额外时效 (天/配送点)", value=0.5, step=0.1, min_value=0.0)
        
        st.subheader("🎛️ 高级选项")
        log_level = st.selectbox("日志级别", ["INFO", "DEBUG", "WARNING", "ERROR"], index=0)
        parallel_processing = st.checkbox("并行处理", value=True, help="启用多线程加速计算")
    
    st.info("💡 温控箱价格和冷链车运费已改为通过供应商报价文件配置，请在文件上传区域上传报价文件。")
    
    return {
        "carpool_enabled": enable_carpool,
        "max_stops": max_stops,
        "optimization_target": cost_optimization,
        "base_eta": base_eta,
        "extra_eta": extra_eta,
        "log_level": log_level,
        "parallel": parallel_processing
    }

def clean_and_save_file(uploaded_file, file_path: Path):
    """智能处理上传文件，根据文件类型选择合适的保存方式"""
    import chardet
    
    # 获取原始文件名及扩展名
    original_name = getattr(uploaded_file, 'name', '')
    original_suffix = Path(original_name).suffix.lower() if original_name else ''
    
    content = uploaded_file.getvalue()
    
    # 检测是否为Excel文件
    is_excel = (original_suffix in ['.xlsx', '.xls'] or 
                (isinstance(content, bytes) and 
                 (content.startswith(b'PK\x03\x04') or content.startswith(b'\xd0\xcf\x11\xe0'))))
    
    if is_excel:
        # Excel文件直接保存二进制内容，保持原扩展名
        target_path = file_path.with_suffix(original_suffix or '.xlsx')
        with open(target_path, "wb") as f:
            f.write(content)
        # 更新file_path引用
        file_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path != file_path:
            # 如果路径不同，需要重命名
            target_path.rename(file_path.with_suffix(original_suffix or '.xlsx'))
        return file_path.with_suffix(original_suffix or '.xlsx')
    
    # 处理文本文件（CSV/TXT等）
    if isinstance(content, bytes):
        # 移除NUL字符
        content = content.replace(b'\x00', b'')
        
        # 使用智能编码检测
        try:
            detection_result = chardet.detect(content)
            detected_encoding = detection_result.get('encoding', '').lower()
            confidence = detection_result.get('confidence', 0)
            
            # 根据检测结果选择合适的编码
            if confidence > 0.7 and detected_encoding:
                if 'gb' in detected_encoding or 'gbk' in detected_encoding:
                    encoding = 'gbk'
                elif 'utf-8' in detected_encoding:
                    encoding = 'utf-8'
                elif 'utf-8-sig' in detected_encoding:
                    encoding = 'utf-8-sig'
                else:
                    encoding = detected_encoding
            else:
                # 启发式检测
                if content.startswith(b'\xef\xbb\xbf'):
                    encoding = 'utf-8-sig'
                else:
                    # 尝试不同编码，选择最适合的
                    for enc in ['utf-8', 'gbk', 'utf-8-sig', 'gb2312']:
                        try:
                            content.decode(enc)
                            encoding = enc
                            break
                        except UnicodeDecodeError:
                            continue
                    else:
                        encoding = 'utf-8'
            
            # 使用检测到的编码解码
            try:
                text_content = content.decode(encoding)
            except UnicodeDecodeError:
                # 解码失败，尝试备用编码
                for fallback_encoding in ['utf-8-sig', 'gbk', 'utf-8', 'gb2312']:
                    try:
                        text_content = content.decode(fallback_encoding)
                        break
                    except UnicodeDecodeError:
                        continue
                else:
                    # 最后使用UTF-8忽略错误
                    text_content = content.decode('utf-8', errors='ignore')
                    
        except Exception:
            # chardet检测失败，使用传统方法
            for encoding in ['utf-8-sig', 'gbk', 'utf-8', 'gb2312']:
                try:
                    text_content = content.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text_content = content.decode('utf-8', errors='ignore')
        
        # 以UTF-8-BOM编码保存（适配Windows Excel）
        with open(file_path, "w", encoding='utf-8-sig', newline='') as f:
            f.write(text_content)
    else:
        # 如果已经是文本，直接清理NUL字符并保存
        text_content = content.replace('\x00', '')
        with open(file_path, "w", encoding='utf-8-sig', newline='') as f:
            f.write(text_content)
    
    return file_path

def get_default_config_paths():
    """获取默认配置文件路径"""
    # 从包的位置推断项目根目录
    pkg_dir = Path(__file__).parent
    project_root = pkg_dir.parent.parent
    input_tables_dir = project_root / "input_tables"
    
    return {
        'graph_config': input_tables_dir / "detailer_config.yaml",
        'truck_config': input_tables_dir / "truck_capacity.csv", 
        'box_capacity_config': input_tables_dir / "box_capacity_new.csv",
        'dealers_config': input_tables_dir / "dealers.csv",
        'supplier_box_price': input_tables_dir / "suppllier-price-of-box-tranport.xlsx",
        'supplier_truck_price': input_tables_dir / "suppllier-price-of-truck-tranport.xlsx"
    }

def run_optimization(input_file, dealers_file, truck_file, box_capacity_file, picking_details_file, 
                     supplier_box_price_file, supplier_truck_price_file, params,
                     progress_callback=None):
    """执行优化计算
    
    Args:
        progress_callback: 可选的进度回调函数，签名为 (progress: int, status: str) -> None
                          progress: 0-100 的进度百分比
                          status: 当前状态描述文本
    """
    def update_progress(progress: int, status: str):
        """更新进度的辅助函数"""
        if progress_callback:
            progress_callback(progress, status)

    # region agent log
    try:
        import json, time
        with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "sessionId": "debug-session",
                "runId": "pre-fix",
                "hypothesisId": "H1",
                "location": "web_app.py:run_optimization",
                "message": "run params snapshot",
                "data": {
                    "carpool_enabled": params.get("carpool_enabled"),
                    "max_stops": params.get("max_stops"),
                    "log_level": params.get("log_level"),
                },
                "timestamp": int(time.time() * 1000),
            }, ensure_ascii=False) + "\n")
    except Exception:
        pass
    # endregion
    
    update_progress(5, "🔄 初始化系统...")
    
    if not input_file:
        st.error("❌ 请上传必需的输入订单文件")
        return None
    
    # 检查输入文件对象是否有效
    update_progress(8, "📋 验证上传文件...")
    try:
        if hasattr(input_file, 'getvalue'):
            input_file.getvalue()
        else:
            st.error("❌ 输入文件无效，请重新上传")
            return None
            
        # 可选文件的检查（如果上传了才验证）
        if dealers_file and hasattr(dealers_file, 'getvalue'):
            dealers_file.getvalue()
        if truck_file and hasattr(truck_file, 'getvalue'):
            truck_file.getvalue() 
        if box_capacity_file and hasattr(box_capacity_file, 'getvalue'):
            box_capacity_file.getvalue()
        if picking_details_file and hasattr(picking_details_file, 'getvalue'):
            picking_details_file.getvalue()
        if supplier_box_price_file and hasattr(supplier_box_price_file, 'getvalue'):
            supplier_box_price_file.getvalue()
        if supplier_truck_price_file and hasattr(supplier_truck_price_file, 'getvalue'):
            supplier_truck_price_file.getvalue()
            
    except Exception as e:
        st.error(f"❌ 文件验证失败: {str(e)}")
        return None
    
    update_progress(10, "📂 加载配置文件路径...")
    # 使用默认配置文件路径
    default_configs = get_default_config_paths()
    
    try:
        # 创建临时目录保存上传的文件
        with tempfile.TemporaryDirectory() as tmp_dir:
            update_progress(15, "📂 保存订单文件...")
            # 保存上传的输入文件，并清理NUL字符
            input_path = Path(tmp_dir) / "input.csv"
            input_path = clean_and_save_file(input_file, input_path)
            
            update_progress(18, "📂 处理经销商清单...")
            # 经销商清单：优先使用上传文件，否则使用默认文件
            if dealers_file and hasattr(dealers_file, 'getvalue'):
                dealers_path = Path(tmp_dir) / "dealers.txt"
                dealers_path = clean_and_save_file(dealers_file, dealers_path)
            else:
                dealers_path = default_configs['dealers_config']
            
            update_progress(22, "📂 处理配置文件...")
            # 配置文件：优先使用上传文件，否则使用默认文件
            truck_path = default_configs['truck_config']
            box_capacity_path = default_configs['box_capacity_config']
            
            if truck_file and hasattr(truck_file, 'getvalue'):
                truck_path = Path(tmp_dir) / "truck.csv"
                truck_path = clean_and_save_file(truck_file, truck_path)
            
            if box_capacity_file and hasattr(box_capacity_file, 'getvalue'):
                box_capacity_path = Path(tmp_dir) / "box_capacity.csv"
                box_capacity_path = clean_and_save_file(box_capacity_file, box_capacity_path)
            
            # 拣货单详情文件：如果上传了就保存，否则为None
            picking_details_path = None
            if picking_details_file and hasattr(picking_details_file, 'getvalue'):
                picking_details_path = Path(tmp_dir) / "picking_details.csv"
                picking_details_path = clean_and_save_file(picking_details_file, picking_details_path)
            
            update_progress(28, "📂 处理供应商报价文件...")
            # 供应商报价文件：优先使用上传文件，否则使用默认文件
            supplier_box_price_path = default_configs['supplier_box_price']
            supplier_truck_price_path = default_configs['supplier_truck_price']
            
            if supplier_box_price_file and hasattr(supplier_box_price_file, 'getvalue'):
                supplier_box_price_path = Path(tmp_dir) / "supplier_box_price.xlsx"
                supplier_box_price_path = clean_and_save_file(supplier_box_price_file, supplier_box_price_path)
                st.info("✅ 已加载上传的温控箱供应商报价文件")
            elif supplier_box_price_path.exists():
                st.info("🔄 使用默认温控箱供应商报价文件")
            else:
                supplier_box_price_path = None
                st.warning("⚠️ 温控箱供应商报价文件未找到，将使用经验规则选择供应商")
            
            if supplier_truck_price_file and hasattr(supplier_truck_price_file, 'getvalue'):
                supplier_truck_price_path = Path(tmp_dir) / "supplier_truck_price.xlsx"
                supplier_truck_price_path = clean_and_save_file(supplier_truck_price_file, supplier_truck_price_path)
                st.info("✅ 已加载上传的冷链车供应商报价文件")
            elif supplier_truck_price_path.exists():
                st.info("🔄 使用默认冷链车供应商报价文件")
            else:
                supplier_truck_price_path = None
                st.warning("⚠️ 冷链车供应商报价文件未找到，将使用经验规则选择供应商")
            
            update_progress(35, "🔧 初始化运输规划器...")
            # 初始化运输规划器
            st.session_state.log_capture.clear_logs()
            
            # 添加日志处理器
            root_logger = logging.getLogger()
            handler = st.session_state.log_capture.handler
            handler.filters.clear()
            owner_thread = get_ident()
            handler.addFilter(lambda record: record.thread == owner_thread)
            root_logger.addHandler(handler)
            root_logger.setLevel(getattr(logging, params['log_level']))
            
            planner = TransportPlanner.from_configs(default_configs['graph_config'])
            
            update_progress(40, "🧮 执行运输优化计算...")
            # 执行优化
            plan_kwargs = {
                'input_csv': input_path,
                'dealers_csv': dealers_path,
                'truck_csv': truck_path,
                'box_capacity_csv': box_capacity_path,
                'supplier_box_price_file': supplier_box_price_path,
                'supplier_truck_price_file': supplier_truck_price_path,
            }
            try:
                sig = inspect.signature(planner.plan_transport)
                if 'picking_details_csv' in sig.parameters:
                    plan_kwargs['picking_details_csv'] = picking_details_path
            except Exception:
                # 安全兜底：如果无法获取签名，则不传递可选参数
                pass

            # 传入进度回调给 plan_transport（如果支持的话）
            try:
                sig = inspect.signature(planner.plan_transport)
                if 'progress_callback' in sig.parameters:
                    # 创建一个包装回调，将 planner 内部进度 (0-100) 映射到 (40-85)
                    def planner_progress_callback(inner_progress, inner_status):
                        # 映射到 40-85 的范围
                        mapped_progress = 40 + int(inner_progress * 0.45)
                        update_progress(mapped_progress, inner_status)
                    plan_kwargs['progress_callback'] = planner_progress_callback
                if 'max_stops' in sig.parameters:
                    plan_kwargs['max_stops'] = params.get('max_stops')
            except Exception:
                pass
            
            result = planner.plan_transport(**plan_kwargs)
            
            update_progress(85, "📋 生成详细结果...")
            # 移除日志处理器
            root_logger.removeHandler(handler)
            
            # 生成详细的输出数据（按照output_sample.csv格式）
            if result and planner.current_order_details:
                update_progress(90, "💾 保存优化结果...")
                # 使用临时文件生成详细格式的数据
                temp_output_path = Path(tmp_dir) / "detailed_result.csv"
                planner.save_plan(result, temp_output_path)
                
                # 读取生成的详细数据
                try:
                    import pandas as pd
                    detailed_df = pd.read_csv(temp_output_path, encoding='utf-8-sig')
                    detailed_result = detailed_df.to_dict('records')
                    
                    update_progress(100, "✅ 优化完成！")
                    # 返回包含原始结果和详细结果的字典
                    return {
                        'plan': result,
                        'detailed': detailed_result,
                        'order_details': planner.current_order_details,
                        'supplier_truck_prices': planner.supplier_truck_prices,
                        'supplier_box_prices': planner.supplier_box_prices,
                    }
                except Exception as e:
                    st.warning(f"⚠️ 生成详细结果失败，返回基础结果: {e}")
                    update_progress(100, "✅ 优化完成！")
                    return {
                        'plan': result, 'detailed': None, 'order_details': None,
                        'supplier_truck_prices': planner.supplier_truck_prices,
                        'supplier_box_prices': planner.supplier_box_prices,
                    }
            
            update_progress(100, "✅ 优化完成！")
            return {
                'plan': result, 'detailed': None, 'order_details': None,
                'supplier_truck_prices': planner.supplier_truck_prices,
                'supplier_box_prices': planner.supplier_box_prices,
            }
            
    except Exception as e:
        st.error(f"❌ 优化过程出错: {str(e)}")
        return None
    finally:
        if "handler" in locals():
            root_logger.removeHandler(handler)

def optimization_section():
    """优化执行区域"""
    st.header("🚀 执行优化")
    
    # 检查文件状态
    input_file = st.session_state.get('input_file')
    dealers_file = st.session_state.get('dealers_file')
    truck_file = st.session_state.get('truck_file')
    box_capacity_file = st.session_state.get('box_capacity_file')
    picking_details_file = st.session_state.get('picking_details_file')
    supplier_box_price_file = st.session_state.get('supplier_box_price_file')
    supplier_truck_price_file = st.session_state.get('supplier_truck_price_file')
    
    # 文件状态检查
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        status = "✅" if input_file else "❌"
        label = "订单文件 (必需)" if not input_file else "订单文件"
        st.info(f"{status} {label}")
    with col2:
        status = "✅" if dealers_file else "🔄"
        label = "经销商清单 (默认)" if not dealers_file else "经销商清单 (已上传)"
        st.info(f"{status} {label}")
    with col3:
        status = "✅" if supplier_box_price_file else "🔄"
        label = "温控箱报价 (默认)" if not supplier_box_price_file else "温控箱报价 (已上传)"
        st.info(f"{status} {label}")
    with col4:
        status = "✅" if supplier_truck_price_file else "🔄"
        label = "冷链车报价 (默认)" if not supplier_truck_price_file else "冷链车报价 (已上传)"
        st.info(f"{status} {label}")
    
    # 显示提示信息
    if not input_file:
        st.error("❌ 请先在文件上传页面上传订单文件")
    else:
        st.success("✅ 已满足运行条件，其他配置文件将使用默认文件")
    
    st.markdown("---")
    
    # 获取参数配置
    params = parameter_config_section()
    
    # 优化按钮
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        # 只有输入文件存在时才能执行优化
        can_optimize = bool(input_file)
        button_disabled = not can_optimize
        
        if st.button("🚀 开始优化", type="primary", use_container_width=True, disabled=button_disabled):
            if not st.session_state.optimization_running and can_optimize:
                st.session_state.optimization_running = True
                
                # 显示进度条 - 使用真实进度同步
                progress_container = st.container()
                with progress_container:
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    # 创建进度回调函数，实时更新进度条
                    def progress_callback(progress: int, status: str):
                        """实时更新进度条和状态文本"""
                        progress_bar.progress(min(progress, 100))
                        status_text.text(status)
                    
                    # 执行实际优化，传入进度回调
                    result = run_optimization(
                        input_file, dealers_file, truck_file, box_capacity_file, picking_details_file,
                        supplier_box_price_file, supplier_truck_price_file, params,
                        progress_callback=progress_callback
                    )
                    
                    if result:
                        st.session_state.optimization_result = result
                        st.success("🎉 优化计算完成！请查看结果标签页。")
                    else:
                        st.error("❌ 优化失败，请检查输入文件和参数设置。")
                
                st.session_state.optimization_running = False

def log_display_section():
    """日志展示区域"""
    st.header("📝 运行日志")
    
    # 日志控制按钮
    col1, col2, col3 = st.columns([1, 1, 8])
    
    with col1:
        if st.button("🔄 刷新日志"):
            st.rerun()
    
    with col2:
        if st.button("🗑️ 清除日志"):
            st.session_state.log_capture.clear_logs()
            st.rerun()
    
    # 显示日志
    logs = st.session_state.log_capture.get_logs()
    
    if logs:
        st.text_area(
            "系统日志",
            value=logs,
            height=400,
            help="实时显示系统运行日志信息"
        )
    else:
        st.info("📭 暂无日志信息，请执行优化后查看。")

def results_display_section():
    """结果展示区域"""
    st.header("📊 优化结果")
    
    if st.session_state.optimization_result is None:
        st.warning("⚠️ 暂无优化结果，请先执行优化计算。")
        return
    
    result = st.session_state.optimization_result
    
    # 检查结果格式
    if isinstance(result, dict) and 'plan' in result:
        plan_result = result['plan']
        detailed_result = result.get('detailed', None)
        order_details = result.get('order_details', None)
        supplier_truck_prices = result.get('supplier_truck_prices', {})
        supplier_box_prices = result.get('supplier_box_prices', {})
    else:
        # 兼容旧格式
        plan_result = result
        detailed_result = None
        order_details = None
        supplier_truck_prices = {}
        supplier_box_prices = {}
    
    # 统计信息卡片
    st.subheader("📈 总体统计")
    
    # 计算统计数据
    total_cost = sum(r.get("total_cost", 0) for r in plan_result)
    cities_count = len(set(r.get("city") for r in plan_result if r.get("city")))
    truck_count = sum(1 for r in plan_result if r.get("mode") == "truck")
    box_count = sum(1 for r in plan_result if r.get("mode") == "box")
    
    # 使用新逻辑计算拼车城市数和节省订单数（基于详细结果的编号列）
    carpool_count, carpool_order_savings = count_carpool_cities(detailed_result)
    
    # 计算运输模式节约（温控箱相较于冷链车节约的成本）
    mode_savings = calculate_mode_savings(plan_result)
    
    # 计算拼车节约的成本
    carpool_cost_savings = calculate_carpool_cost_savings(plan_result, detailed_result)
    
    # 计算供应商选择节约
    truck_supplier_savings, box_supplier_savings = calculate_supplier_selection_savings(
        plan_result, supplier_truck_prices, supplier_box_prices
    )
    
    # 统计去重后的订单数目（优先用销售订单号，兜底用经销商编号）
    if order_details:
        order_keys = set()
        for od in order_details:
            key = str(od.get("sales_order_no", "")).strip() or str(od.get("dealer_id", "")).strip()
            if key:
                order_keys.add(key)
        order_count = len(order_keys)
    else:
        order_count = 0
    
    # 统计卡片显示
    col1, col2, col3, col4, col5, col6, col7, col8, col9, col10 = st.columns(10)
    
    with col1:
        st.metric(
            label="📋 订单数目",
            value=f"{order_count}个",
            help="本次优化输入的订单总数"
        )
    
    with col2:
        st.metric(
            label="💰 预计总运输成本",
            value=f"{total_cost:,.0f}元",
            help="包含冷链车和温控箱的预计总成本"
        )
    
    with col3:
        st.metric(
            label="🏙️ 覆盖城市",
            value=f"{cities_count}个",
            help="本次运输覆盖的城市数量"
        )
    
    with col4:
        st.metric(
            label="🚛 冷链车方案",
            value=f"{truck_count}条",
            help="使用冷链车运输的方案数"
        )
    
    with col5:
        st.metric(
            label="📦 温控箱方案",
            value=f"{box_count}条",
            help="使用温控箱运输的方案数"
        )
    
    with col6:
        st.metric(
            label="🚗 拼车优化",
            value=f"{carpool_count}个车辆",
            delta=f"节省{carpool_order_savings}个订单",
            help="相同编号对应多个订单的拼车车辆数"
        )
    
    with col7:
        st.metric(
            label="📦 运输模式节约",
            value=f"{mode_savings:,.0f}元",
            help="选用温控箱相较于直接用冷链车节约的成本"
        )
    
    with col8:
        st.metric(
            label="🚗 拼车节约",
            value=f"{carpool_cost_savings:,.0f}元",
            help="同一城市多个订单采用拼车节约的成本"
        )
    
    with col9:
        st.metric(
            label="🚛 冷链车比较节约",
            value=f"{truck_supplier_savings:,.0f}元",
            help="选择最低报价供应商相比最贵供应商节约的冷链车总成本"
        )
    
    with col10:
        st.metric(
            label="📦 温控箱比较节约",
            value=f"{box_supplier_savings:,.0f}元",
            help="选择最低报价供应商相比最贵供应商节约的温控箱总成本"
        )
    
    st.markdown("---")
    
    # 详细结果表格
    st.subheader("📋 详细运输方案")
    
    # 优先显示详细结果，如果没有则显示基础结果
    def _merge_drug_name_series(series: pd.Series) -> str:
        """合并同订单的药品名JSON，按药品名累加数量"""
        merged = {}
        for val in series:
            if val is None or (isinstance(val, float) and pd.isna(val)):
                continue
            text = str(val).strip()
            if not text:
                continue
            try:
                import json
                data = json.loads(text)
                if isinstance(data, dict):
                    for k, v in data.items():
                        try:
                            merged[k] = merged.get(k, 0.0) + float(v or 0.0)
                        except Exception:
                            continue
                else:
                    merged[text] = merged.get(text, 0.0) + 0.0
            except Exception:
                merged[text] = merged.get(text, 0.0) + 0.0
        if merged:
            try:
                import json
                return json.dumps(merged, ensure_ascii=False)
            except Exception:
                parts = [f"{k}:{v}" for k, v in merged.items()]
                return "{" + ", ".join(parts) + "}"
        return ""

    if detailed_result and len(detailed_result) > 0:
        st.info("✅ 显示详细格式输出（按照output_sample.csv模板）")
        df = pd.DataFrame(detailed_result)
        
        # 详细格式的列显示
        if not df.empty:
            # 是否按订单号合并药品名（用&连接）
            merge_by_order = st.checkbox("按订单号合并药品名（用&连接）", value=True, key="merge_by_order_group")
            source_df = df
            if merge_by_order and "订单号" in df.columns and "药品名" in df.columns:
                agg_map = {col: "first" for col in df.columns}
                agg_map["药品名"] = _merge_drug_name_series
                
                # 对托数进行求和，而不是取第一个值
                if "托数（冷链车）" in df.columns:
                    agg_map["托数（冷链车）"] = lambda s: sum(float(str(x).strip() or "0") for x in s if pd.notna(x) and str(x).strip() and str(x).strip() != "")
                
                source_df = df.groupby("订单号", as_index=False).agg(agg_map)
                
                # 格式化求和后的数值列
                if "托数（冷链车）" in source_df.columns:
                    source_df["托数（冷链车）"] = source_df["托数（冷链车）"].apply(lambda x: f"{x:.2f}" if isinstance(x, (int, float)) and x > 0 else "")
            
            # 选择关键列进行显示
            key_columns = []
            all_columns = source_df.columns.tolist()
            
            # 优先显示的关键列
            preferred_columns = [
                "序号", "预约取件日期", "订单号", "经销商代码", "收货公司代码", 
                "目的城市", "收件公司", "药品名", "箱型/车型", "物流供应商", "所用数目", "编号", "拼车车辆编号"
            ]
            
            for col in preferred_columns:
                if col in all_columns:
                    key_columns.append(col)
            
            # 如果没有找到预期的列，显示所有列
            if not key_columns:
                key_columns = all_columns[:10]
            
            display_df = source_df[key_columns].copy()
            
            st.dataframe(
                display_df,
                use_container_width=True,
                hide_index=True
            )
            
            # 显示完整数据的展开选项
            with st.expander("🔍 查看完整详细数据", expanded=False):
                st.dataframe(source_df, use_container_width=True, hide_index=True)
    else:
        st.info("ℹ️ 显示基础格式输出")
        df = pd.DataFrame(plan_result)
        
        if not df.empty:
            # 选择显示的列
            display_columns = [
                "mode", "route_name", "city", "eta_days", 
                "total_cost", "carpool_optimized", "carpool_savings"
            ]
            
            # 过滤存在的列
            available_columns = [col for col in display_columns if col in df.columns]
            display_df = df[available_columns].copy()
        
            # 列名中文化
            column_mapping = {
                "mode": "运输方式",
                "route_name": "路线名称", 
                "city": "目的城市",
                "eta_days": "运输时效(天)",
                "total_cost": "预计运输成本(元)",
                "carpool_optimized": "是否拼车",
                "carpool_savings": "节省配送点"
            }
            
            display_df = display_df.rename(columns=column_mapping)
            
            # 格式化数据
            if "预计运输成本(元)" in display_df.columns:
                display_df["预计运输成本(元)"] = display_df["预计运输成本(元)"].apply(lambda x: f"{x:,.2f}")
            
            if "是否拼车" in display_df.columns:
                display_df["是否拼车"] = display_df["是否拼车"].apply(lambda x: "✅ 是" if x else "❌ 否")
            
            # 筛选和排序选项
            col1, col2, col3 = st.columns(3)
            
            with col1:
                filter_mode = st.selectbox(
                    "运输方式筛选",
                    ["全部", "truck", "box"],
                    format_func=lambda x: {"全部": "全部", "truck": "🚛 冷链车", "box": "📦 温控箱"}[x]
                )
            
            with col2:
                filter_carpool = st.selectbox(
                    "拼车筛选", 
                    ["全部", True, False],
                    format_func=lambda x: {"全部": "全部", True: "✅ 拼车", False: "❌ 直达"}[x]
                )
            
            with col3:
                sort_by = st.selectbox(
                    "排序方式",
                    ["预计运输成本(元)", "运输时效(天)", "目的城市"],
                    index=0
                )
            
            # 应用筛选
            filtered_df = display_df.copy()
            
            if filter_mode != "全部":
                original_df = df[df["mode"] == filter_mode]
                filtered_df = display_df.iloc[original_df.index]
            
            if filter_carpool != "全部":
                original_df = df[df["carpool_optimized"] == filter_carpool]
                filtered_df = filtered_df.iloc[original_df.index] if filter_mode == "全部" else filtered_df
            
            # 显示表格
            st.dataframe(
                filtered_df,
                use_container_width=True,
                hide_index=True
            )
        else:
            st.warning("⚠️ 基础格式结果数据为空")
    
    # 下载按钮
    st.markdown("---")
    st.markdown("### 📥 下载结果")
    
    # 准备下载数据
    from datetime import datetime
    import io
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # 优先下载详细结果，否则下载基础结果
    if detailed_result and len(detailed_result) > 0:
        download_df = pd.DataFrame(detailed_result)
        # 与展示一致：如勾选按订单号合并药品名，则导出分组合并后的结果
        if st.session_state.get("merge_by_order_group", False) and "订单号" in download_df.columns and "药品名" in download_df.columns:
            agg_map = {col: "first" for col in download_df.columns}
            agg_map["药品名"] = _merge_drug_name_series
            download_df = download_df.groupby("订单号", as_index=False).agg(agg_map)
        file_suffix = "详细结果"
    else:
        download_df = pd.DataFrame(plan_result)
        file_suffix = "基础结果"
    
    col1, col2, col3 = st.columns([1, 2, 1])
    
    with col2:
        # Excel下载
        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
            download_df.to_excel(writer, index=False, sheet_name='运输方案')
        
        def apply_multi_address_highlight(excel_bytes: bytes) -> bytes:
            """同一公司对应多个客户编码时高亮该公司的所有行"""
            try:
                # 读取 dealers.csv，找出“名称”对应多个“客户/编码”的公司集合
                def load_multi_name_set() -> set:
                    dealers_path = Path("input_tables/dealers.csv")
                    if not dealers_path.exists():
                        return set()
                    try:
                        try:
                            from .utils.file_utils import read_file_flexible
                        except Exception:
                            from transport_optimizer.utils.file_utils import read_file_flexible
                    except Exception:
                        return set()
                    
                    try:
                        header, rows = read_file_flexible(dealers_path)
                    except Exception:
                        return set()
                    
                    def find_col(keywords, default_idx=None):
                        if not header:
                            return default_idx
                        header_lower = [str(h or "").lower() for h in header]
                        for kw in keywords:
                            if kw.lower() in header_lower:
                                return header_lower.index(kw.lower())
                        return default_idx
                    
                    name_idx = find_col(["名称", "经销商名称", "客户名称", "收件公司", "经销商"], 2)
                    id_idx = find_col(["客户", "客户编码", "经销商编号", "代码", "客户代码"], 0)
                    if name_idx is None or id_idx is None:
                        return set()
                    
                    name_to_ids = {}
                    for r in rows:
                        if not r:
                            continue
                        name = (r[name_idx] if len(r) > name_idx else "") or ""
                        cid = (r[id_idx] if len(r) > id_idx else "") or ""
                        name = str(name).strip()
                        cid = str(cid).strip()
                        if not name or not cid:
                            continue
                        name_to_ids.setdefault(name, set()).add(cid)
                    
                    return {n for n, ids in name_to_ids.items() if len(ids) > 1}
                
                multi_names = load_multi_name_set()
                if not multi_names:
                    return excel_bytes
                
                wb = load_workbook(io.BytesIO(excel_bytes))
                ws = wb.active
                header_row = next(ws.iter_rows(min_row=1, max_row=1))
                col_index = {cell.value: idx + 1 for idx, cell in enumerate(header_row)}
                company_col = col_index.get("收件公司")
                if not company_col:
                    return excel_bytes
                
                highlight_fill = PatternFill(fill_type="solid", fgColor="FFFF00")
                highlighted = False
                for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
                    company_name = row[company_col - 1].value
                    if company_name and str(company_name).strip() in multi_names:
                        highlighted = True
                        for cell in row:
                            cell.fill = highlight_fill
                
                if not highlighted:
                    return excel_bytes
                
                out_buf = io.BytesIO()
                wb.save(out_buf)
                return out_buf.getvalue()
            except Exception as e:
                st.warning(f"⚠️ 高亮处理失败：{e}")
                return excel_bytes

        excel_data = apply_multi_address_highlight(excel_buffer.getvalue())
        
        st.download_button(
            label=f"📥 下载{file_suffix}",
            data=excel_data,
            file_name=f"运输优化{file_suffix}_{timestamp}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
            help="Excel格式，完美的中文支持"
        )

def portal_session():
    """Revalidate the original WebSocket session before reading account state."""
    request = Request("http://clinical:18765/api/v1/session", headers={
        "Host": os.environ["ALDS_PUBLIC_HOST"] + ":8501",
        "Cookie": st.context.headers.get("Cookie", ""),
    })
    try:
        with urlopen(request, timeout=5) as response:
            identity = response.headers["X-ALDS-User-ID"]
            username = response.headers["X-ALDS-Username"]
    except OSError:
        identity = username = None
    if not identity or not username:
        st.session_state.clear()
        st.warning("登录已过期或账号服务暂不可用，请返回门户重新登录。")
        st.link_button("返回智能物流门户", "/")
        st.stop()
    if st.session_state.get("portal_owner") != identity:
        st.session_state.clear()
    st.session_state.portal_owner = identity
    st.session_state.username = unquote(username)
    st.session_state.authenticated = True


def main():
    """主函数"""
    # 加载自定义CSS
    load_custom_css()
    
    if os.getenv("ALDS_REQUIRE_LOGIN", "0") != "0":
        portal_session()
    # 初始化会话状态
    init_session_state()
    
    # 检查认证状态
    if not check_authentication():
        show_login_page()
        return
    
    # 创建页面头部
    create_header()
    
    # 创建标签页
    tab1, tab2, tab3, tab4 = st.tabs([
        "📁 文件上传", 
        "🚀 执行优化", 
        "📝 运行日志", 
        "📊 查看结果"
    ])
    
    with tab1:
        file_upload_section()
    
    with tab2:
        optimization_section()
    
    with tab3:
        log_display_section()
    
    with tab4:
        results_display_section()
    
    # 页面底部信息
    st.markdown("---")
    st.markdown(
        """
        <div style='text-align: center; color: rgb(0, 89, 156); padding: 1rem;'>
            <p>🚛 物流运输优化系统 | 智能拼车 · 成本优化 · 时效保障</p>
        </div>
        """, 
        unsafe_allow_html=True
    )

if __name__ == "__main__":
    main()
