@echo off
chcp 65001 >nul
REM 文件重命名批处理脚本 - Windows版本
REM 将input_tables中的中文文件名重命名为英文

echo ======================================================================
echo 文件重命名工具 - 将中文文件名转换为英文
echo ======================================================================
echo.

cd /d "%~dp0.."
set "INPUT_DIR=input_tables"
set "BACKUP_DIR=input_tables_backup"

REM 创建备份目录
if not exist "%BACKUP_DIR%" (
    echo 📦 创建备份目录: %BACKUP_DIR%
    mkdir "%BACKUP_DIR%"
)

echo 📂 输入目录: %INPUT_DIR%
echo.

REM 重命名配置文件
call :rename_file "冷链车装载量.csv" "truck_capacity.csv"
call :rename_file "温控箱装载量.csv" "box_capacity.csv"
call :rename_file "温控箱类型与单价.csv" "box_price.csv"
call :rename_file "经销商清单.csv" "dealers.csv"
call :rename_file "经销商清单.txt" "dealers.txt"
call :rename_file "目的地路线运费与时效.csv" "route_cost_eta.csv"

REM 重命名输入示例文件
call :rename_file "输入示例_0724.csv" "input_sample_0724.csv"
call :rename_file "输入示例_0724.xlsx" "input_sample_0724.xlsx"
call :rename_file "输入示例_0815.csv" "input_sample_0815.csv"
call :rename_file "输入示例_0815.xlsx" "input_sample_0815.xlsx"
call :rename_file "输入示例_0822-2.csv" "input_sample_0822-2.csv"
call :rename_file "输入示例_0822-3.csv" "input_sample_0822-3.csv"
call :rename_file "输入示例_0822.csv" "input_sample_0822.csv"
call :rename_file "输入示例_0822.xlsx" "input_sample_0822.xlsx"
call :rename_file "输入示例.csv" "input_sample.csv"
call :rename_file "输入示例.xlsx" "input_sample.xlsx"

REM 重命名输出示例
call :rename_file "输出示例.csv" "output_sample.csv"

REM 重命名拣货单详情
call :rename_file "拣货单详情082x.csv" "picking_details_082x.csv"
call :rename_file "拣货单详情202508.csv" "picking_details_202508.csv"

REM 重命名Mock文件
call :rename_file "mock_输入示例_生成.csv" "mock_input_sample_generated.csv"

echo.
echo ======================================================================
echo 重命名完成！
echo ======================================================================
echo ✅ 所有文件已重命名
echo 📦 原文件已备份到: %BACKUP_DIR%
echo.
echo ⚠️  注意：请手动删除备份文件，或在确认无误后删除
echo.
pause
goto :eof

:rename_file
set "OLD_FILE=%INPUT_DIR%\%~1"
set "NEW_FILE=%INPUT_DIR%\%~2"
set "BACKUP_FILE=%BACKUP_DIR%\%~1"

if exist "%OLD_FILE%" (
    REM 备份原文件
    copy "%OLD_FILE%" "%BACKUP_FILE%" >nul 2>&1
    
    REM 如果目标文件已存在，先备份
    if exist "%NEW_FILE%" (
        echo ⚠️  目标文件已存在，备份: %~2
        copy "%NEW_FILE%" "%BACKUP_DIR%\%~2.backup" >nul 2>&1
    )
    
    REM 重命名
    move /Y "%OLD_FILE%" "%NEW_FILE%" >nul 2>&1
    if errorlevel 1 (
        echo ❌ 失败: %~1
    ) else (
        echo ✅ 重命名: %~1 -^> %~2
    )
) else (
    echo ⏭️  跳过（文件不存在）: %~1
)
goto :eof

