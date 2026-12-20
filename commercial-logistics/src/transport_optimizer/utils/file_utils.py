"""文件处理工具"""

import csv
import chardet
from pathlib import Path
from typing import List, Tuple, Optional

try:
    import openpyxl
    EXCEL_AVAILABLE = True
except ImportError:
    EXCEL_AVAILABLE = False

from ..config.settings import settings


def detect_encoding(path: Path) -> str:
    """智能检测文件编码"""
    try:
        # 读取文件的前几KB用于编码检测
        with open(path, 'rb') as file:
            raw_data = file.read(10240)  # 读取前10KB
        
        # 使用chardet检测编码
        detection_result = chardet.detect(raw_data)
        detected_encoding = detection_result.get('encoding', '').lower()
        confidence = detection_result.get('confidence', 0)
        
        # 如果检测置信度较高，使用检测结果
        if confidence > 0.7 and detected_encoding:
            # 规范化编码名称
            if 'gb' in detected_encoding or 'gbk' in detected_encoding:
                return 'gbk'
            elif 'utf-8' in detected_encoding:
                return 'utf-8'
            elif 'utf-8-sig' in detected_encoding:
                return 'utf-8-sig'
            else:
                return detected_encoding
        
        # 如果置信度不高，采用启发式检测
        # 检查BOM标记
        if raw_data.startswith(b'\xef\xbb\xbf'):
            return 'utf-8-sig'
        elif raw_data.startswith(b'\xff\xfe') or raw_data.startswith(b'\xfe\xff'):
            return 'utf-16'
        
        # 基于字节模式的启发式判断
        try:
            # 尝试UTF-8解码
            raw_data.decode('utf-8')
            return 'utf-8'
        except UnicodeDecodeError:
            # UTF-8失败，在Windows环境下很可能是GBK
            try:
                raw_data.decode('gbk')
                return 'gbk'
            except UnicodeDecodeError:
                # 都失败了，返回默认编码
                return 'utf-8'
    except Exception:
        # 检测失败，返回默认编码
        return 'utf-8'


def try_read_text(path: Path) -> str:
    """以智能编码检测读取文本，返回文本内容"""
    # 首先尝试智能检测编码
    try:
        detected_encoding = detect_encoding(path)
        return path.read_text(encoding=detected_encoding)
    except Exception:
        pass
    
    # 智能检测失败，回退到预设编码列表
    for enc in settings.csv_encodings:
        try:
            return path.read_text(encoding=enc)
        except Exception:
            continue
    
    # 最后一次尝试不指定编码
    try:
        return path.read_text()
    except Exception as e:
        raise UnicodeDecodeError(
            "unknown", b"", 0, 0, 
            f"无法读取文件 {path}。请检查文件是否为有效的文本文件，并确保文件编码为UTF-8或GBK。"
        ) from e


def sniff_dialect(sample: str) -> csv.Dialect:
    """自动识别 CSV 方言（分隔符）。若失败则使用逗号"""
    try:
        return csv.Sniffer().sniff(sample, delimiters=settings.csv_delimiters)
    except Exception:
        class _D(csv.Dialect):
            delimiter = ","
            quotechar = '"'
            doublequote = True
            escapechar = None
            lineterminator = "\n"
            quoting = csv.QUOTE_MINIMAL
            skipinitialspace = True
        return _D


def read_excel_file(path: Path, sheet_name: Optional[str] = None) -> Tuple[List[str], List[List[str]]]:
    """读取Excel文件，返回 (header, rows)"""
    if not EXCEL_AVAILABLE:
        raise ImportError("需要安装 openpyxl 才能读取Excel文件: pip install openpyxl")
    
    # 加载工作簿
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    
    # 选择工作表（如果未指定则使用活动工作表）
    if sheet_name:
        if sheet_name in workbook.sheetnames:
            worksheet = workbook[sheet_name]
        else:
            available_sheets = ", ".join(workbook.sheetnames)
            raise ValueError(f"工作表 '{sheet_name}' 不存在。可用工作表: {available_sheets}")
    else:
        worksheet = workbook.active
    
    # 读取所有行
    rows = []
    for row in worksheet.iter_rows(values_only=True):
        # 跳过完全空白的行
        if any(cell is not None for cell in row):
            # 将None值转换为空字符串，其他值转换为字符串
            str_row = [str(cell) if cell is not None else "" for cell in row]
            rows.append(str_row)
    
    workbook.close()
    
    if not rows:
        return [], []
    
    # 获取表头和数据
    header = rows[0]
    data = rows[1:]
    
    return header, data


def read_csv_flexible(path: Path) -> Tuple[List[str], List[List[str]]]:
    """读取 CSV/TSV（含未知编码/分隔符），返回 (header, rows)"""
    try:
        text = try_read_text(path)
        # 取样若干字符用于探测分隔符
        sample = text[:4096]
        dialect = sniff_dialect(sample)
        reader = csv.reader(text.splitlines(), dialect)
        rows = list(reader)
        if not rows:
            return [], []
        header = rows[0]
        data = rows[1:]
        return header, data
    except UnicodeDecodeError as e:
        # 改进编码错误提示
        raise ValueError(
            f"CSV文件编码读取失败: {path}\n"
            f"错误详情: {str(e)}\n"
            f"解决建议:\n"
            f"1. 请确保CSV文件编码为UTF-8或GBK\n"
            f"2. 如果使用Excel保存CSV，请选择'UTF-8 CSV'格式\n"
            f"3. 可以用记事本打开文件，选择'另存为'并设置编码为UTF-8\n"
            f"4. 检查文件是否包含特殊字符或损坏"
        ) from e
    except Exception as e:
        # 其他错误的友好提示
        raise ValueError(
            f"CSV文件读取失败: {path}\n"
            f"错误详情: {str(e)}\n"
            f"解决建议:\n"
            f"1. 检查文件是否存在且可访问\n"
            f"2. 确认文件格式为有效的CSV格式\n"
            f"3. 检查文件是否正在被其他程序占用\n"
            f"4. 尝试重新生成或重新保存该CSV文件"
        ) from e


def read_file_flexible(path: Path, sheet_name: Optional[str] = None) -> Tuple[List[str], List[List[str]]]:
    """
    灵活读取文件，自动根据扩展名选择读取方式
    支持 CSV, TSV, XLS, XLSX 格式
    
    Args:
        path: 文件路径
        sheet_name: Excel工作表名称（仅对Excel文件有效，如果为None则使用活动工作表）
    
    Returns:
        (header, rows): 表头和数据行
    """
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {path}")
    
    suffix = path.suffix.lower()
    
    if suffix in ['.xlsx', '.xls']:
        # Excel文件
        return read_excel_file(path, sheet_name)
    elif suffix in ['.csv', '.tsv', '.txt']:
        # CSV/TSV文件
        return read_csv_flexible(path)
    else:
        # 未知扩展名，尝试按CSV处理
        try:
            return read_csv_flexible(path)
        except Exception as e:
            raise ValueError(f"不支持的文件格式: {suffix}。支持的格式: .csv, .tsv, .txt, .xlsx, .xls") from e


def write_csv(path: Path, headers: List[str], rows: List[dict]) -> None:
    """写入CSV文件，使用UTF-8-BOM编码确保Excel兼容性"""
    try:
        import pandas as pd
        # 使用pandas写入，更好的编码处理
        df = pd.DataFrame(rows, columns=headers)
        df.to_csv(path, index=False, encoding='utf-8-sig')
    except ImportError:
        # 回退到标准方法，使用UTF-8-BOM编码
        with path.open("w", encoding='utf-8-sig', newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k) for k in headers})


def write_excel(path: Path, headers: List[str], rows: List[dict], sheet_name: str = "Sheet1") -> None:
    """写入Excel文件"""
    if not EXCEL_AVAILABLE:
        raise ImportError("需要安装 openpyxl 才能写入Excel文件: pip install openpyxl")
    
    # 创建工作簿
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_name
    
    # 写入表头
    for col_idx, header in enumerate(headers, 1):
        worksheet.cell(row=1, column=col_idx, value=header)
    
    # 写入数据行
    for row_idx, row_data in enumerate(rows, 2):
        for col_idx, header in enumerate(headers, 1):
            value = row_data.get(header, "")
            worksheet.cell(row=row_idx, column=col_idx, value=value)
    
    # 自动调整列宽
    for column in worksheet.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)  # 限制最大宽度
        worksheet.column_dimensions[column_letter].width = adjusted_width
    
    # 保存文件
    workbook.save(path)
    workbook.close()


def read_csv_with_pandas_encoding_detection(file_content, filename: str = "unknown"):
    """
    使用pandas读取CSV文件，带智能编码检测
    专门用于处理web应用上传的文件内容
    
    Args:
        file_content: 文件内容（bytes或文件对象）
        filename: 文件名（用于错误提示）
    
    Returns:
        pandas.DataFrame: 读取的数据
    """
    import pandas as pd
    from io import BytesIO, StringIO
    
    # 如果是字节内容，需要检测编码
    if isinstance(file_content, bytes):
        # 清理NUL字符
        file_content = file_content.replace(b'\x00', b'')
        
        # 检测编码
        try:
            detection_result = chardet.detect(file_content)
            detected_encoding = detection_result.get('encoding', '').lower()
            confidence = detection_result.get('confidence', 0)
            
            # 规范化编码名称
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
                if file_content.startswith(b'\xef\xbb\xbf'):
                    encoding = 'utf-8-sig'
                else:
                    # 尝试不同编码
                    for enc in ['utf-8', 'gbk', 'utf-8-sig', 'gb2312']:
                        try:
                            file_content.decode(enc)
                            encoding = enc
                            break
                        except UnicodeDecodeError:
                            continue
                    else:
                        encoding = 'utf-8'  # 默认编码
            
            # 使用检测到的编码读取
            try:
                text_content = file_content.decode(encoding)
                return pd.read_csv(StringIO(text_content))
            except UnicodeDecodeError:
                # 编码失败，尝试其他编码
                for fallback_encoding in ['utf-8-sig', 'gbk', 'utf-8', 'gb2312', 'latin1']:
                    try:
                        text_content = file_content.decode(fallback_encoding)
                        return pd.read_csv(StringIO(text_content))
                    except (UnicodeDecodeError, pd.errors.EmptyDataError):
                        continue
                
                # 所有编码都失败
                raise ValueError(
                    f"无法读取CSV文件 '{filename}' - 编码检测失败\n"
                    f"解决建议:\n"
                    f"1. 请确保文件编码为UTF-8或GBK\n"
                    f"2. 如果使用Excel保存，请选择'UTF-8 CSV'格式\n"
                    f"3. 可以用记事本打开文件，选择'另存为'并设置编码为UTF-8\n"
                    f"4. 检查文件是否包含特殊字符或损坏"
                )
                    
        except Exception as e:
            # chardet检测失败，直接尝试常用编码
            for encoding in ['utf-8-sig', 'gbk', 'utf-8', 'gb2312']:
                try:
                    text_content = file_content.decode(encoding)
                    return pd.read_csv(StringIO(text_content))
                except (UnicodeDecodeError, pd.errors.EmptyDataError):
                    continue
            
            raise ValueError(
                f"无法读取CSV文件 '{filename}'\n"
                f"错误详情: {str(e)}\n"
                f"解决建议:\n"
                f"1. 检查文件是否为有效的CSV格式\n"
                f"2. 确保文件编码为UTF-8或GBK\n"
                f"3. 检查文件是否损坏或包含非文本内容"
            )
    else:
        # 如果是文件对象或字符串，直接使用pandas读取
        try:
            return pd.read_csv(file_content)
        except Exception as e:
            raise ValueError(
                f"CSV文件读取失败: '{filename}'\n"
                f"错误详情: {str(e)}\n"
                f"解决建议:\n"
                f"1. 检查文件格式是否正确\n"
                f"2. 确保文件内容完整且未损坏\n"
                f"3. 检查CSV分隔符是否正确（应为逗号）"
            )


def write_file_flexible(path: Path, headers: List[str], rows: List[dict], sheet_name: str = "Sheet1") -> None:
    """
    灵活写入文件，自动根据扩展名选择写入方式
    支持 CSV, XLSX 格式
    
    Args:
        path: 输出文件路径
        headers: 表头列表
        rows: 数据行列表
        sheet_name: Excel工作表名称（仅对Excel文件有效）
    """
    suffix = path.suffix.lower()
    
    if suffix in ['.xlsx', '.xls']:
        # Excel文件
        write_excel(path, headers, rows, sheet_name)
    elif suffix in ['.csv', '.tsv', '.txt']:
        # CSV文件
        write_csv(path, headers, rows)
    else:
        # 未知扩展名，默认按CSV处理
        write_csv(path, headers, rows)


def parse_supplier_box_prices(file_path: Path) -> dict:
    """
    解析温控箱供应商报价文件
    
    文件格式：
    列名: Route No., From, To, huaxin:16-30L, huaxin:31-60L, ..., shengsheng:16-30L, ..., yingji:..., zhongji:...
    
    Args:
        file_path: 报价文件路径（支持 .xlsx, .xls, .csv）
    
    Returns:
        Dict[str, Dict[str, float]]: {目的城市: {供应商: 价格}}
        价格取该供应商所有箱型价格的最小值（用于成本比较）
    """
    return _parse_supplier_box_prices_impl(file_path)


def parse_supplier_truck_prices(file_path: Path) -> dict:
    """
    解析冷链车供应商报价文件
    
    文件格式：
    列名: Route No., From, To, huaxin:PerTruckPrice, huaxin:Time, diantong:PerTruckPrice, ..., zhongji:...
    
    Args:
        file_path: 报价文件路径（支持 .xlsx, .xls, .csv）
    
    Returns:
        Dict[str, Dict[str, float]]: {目的城市: {供应商: 价格}}
    """
    return _parse_supplier_truck_prices_impl(file_path)


# 供应商拼音到中文的映射
SUPPLIER_PINYIN_MAP = {
    "huaxin": "华欣",
    "shengsheng": "生生",
    "diantong": "点通",
    "zhongji": "中集",
}


def _parse_supplier_box_prices_impl(file_path: Path) -> dict:
    """
    解析温控箱供应商报价文件实现
    
    列名格式: huaxin:16-30L, huaxin:31-60L, shengsheng:16-30L, ...
    """
    import logging
    logger = logging.getLogger("transport_optimizer.file_utils")
    
    if not file_path or not file_path.exists():
        logger.warning(f"温控箱供应商报价文件不存在: {file_path}")
        return {}
    
    try:
        header, rows = read_file_flexible(file_path)
        
        if not header or not rows:
            logger.warning(f"温控箱供应商报价文件为空: {file_path}")
            return {}
        
        # 规范化表头
        header = [h.strip() if h else "" for h in header]
        
        # 查找 "To" 列（目的城市），增加中文/模糊匹配
        to_idx = None
        for i, h in enumerate(header):
            hl = h.lower()
            if hl == "to" or "目的" in h or "to city" in hl or "dest" in hl:
                to_idx = i
                break
        
        if to_idx is None:
            logger.error(f"温控箱报价文件中未找到 'To' 列: {file_path}")
            logger.info(f"文件表头: {header}")
            return {}
        
        # 识别供应商价格列：格式为 "供应商拼音:箱型"，如 huaxin:16-30L
        # 每个供应商可能有多个箱型价格列，我们取最小价格用于比较
        supplier_columns = {}  # {供应商中文名: [列索引列表]}
        supplier_tokens = set(SUPPLIER_PINYIN_MAP.keys()) | set(SUPPLIER_PINYIN_MAP.values())
        
        for i, col_name in enumerate(header):
            col_clean = col_name.replace("：", ":")
            if ":" in col_clean and "time" not in col_clean.lower():
                parts = col_clean.split(":")
                supplier_token = parts[0].strip()
                supplier_lower = supplier_token.lower()
                supplier_cn = None
                if supplier_lower in SUPPLIER_PINYIN_MAP:
                    supplier_cn = SUPPLIER_PINYIN_MAP[supplier_lower]
                elif supplier_token in supplier_tokens:
                    supplier_cn = supplier_token  # 已是中文名
                if supplier_cn:
                    supplier_columns.setdefault(supplier_cn, []).append(i)
        
        if not supplier_columns:
            logger.warning(f"温控箱报价文件中未找到供应商价格列: {file_path}")
            logger.info(f"文件表头: {header}")
            return {}
        
        logger.info(f"解析温控箱供应商报价文件: {file_path}")
        logger.info(f"识别到的供应商列: {supplier_columns}")
        
        # 解析数据行
        prices = {}  # {目的城市: {供应商: 最小价格}}
        
        for row in rows:
            if len(row) <= to_idx:
                continue
            
            dest_city = row[to_idx].strip() if row[to_idx] else ""
            if not dest_city:
                continue
            
            if dest_city not in prices:
                prices[dest_city] = {}
            
            # 提取每个供应商的价格（取所有箱型中的最小价格）
            for supplier_cn, col_indices in supplier_columns.items():
                min_price = None
                for col_idx in col_indices:
                    if col_idx < len(row):
                        price_str = str(row[col_idx]).strip() if row[col_idx] else ""
                        if price_str:
                            try:
                                price_str = price_str.replace(",", "").replace("￥", "").replace("¥", "").replace("元", "")
                                price = float(price_str)
                                if price > 0:
                                    if min_price is None or price < min_price:
                                        min_price = price
                            except (ValueError, TypeError):
                                pass
                
                if min_price is not None:
                    prices[dest_city][supplier_cn] = min_price
        
        logger.info(f"成功解析 {len(prices)} 个城市的温控箱供应商报价")
        return prices
        
    except Exception as e:
        logger.error(f"解析温控箱供应商报价文件失败: {file_path}, 错误: {e}")
        return {}


def parse_supplier_box_prices_detailed(file_path: Path) -> dict:
    """
    解析温控箱供应商报价文件，返回按城市、供应商、箱型的详细报价
    
    列名格式: huaxin:16-30L, huaxin:31-60L, shengsheng:16-30L, ...
    
    Returns:
        Dict[str, Dict[str, Dict[str, float]]]: {目的城市: {供应商: {箱型: 价格}}}
    """
    import logging
    logger = logging.getLogger("transport_optimizer.file_utils")
    
    if not file_path or not file_path.exists():
        logger.warning(f"温控箱供应商报价文件不存在: {file_path}")
        return {}
    
    try:
        header, rows = read_file_flexible(file_path)
        
        if not header or not rows:
            logger.warning(f"温控箱供应商报价文件为空: {file_path}")
            return {}
        
        # 规范化表头
        header = [h.strip() if h else "" for h in header]
        
        # 查找 "To" 列（目的城市）
        to_idx = None
        for i, h in enumerate(header):
            hl = h.lower()
            if hl == "to" or "目的" in h or "to city" in hl or "dest" in hl:
                to_idx = i
                break
        
        if to_idx is None:
            logger.error(f"温控箱报价文件中未找到 'To' 列: {file_path}")
            return {}
        
        # 识别供应商价格列，保留箱型信息: {供应商中文名: {箱型: 列索引}}
        supplier_box_columns = {}  # {供应商中文名: {箱型: 列索引}}
        
        for i, col_name in enumerate(header):
            col_clean = col_name.replace("：", ":")
            if ":" in col_clean and "time" not in col_clean.lower():
                parts = col_clean.split(":")
                supplier_token = parts[0].strip()
                box_type = parts[1].strip() if len(parts) > 1 else ""
                
                supplier_lower = supplier_token.lower()
                supplier_cn = None
                if supplier_lower in SUPPLIER_PINYIN_MAP:
                    supplier_cn = SUPPLIER_PINYIN_MAP[supplier_lower]
                elif supplier_token in set(SUPPLIER_PINYIN_MAP.values()):
                    supplier_cn = supplier_token
                
                if supplier_cn and box_type:
                    if supplier_cn not in supplier_box_columns:
                        supplier_box_columns[supplier_cn] = {}
                    supplier_box_columns[supplier_cn][box_type] = i
        
        if not supplier_box_columns:
            logger.warning(f"温控箱报价文件中未找到供应商价格列: {file_path}")
            return {}
        
        logger.info(f"解析温控箱供应商详细报价: {file_path}")
        
        # 解析数据行
        prices = {}  # {目的城市: {供应商: {箱型: 价格}}}
        
        for row in rows:
            if len(row) <= to_idx:
                continue
            
            dest_city = row[to_idx].strip() if row[to_idx] else ""
            if not dest_city:
                continue
            
            if dest_city not in prices:
                prices[dest_city] = {}
            
            # 提取每个供应商每个箱型的价格
            for supplier_cn, box_cols in supplier_box_columns.items():
                if supplier_cn not in prices[dest_city]:
                    prices[dest_city][supplier_cn] = {}
                
                for box_type, col_idx in box_cols.items():
                    if col_idx < len(row):
                        price_str = str(row[col_idx]).strip() if row[col_idx] else ""
                        if price_str:
                            try:
                                price_str = price_str.replace(",", "").replace("￥", "").replace("¥", "").replace("元", "")
                                price = float(price_str)
                                if price > 0:
                                    prices[dest_city][supplier_cn][box_type] = price
                            except (ValueError, TypeError):
                                pass
        
        logger.info(f"成功解析 {len(prices)} 个城市的温控箱供应商详细报价")
        return prices
        
    except Exception as e:
        logger.error(f"解析温控箱供应商详细报价文件失败: {file_path}, 错误: {e}")
        return {}


def _parse_supplier_truck_prices_impl(file_path: Path) -> dict:
    """
    解析冷链车供应商报价文件实现
    
    列名格式: huaxin:PerTruckPrice, diantong:PerTruckPrice, zhongji:PerTruckPrice
    """
    import logging
    logger = logging.getLogger("transport_optimizer.file_utils")
    
    if not file_path or not file_path.exists():
        logger.warning(f"冷链车供应商报价文件不存在: {file_path}")
        return {}
    
    try:
        header, rows = read_file_flexible(file_path)
        
        if not header or not rows:
            logger.warning(f"冷链车供应商报价文件为空: {file_path}")
            return {}
        
        # 规范化表头
        header = [h.strip() if h else "" for h in header]
        
        # 查找 "To" 列（目的城市）
        to_idx = None
        for i, h in enumerate(header):
            if h.lower() == "to":
                to_idx = i
                break
        
        if to_idx is None:
            logger.error(f"冷链车报价文件中未找到 'To' 列: {file_path}")
            logger.info(f"文件表头: {header}")
            return {}
        
        # 识别供应商价格列：格式为 "供应商拼音:PerTruckPrice"
        supplier_columns = {}  # {供应商中文名: 列索引}
        
        for i, col_name in enumerate(header):
            col_lower = col_name.lower()
            if "pertruckprice" in col_lower and ":" in col_name:
                parts = col_name.split(":")
                supplier_pinyin = parts[0].lower().strip()
                
                if supplier_pinyin in SUPPLIER_PINYIN_MAP:
                    supplier_cn = SUPPLIER_PINYIN_MAP[supplier_pinyin]
                    supplier_columns[supplier_cn] = i
        
        if not supplier_columns:
            logger.warning(f"冷链车报价文件中未找到供应商价格列: {file_path}")
            logger.info(f"文件表头: {header}")
            return {}
        
        logger.info(f"解析冷链车供应商报价文件: {file_path}")
        logger.info(f"识别到的供应商列: {supplier_columns}")
        
        # 解析数据行
        prices = {}  # {目的城市: {供应商: 价格}}
        
        for row in rows:
            if len(row) <= to_idx:
                continue
            
            dest_city = row[to_idx].strip() if row[to_idx] else ""
            if not dest_city:
                continue
            
            if dest_city not in prices:
                prices[dest_city] = {}
            
            # 提取每个供应商的价格
            for supplier_cn, col_idx in supplier_columns.items():
                if col_idx < len(row):
                    price_str = str(row[col_idx]).strip() if row[col_idx] else ""
                    if price_str:
                        try:
                            price_str = price_str.replace(",", "").replace("￥", "").replace("¥", "").replace("元", "")
                            price = float(price_str)
                            if price > 0:
                                prices[dest_city][supplier_cn] = price
                        except (ValueError, TypeError):
                            pass
        
        logger.info(f"成功解析 {len(prices)} 个城市的冷链车供应商报价")
        return prices
        
    except Exception as e:
        logger.error(f"解析冷链车供应商报价文件失败: {file_path}, 错误: {e}")
        return {}
