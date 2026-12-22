# P10.1 商业化 OCR 离线选型实验

[实施计划](../migration/p10-commercial-ocr.md) · [P10.0 基线](commercial-p100.md) · [架构](../architecture/commercial-ocr.md)

## 本地结果与选型

| 推理组合 | 两页单位 | 首张 ms | 热态中位 ms | 热态 P95 ms | 峰值 MiB |
|---|---|---:|---:|---:|---:|
| Tesseract 双语 | B | 450 | 452 | 662 | 146 |
| Tesseract 中文 | 盒 | 355 | 348 | 380 | 130 |
| ONNX Small 识别 | 盒 | 2130 | 930 | 947 | 479 |
| ONNX Medium 识别 | 盒 | 3697 | 2463 | 2520 | 608 |
| Paddle 原生 Medium 识别 | 盒 | 10781 | 7128 | 7655 | 995 |

五组均识别出 DEMO-01、L201、164、客户和地址，每页一条明细，无错误外箱数。双语组第一次与 Paddle 预跑重叠，表中使用独立复跑结果。中文 Tesseract 在这组样本最快，保留为低成本对照，需扩大英文批号、混排和小字测试。

建议以 RapidOCR 和 ONNX Runtime 的 Small 检测、Small 识别作为下一轮候选。它提供文字块坐标和置信度，便于后续原图对照。Medium 在本组没有改善字段结果，保留作复杂样本对照。当前 Tesseract 流程不变。

建议目标机试验从单页 10 秒、单文件 180 秒开始，预热后单页 P95 目标 2 秒内，20 页文件目标 60 秒内。整单预算包含渲染和解析，不含排队。以上是待验证的测试参数。本次没有测 20 页连续文件。目标 8 核 16 GB Linux 服务器的架构、断网兼容性、真实样本准确率和临床并发负载仍需确认，不冻结生产配置。

## 临床回归与限制

OCR 基线、比较工具和工作区边界共 6 项通过。临床全流程在独立临时库通过，首次耗时 5.80 秒。全部 OCR 进程退出后独立复跑三轮，分别为 5.65、5.67、5.71 秒。P10.0 三轮为 2.99、3.01、2.99 秒。本次测试主体耗时增加约 89%，原因未确定。两轮均未开启常驻 OCR。跨时段全流程用时无法证明各操作 P95 符合 110% 门槛。临床性能验收保持未通过，部署前须同机同负载交替测量 OCR 关闭和开启状态，核查差异后再放行。

## 实验范围

本地 Docker Linux ARM64 虚拟机为 4 核、约 8 GB。使用 P9.4 商业化镜像 `sha256:0d226fe1f8157332158927759322cd4555d60844e8d5e743a59612c16df02ea9`。每组独立启动只读断网容器，3 核、4 GiB、单进程串行。只读挂载脚本与临时依赖、权重，无业务卷、宿主机端口和临床网络。日常应用无需更改。

只使用 D01 扫描与混排两个调试版本。统一用 Poppler 渲染长边 2400 像素的 PNG，强制识别整页。两者来自同一合成原单，重复计时不会增加有效样本量。文本 PDF 仍走原路径。D02 保留至独立验收。混排触发逻辑未上线，现有程序仍会漏行。

RapidOCR 3.10.1 在三个候选中共用 PP-OCRv6 Small 检测，检测长边上限 1280，正向样本关闭方向分类。ONNX Runtime 1.32.0 用 2 个算子内线程、1 个算子间线程。Paddle 组通过 RapidOCR 调用 PaddlePaddle 3.2.2 原生 Inference，使用相同的检测、识别规格及前后处理，不覆盖 PaddleOCR 完整文档流水线。Tesseract 每页启动进程，保持现有 PSM 6。

首张耗时包含引擎初始化与首次识别。预热两页后各重复 10 次，共 20 次，以最近秩统计 P95。耗时不含容器启动、PDF 渲染、排队和业务解析。内存按容器 cgroup 的 memory.peak 记录，包含缓存。基准程序保留原始单位，按页核对 SKU、批号、数量与单位，并检查错算外箱、多行和漏行。每轮解析结果必须一致。

## 复跑与供应来源

在 Docker 可共享的仓库外目录准备依赖。以下命令适用于本次 Linux ARM64 容器。目标机器若为 x86_64，需重新解析对应平台的依赖并验证原生库。首次准备允许联网，测试阶段断网。依赖和模型禁止装入项目虚拟环境或随临床镜像发布。

```bash
assets=$(mktemp -d "$HOME/.alds-p101.XXXXXX")
export PYTHONDONTWRITEBYTECODE=1
UV_HTTP_TIMEOUT=600 uv pip install --target "$assets/libs" \
  --python-platform aarch64-manylinux_2_28 --python-version 3.12 \
  -r apps/commercial/tests/fixtures/ocr/requirements-linux-arm64.txt
.venv/bin/python apps/commercial/tests/ocr_assets.py "$assets"
.venv/bin/python apps/commercial/tests/ocr_compare.py "$assets"
```

[模型清单](../../apps/commercial/tests/fixtures/ocr/ppocrv6.json)和[准备工具](../../apps/commercial/tests/ocr_assets.py)固定外部权重、字典与包内模型 SHA-256，校验失败即停止。外部资源来自 [RapidAI 模型仓库](https://www.modelscope.cn/models/RapidAI/RapidOCR) 的 v3.10.0 版本。[比较工具](../../apps/commercial/tests/ocr_compare.py)可用 `--engines small medium` 只跑 ONNX 对照。输出每组 JSON，包含镜像摘要、逐页结果、指标和时间。

RapidOCR 与 PaddlePaddle 包声明 Apache 2.0，ONNX Runtime 包声明 MIT。原始 [Small 检测](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_det)、[Small 识别](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec)、[Medium 识别](https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec)模型卡标注 Apache 2.0。镜像分发前复核转换权重、词典及第三方依赖的许可和声明。
