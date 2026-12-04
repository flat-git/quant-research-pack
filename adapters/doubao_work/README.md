# 豆包工作 / 扣子空间 适配包（Compact Mode）

面向**豆包工作 / 扣子空间**受限云沙箱（项目约 20 文件上限、部署态单文件约 16MB、1GB 磁盘、约 1 小时闲置容器回收、不依赖外网 `pip install`）优化的纯 Python 标准库适配层。

## 包含资产
- [system_prompt_compact.md](system_prompt_compact.md)：粘贴进豆包指令框的运行指南（含 Step 0 解压至 `/tmp/qpack`、S0->S5 命令主线表、Compact Mode `workspace.sqlite`、`TR-U/TR-R/TR-K` 门禁与 `Ephemeral Relay` 跨会话复核）。
- [quickstart_bundle_guide.md](quickstart_bundle_guide.md)：从本地一键打包、处理 `> 16MB` CSV/扫描 PDF，到 1 小时回收前打包 `relay_snapshot.zip` 并新开会话双包上传复核的操作手册。

## 一键生成上传包

```bash
python3 scripts/export_adapters.py --target doubao_work --out ./dist
```

生成产物位于 `dist/doubao_work/`：核心单文件 `doubao_quant_starter.zip`（不含 `export_adapters.py` 与 Codex 专属 `AGENTS.md`）仅占 1 个上传槽位，解压至 `/tmp/qpack` 后即可调用全部 L0 脚本与 6 大域包。关于 `/tmp/qpack` 解压后的文件是否计入平台 20 文件配额，建议在首次使用时结合当前沙箱版本实测确认。
