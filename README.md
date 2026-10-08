## Upstream Project

This project is based on
[TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents).

The original project is licensed under its original license.
This repository contains modifications developed for the CS5351
Agentic Software Engineering Project.

## 开发环境

小组使用 Linux + Python 3.13。克隆仓库后，在仓库根目录选择一种方式安装：

### uv

```bash
uv venv --python 3.13
source .venv/bin/activate
uv pip install -e ".[dev]"
```

命令说明见 [uv 官方文档](https://docs.astral.sh/uv/pip/environments/)。

### Conda

```bash
conda create -n tradingagents37 python=3.13 -y
conda activate tradingagents37
python -m pip install -e ".[dev]"
```

### 验证

在已激活的环境中执行：

```bash
python -c "import tradingagents; print(tradingagents)"
tradingagents --help
pytest
```

`pytest` 默认仅运行 `test/offline/`，不需要真实 API key。
`pytest test/live --collect-only` 可检查 live 测试收集；完整运行
`pytest test/live` 或实际分析流程，需要配置对应服务的 credentials/API key。

日常开发激活所选环境即可。Editable 安装下，修改 `src/` 中的 Python
代码通常无须重新安装；修改依赖或安装配置后重新执行安装命令。

> Windows 补充：若 CLI 子进程出现 UTF-8/GBK 编码错误，可在 CMD 中执行
> `set PYTHONUTF8=1` 后重试，仅对当前终端及其子进程生效。Linux 通常无需此设置。

具体的api配置，请去读原版的README.md
https://github.com/fall525/TradingAgents-GroupProject37/blob/main/README.md
