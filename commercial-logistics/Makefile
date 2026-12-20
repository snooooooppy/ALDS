.PHONY: help install install-dev test test-cov lint format clean build docs
.DEFAULT_GOAL := help

help: ## 显示帮助信息
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## 安装项目依赖
	pip install -e .

install-dev: ## 安装开发依赖
	pip install -e ".[dev]"
	pre-commit install

test: ## 运行测试
	pytest tests/ -v

test-cov: ## 运行测试并生成覆盖率报告
	pytest tests/ -v --cov=src/transport_optimizer --cov-report=html --cov-report=term

lint: ## 运行代码检查
	flake8 src/ tests/
	mypy src/

format: ## 格式化代码
	black src/ tests/
	isort src/ tests/

format-check: ## 检查代码格式
	black --check src/ tests/
	isort --check-only src/ tests/

clean: ## 清理构建文件
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info/
	rm -rf .pytest_cache/
	rm -rf .coverage
	rm -rf htmlcov/
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete

build: clean ## 构建包
	python -m build

docs: ## 生成文档
	@echo "文档生成功能待实现"

validate-config: ## 验证配置文件
	transport-optimizer validate

run-example: ## 运行示例
	transport-optimizer plan --input input_tables/输入示例_0724.csv

# 开发工作流快捷命令
dev-setup: install-dev ## 设置开发环境
	@echo "开发环境设置完成！"

dev-test: format-check lint test ## 运行完整的开发测试流程

dev-release: dev-test build ## 准备发布版本
