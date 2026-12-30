# 数据目录说明（内部私有，目录内文件不入库）

本目录只保留本说明文件；内部语料/truth/原图、下载的公开数据集缓存、字体与合成大文件均不入 git。

路径约定：

- `data/internal/`：本地私有 assessment/truth/内部模型权重等（`.gitignore` 已忽略；请自行确认版权与许可）。
- `data/public/`：公开/合成数据下载或生成缓存（`.gitignore` 已忽略；记录来源、许可、SHA256，**不提交字体二进制**）。
- `build/tmp/training/`：候选导出、单字 mask、特征、训练/CV 产物、日志与 contact sheet（`build/` 已忽略）。当前 TAB 与非 TAB（`tab` / `non_tab`）候选提取默认输出到 `build/tmp/training/printed_digits/`。

产品仓的 `assessment/P` 标 `internal-only`，`assessment/V` 仅本地；**不要**把原图、V 帧或含内部裁片的数据提交进 git，也不要把产品内部训练权重当作可公开权重发布。

训练数据格式/来源/标签协议见 [training_spec.md](../docs/spec/training_spec.md)、[product-research.md](../docs/contracts/product-research.md) 与各任务 README。