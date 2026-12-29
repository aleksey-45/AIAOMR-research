# 数据目录（内部私有）

本目录不包含任何内部语料/truth/原图/合成大文件；这些文件按许可放在本机私有目录或 `data/internal/`（`.gitignore` 忽略）。

预期：

- `data/internal/`：本地私有 assessment/truth/导出 glyph（不入库；请自行确认版权/许可）。
- `build/tmp/training/`：导出、特征、训练/CV 产物、日志（忽略）。
- 公开/合成数据由脚本按 manifest 生成/下载到 `data/public/` 或 `build/tmp/`；记录来源、许可、SHA256，不提交字体/大文件。

产品仓的 `assessment/P` 为 `internal-only`，`assessment/V` 仅本地；**不要**复制到本仓公开提交。

训练数据格式/来源/标签协议见 [docs/spec/training_spec.md](../docs/spec/training_spec.md) 与各任务 README。
