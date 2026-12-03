# 豆包工作 / 扣子空间 适配包（Compact Mode）

面向**豆包工作 / 扣子空间**云端弱沙箱（单项目 20 文件墙、单文件 16–20MB 上限、1GB 磁盘、1 小时容器回收、纯标准库无外网 `pip install`）深度优化的零依赖适配层。

## 包含资产
- [system_prompt_compact.md](system_prompt_compact.md)：直接粘贴进豆包工作指令框的运行宪法（强制 Compact Mode `<= 14/20` 文件、`workspace.sqlite`、Chunked Ingest `< 16MB`、`2-Gate Fast-Track`、L0 内联 SVG 与 `Ephemeral Relay`）。
- [quickstart_bundle_guide.md](quickstart_bundle_guide.md)：从本地一键打单包、处理 `> 16MB` CSV/扫描 PDF，到 1 小时回收前导出 `relay_snapshot.zip` 跨会话冷启动盲检的完整操作手册。

## 一键生成上传单包

```bash
python3 scripts/export_adapters.py --target doubao_work --out ./dist
```

生成产物位于 `dist/doubao_work/`，核心单文件 `doubao_quant_starter.zip` 仅占 1 个上传槽位，解压后即可零外部依赖运行全套 L0 引擎与 6 大域包。
