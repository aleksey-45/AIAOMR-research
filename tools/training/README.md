# 训练工具（dev-only）

本目录放离线训练/导出/评测脚本；不进入产品运行链。共同规则见 [docs/spec/training_spec.md](../../docs/spec/training_spec.md)。

约定：

- `tools/training/common/`：切分、CV、校准、权重导出/`--check`、特征 parity 等通用设施；
- `tools/training/<task>/`：任务 README、数据导出/标签、`split.json`、`train.py`、`export.py`、`model_manifest.json`；
- 原始数据/特征/CV/模型/日志只写 `build/tmp/training/`（或 `data/internal/`，均已忽略）；不提交大文件/内部语料/PDF；
- 只通过产品导出的 glyph/evidence 获取候选，不在本仓重写候选几何；
- 最终模型只把权重/manifest/C++ 推理带回产品仓；9 个候选模型与 CNN 实验留在本仓。

当前任务：

- [printed_digits/README.md](printed_digits/README.md)（M-1 数据导出待实现）
- staff OMR 研究（待建）
