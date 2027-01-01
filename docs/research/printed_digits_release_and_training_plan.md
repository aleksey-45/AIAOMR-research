# 印刷数字数据集：发布、清洗与桶设计

日期：2026-12-31（最近修订：2026-12-31 晚）  状态：首轮发布包已发布（GitHub Release `dataset-2026-12-31`；含 6 条标签修正、dedup 视图与 16:25 的逐字灰度重提取）；Track A 训练标签采用 owner 规则修订快照（单人标注口径，见 [标签说明](../../tools/training/printed_digits/labels/README.md)），不再以全量独立二审阻塞 Track A pilot。首轮包快照：候选 35,598、首轮标签 35,011（正类 28,977 + `other` 5,937 + `digit_fragment` 97）、`excluded_nondigit` 587、拍号排除 0；manifest sha256 `ad8e05e0…`、labels sha256 `1f265f09…`；产品 `caf03306`（schema 3，逐字灰度）。**2026-12-31 晚修订快照**：`labels/reviewed_20261231.jsonl`（35,002 标签，正类 28,977 含 `X` 615，`other` 5,928，`digit_fragment` 97）与 `excluded_nondigit_20261231.jsonl`（596 条，`letter_o_in_text` 20 条）；已发布 Release `dataset-2026-12-31` 与本包 `SHA256SUMS` 不原地修改；训练与实验按 [研究计划](printed_digits_plan.md) §0.1 的 Track A / Track B 双轨执行。

## 0. 命名与标识

- **不使用版本号**：发布物不做任何编号，也不用版本式命名。每个发布物用“日期 + manifest sha256（训练快照另加标签与 split 的哈希）”标识，git tag / release 也用日期。
- 发布目录用描述性名字：**`original/`**（首轮完整候选池）、**`clean/`**（11 类自然分布训练视图，标签仍为首轮）与 **`dedup/`**（每张唯一归一化图像一行，次级未见字形视图）；二审后的最终训练快照另冻结。
- 仓库内历史报告、旧归档与既有字段里的旧叫法只作溯源保留；新建文档、对外发布名与 blog 不再使用版本式命名。

## 1. 文献原则与本项目的映射

1. **Datasheets for Datasets（Gebru 等，CACM 2021）** 与 **Data Cards（Pushkarna 等，FAccT 2022）**：数据集应说明动机、组成、采集、预处理/清洗、推荐用途、不推荐用途、分发与维护，以及局限。→ 两个快照都要有数据卡；明确首轮清洗快照只作审阅/透明，不用于最终 benchmark；逐桶写明标签定义、排除理由、覆盖与限制。
2. **Leakage and the reproducibility crisis（Kapoor 与 Narayanan，Patterns 2023）**：数据泄漏普遍存在，划分、预处理与测试复用都可能造成虚高；应在看测试结果前固定流程与划分。→ 按 unit 分组划分，派生/stress 单元同组，锁死 `split.json` 与 `PREREG.md`；测试集不参与调参、负样本挖掘或阈值选择，最终测试只跑一次。
3. **Pervasive Label Errors in Test Sets（Northcutt 等，NeurIPS 2021）**：常用测试集也有大量标签错误，测试标签错误会改变模型排名；算法标记需人工确认。→ 测试集标签必须全量二审；训练集至少做分层抽审与高风险类全审；二审由人签核，不能用 truth 或模型自动贴标签。
4. **Confident Learning（Northcutt 等，JAIR 2021）**：可用模型后验概率与噪声联合分布排序疑似标签错误，提高人审效率。→ 仅把其作为“优先看哪些”的排序器，且只用训练折的 out-of-fold 预测；测试标签一律人工确认；不把模型预测当标签。
5. **Deduplicating Training Data Makes Language Models Better（Lee 等，ACL 2022）**：精确/近重复会带来记忆与 train-test overlap；去重可减少泄漏、改善评测。→ 本数据存在大量同字体精确重复 mask（见 §2）；保留原始池、提供去重视图与重合率报告，评测同时报原始与去重口径；P 内部重复多，V 零重合，V 作为主要外部测试。
6. **A systematic study of the class imbalance problem in CNNs（Buda 等，Neural Networks 2018）**：类别不均衡会损害 CNN；过采样在其实验中最稳健，阈值化可校正先验。→ X（615）与 9（1,172）稀少；只在训练折内做类别权重/过采样消融并写进 PREREG，测试保持自然分布；报告 per-class 与 macro-F1，不丢弃稀有类。
7. **Selective Classification for Deep Neural Networks（Geifman 与 El-Yaniv，NeurIPS 2017）**：拒认/选择性预测是独立于闭集分类的决策层，按覆盖率和风险权衡。→ 主任务固定 11 类；`other` 与数字残片是拒认/弃权资源，不做第 12 类；单独评估 risk–coverage、accepted precision 与拒认类型。

## 2. 当前诊断

### 2.1 标签与真值

- 35,011 条是 **first pass、未二审**；所有候选均已有确定归类。
- 16 个有 truth 单元中 6 个网格不一致（其中 5 个含 X），`expected` 未透传 `dead`/`Muted`；truth 只能作二审线索。
- 数字残片 97 已确定归类，不进 11 类、主指标或 `other` 负样本。

### 2.2 单元、重复与 split

- 36 个 formal 单元：P 27 + V 9；P 以 synthetic GP 导出为主（4 个 scan：`kletka`、`night_dancer`、`old_man_and_sea`、`P/piano/parade`），V 9 个是 video_screenshot。
- **P 留出建议**：`P/bass/night_dancer`（scan，522 正类）、`P/bass/black_shout`（synthetic，1,255 正类，14 X）、`P/bass/go_go_maniac`（synthetic，2,009 正类，112 X）；三者都有 truth、含全部 11 类与 tab/non-tab。
- **训练 P**：其余 P 单元中再拿掉 `P/bass/slur_tie_slide_stress`（405 正类，合成 stress fixture，无独立 truth）、`P/bass/gallery_without_tab`（188 正类，派生自 `staff_gallery`）、`P/piano/parade`（2 候选、0 正类）→ 21 个单元，**17,983 正类 / 470 X**；被拿掉的三个合计 593 正类、190 `other`。
- **V 外部**：9 个单元全部外部测试，**6,615 正类 / 19 X**；V 与 P 的精确 mask 重合为 0。
- 校验：17,983 + 3,786 (P 留出) + 6,615 (V) + 593 (单列) = 28,977 正类；X 470 + 126 + 19 = 615。
- 28,977 正类有 7,968 个精确重复 mask 副本（27.5%）、1,921 组跨 unit 重复；P 留出正类中 36.3% 在训练 P 有相同 mask（V 为 0%）；`kletka` 610 正类仅 66 个不同 mask，`slur_tie_slide_stress` 405/63，`plan_b` 3,198/2,241。

### 2.3 `other` 与负样本

- `other` 5,937：`printed_measure` 2,888、`repeat_ending` 1,590、`tuplet` 1,271、`tab` 179、`multi_rest_count` 9；47.8% 墨占比 ≥50%、28.0% ≥75%、16.0% 为精确重复副本（951 条），含 O 形字母与批量归入项。
- 按 unit 分：训练 P 4,539、P 留出 365、V 843、单列三单元 190。
- 它不能直接作为主模型的第 12 类；只在拒认/校准研究中使用，且需去重、分型、移出 O 形与仅上下文可拒项。

## 3. 桶设计：用什么、抛弃什么

| 桶 | 数量 | 主训练/评测用途 | 建议 |
|---|---:|---|---|
| `0–9` | 28,362 | 11 类正类 | **保留**；按 unit split；报告 per-class/macro-F1。 |
| `X` | 615 | 第 11 类正类 | **保留**；训练折内做类别权重/过采样消融；不丢稀有类。 |
| `other` | 5,937 | 拒认/硬负样本研究池 | **不直接进主训练/主指标、不做第 12 类**；raw 保留作审计；评测/训练用的负样本子集需分型、去重、去 O 形/上下文碎片后再抽取。 |
| `digit_fragment`（数字残片） | 97 | 不计入 11 类，不进负类 | **保留为单独排除/辅助桶**；可用于单独的“残片拒认”分析，不参与主训练/主指标/`other`。 |
| `excluded_nondigit` | 587 | 训练/评测均不用 | **抛弃出训练与评测**；只留审计清单。 |

校验：28,362 + 615 + 5,937 + 97 + 587 = 35,598。`excluded_nondigit` 是排除项，不作为标签桶，也不进训练、主指标或 `other`。拍号自动排除规则保留：本轮唯一命中 `P/bass/ishizue_no_kakan:pm_p3_x3051_y4507_w11_h28` 经核对是第 117 小节印刷号“117”的首个“1”，已纠正并归入标签 `1`；最终拍号排除 0 条。

单元层面的“抛弃/单列”：`P/piano/parade`、`P/bass/slur_tie_slide_stress`、`P/bass/gallery_without_tab` 不进主训练与主测试（保留在原始清单与审计中，这三者的正类均不参与主训练/主测试）。`staff_gallery` 保留在训练；`gallery_without_tab` 不再作为第二份相同页面。`P/clarinet` 的低正类单元与 `V/piano/cut_your_rings` 不抛弃，但只作分层/探索性报告，尤其 V/piano 正类仅 29、V 整体 X 仅 19。

## 4. 清洗到训练快照的顺序

> 2026-12-31 晚 owner 修订说明：执行者为单人 owner（无第二标注者），训练标签采用人工快照 + owner 规则修订，不强制以“全量独立双人二审”阻塞 Track A 训练；标签口径在 PREREG 与论文 limitations 如实披露为单人标注。原“全量双人二审”改为 Track B 正式论文快照前的可选加强核验项（若做须由人逐张确认、记录 diff 并另起新日期快照，不覆盖历史发布包）。

1. **冻结规则与标签修订快照**：写标签协议与对应 PREREG（11 类、X 正类、拍号排除）；`4x` 的 `x` 按视觉叉形字形归 `X`、完整字母 `o`/`O` 入 `excluded_nondigit` 规则已由 owner 2026-12-31 写死并落盘为 `labels/reviewed_20261231.jsonl`（35,002 条）与 `excluded_nondigit_20261231.jsonl`（596 条，哈希见 `labels/reviewed_20261231.report.json`）；tie 等其余规则在对应 PREREG 内写死。
2. **冻结 split**：沿用发布包 `clean/split.json` 固定的 21 个训练 P 单元、3 个 P 留出、9 个 V 外部、3 个单列单元；训练前把同一划分与 `manifest_sha256`/标签 sha256 写进 `PREREG-deploy.md` / `PREREG.md`，测试不参与调参、选参或校准。
3. **分级 truth 审计与 X 计分补齐**：Track A 训练启动不等待全量 truth 网格对齐（训练标签来自人工快照）；但 Track A 合入产品前必须完成离线只读 X 真值读取（原始 `truth/<id>.json` 的 `dead` 与 GPIF `Muted`）与同一对齐器端到端 X precision/recall 评分（补齐 `tab_note_f1` 对 X 的盲区）；6 个 `expected` 格数不一致单元的网格审计用于核对与 Track B 分析，只修研究侧对齐、绝不改产品 `expected` 迎合输出。
4. **标签质量核验（单人分级）**：Track A 采用现有修订标签快照 + 跑后只读错例分析（统计模型与标签不一致样本中确认的标签噪声比例作为限制披露；不得根据测试集模型预测反改测试主标签）；Track B 若做额外重点复核（如 `X`、`9/8`、回捞项与评测分歧集），必须由人逐张确认、记录规则版本与首轮→修订 diff 后另存新日期快照，报告如实写明仍为单人标注。
5. **负样本整理（Track B 拒认研究前必做）**：`other` 修订原始池（5,928 条）保留；去精确副本、分型（实心条/细竖线/字母/谱线/符头/符干/小节线等）并移出仅上下文可拒与残片项；评测负样本 `neg_eval` 只从 P 留出 + V 取并独立冻结，训练负样本 `neg_train` 只在训练单元内挖掘或抽取，`test` 与 `neg_eval` 绝不参与训练、mining 或阈值选择。
6. **重复口径**：发布保留原始重复并附 `mask_sha256`/`gray_sha256`；主表同时报实例级与 `dedup` 去重视图口径；报告与训练 P 的精确重合率；V 为主要外部测试；可加“移除与 P 留出相同哈希训练项”的严格消融，但不作唯一主指标。
7. **分级建表与门禁**：Track A 直接用 `clean` 正类训练/固定划分与 `examples.csv` 的 `unit_key` 做内层 CV（无需为 `other` 重建 `clean`），配合 `PREREG-deploy.md` 过 harness 门禁（unit 不相交、Pipeline 折内预处理、负控制、特征白名单）后开跑；Track B 建表生成 `train_positive`、`test_positive`、`neg_eval`、`neg_train`、`other_raw`、`digit_fragment`、`excluded_*`，核对计数、无 unit 跨 split、绑定标签/manifest/split 哈希并在 `PREREG.md` 冻结后正式运行。
8. **发布/记录训练快照**：数据卡或实验元数据写日期、源 commit/exe、manifest/标签/split/特征哈希、逐桶与逐来源/单元计数、标注与 truth 审计范围及已知限制；若 Track B 达到对外发布训练快照标准，**另起按日期命名的新 Release，不覆盖首轮清洗快照 `dataset-2026-12-31`**。

## 5. 首轮清洗快照发布清单

- [x] 确认发布快照 manifest 哈希与 `review/state/summary.md` 一致。
- [x] 数据与标签可以公开；按 MNIST 的协议采用 **CC BY-SA 3.0**（代码仍为 Apache-2.0）。
- [x] 生成 MNIST 式发布包：`original/`（全量首轮池）+ `clean/`（11 类、按 unit 划分的 IDX 训练视图）；本地暂存 `build/tmp/training/printed_digits/release/`，干净包 6.0 MB、原始包 95.4 MB、合并包 104.1 MB。
- [x] 研究仓 commit + 建 remote + push；产品仓 `origin` 已 push（`a19bbe7e`、`7f1b57a5` 等；`hust` 仍落后）。
- [x] 将 `release/dist/` 上传到 GitHub Release；替换 blog 的“研究仓链接待补”。

### 5.1 发布格式：按 MNIST 的方式

**已落地。** MNIST 发布 4 个 gzip 压缩的 IDX 文件（训练集 60,000、测试集 10,000，28×28 灰度图），训练/测试按书写者不相交划分，README 写明来源、预处理与引用。数据以 Creative Commons Attribution-ShareAlike 3.0（CC BY-SA 3.0）提供。MNIST 不设数据集版本号，文件名字就是规范名称（`idx3`/`idx1` 是类型与维度标记，不是版本）。

本发布照此执行：

- **数据公开**：单字 mask、页面 context 裁片与标签可以公开；不包含产品 `dump/`、truth、V 帧或未裁剪的整页 assessment 原件。
- **固定文件命名**：`clean/` 使用 MNIST 式文件：`train-images-idx3-ubyte.gz`、`train-labels-idx1-ubyte.gz`、`test-images-idx3-ubyte.gz`、`test-labels-idx1-ubyte.gz`；另加 `external-images-idx3-ubyte.gz` / `external-labels-idx1-ubyte.gz`。不造版本号。
- **固定 split（按 unit）**：`train` = P 训练 21 单元（17,983）；`test` = P 留出 3 单元（3,786）；`external` = V 9 单元（6,615）；3 个派生/stress/低内容单元不进 clean。`P` 留出与 `V` 外部保持分开。
- **11 类**：标签 `0–10`，`10` = `X`；`class-order.txt` 为 `0 1 2 3 4 5 6 7 8 9 X`。`other`、`digit_fragment`、`excluded_nondigit` 不进 clean，保留在 `original/`；拍号规则保留，本次无命中。
- **画布**：产品一致的 **24×16** 灰度（高 24、宽 16），按产品口径做保长宽比 area-average letterbox + 5 抽头高斯模糊，再量化成 uint8；不为了像 MNIST 而改成 28×28。README 写明加载后做 L2 归一即可对齐产品 384 维特征。
- **原版、clean 与 dedup 同时发**：`original/` 是首轮完整候选池（35,598 候选、35,011 条首轮标签、587 条排除、原生分辨率 mask + 逐字灰度 `gray` + context、manifest/labels/exclusions）；`clean/` 是 11 类筛选后的自然训练视图（28,384 条，由 `gray/` 归一化）；`dedup/` 是从 `clean/` 派生的每张唯一归一化 16×24 灰度图一行视图（train 17,420 / test 3,771 / external 6,615，共 27,806）：同一图跨 set 时按 train → test → external 保留最小 `candidate_id`，test 只含 train 中没有的 P 留出图，无精确重复图跨 set。三者不重写 `original/`。
- **溯源随包**：`clean/examples.csv` 逐行映射到 `candidate_id`、unit、source、`mask_sha256`、`gray_sha256`；`clean/split.json` 固定 unit 列表与类别计数；`original/manifest.jsonl` 与 `labels.jsonl` 绑定 `manifest sha256 ad8e05e0…`。
- **协议与引用**：与 MNIST 相同，数据包采用 CC BY-SA 3.0；保留完整 LICENSE 文本；引用 AIAOMR contributors (2026) 并注明 IDX 布局源自 MNIST（LeCun, Cortes & Burges）。

与 MNIST 的必要差异：11 类含 `X`；24×16 而非 28×28；有 `external` 域外测试集；clean/dedup 的标签仍是首轮、未二审；`other`/数字残片未进主数组；灰度归一化后精确重复大幅减少（clean 中 P 留出与训练 P 仅 8/3,786 行、7 张唯一图重合，V 为 0%；train 内部重复 563 行），仍同时报实例级与 dedup 视图/去重级指标；clean 的 train 类别占比仍受 563 行重复影响（`1` 按行 18.2%、按唯一图约 18.6%）。

## 6. 已定与待定

1. 发布节奏：已定——首轮 `original/`、`clean/` 与 `dedup/` 一起发；训练快照仍待二审后再冻结。
2. split：已定——21 训练 P / 3 P 留出 / 9 V 外部 / 3 单列（`slur_tie_slide_stress`、`gallery_without_tab`、`P/piano/parade`）。
3. 负样本：已定——主任务 11 类 + 独立拒认器；`other` 不做第 12 类。
4. 待定：二审范围与签核人；训练错误率阈值。
5. 许可：已按 owner 指示与 MNIST 相同（CC BY-SA 3.0）；发布渠道为 GitHub Release `dataset-2026-12-31`。
6. 去重口径（已定）：发布 `clean/`（自然分布）与 `dedup/`（每张唯一归一化图一行；train/test 精确重复组按 train 优先保留，test 只含未见图）两个视图；实例级与去重级指标都报，不用 dedup 替换 clean。

## 参考文献

- Gebru, T., Morgenstern, J., Vecchione, B., Vaughan, J. W., Wallach, H., Daumé III, H., & Crawford, K. (2021). Datasheets for Datasets. *Communications of the ACM*, 64(12), 86–92. https://doi.org/10.1145/3458723
- Pushkarna, M., Zaldivar, A., & Kjartansson, O. (2022). Data Cards: Purposeful and Transparent Dataset Documentation for Responsible AI. *FAccT '22*, 1776–1826. https://doi.org/10.1145/3531146.3533231
- Kapoor, S., & Narayanan, A. (2023). Leakage and the reproducibility crisis in machine-learning-based science. *Patterns*, 4(9), 100804. https://doi.org/10.1016/j.patter.2023.100804
- Northcutt, C. G., Athalye, A., & Mueller, J. (2021). Pervasive Label Errors in Test Sets Destabilize Machine Learning Benchmarks. *NeurIPS 2021 Datasets and Benchmarks Track*. arXiv:2103.14749
- Northcutt, C. G., Jiang, L., & Chuang, I. L. (2021). Confident Learning: Estimating Uncertainty in Dataset Labels. *Journal of Artificial Intelligence Research*, 70, 1373–1411. arXiv:1911.00068
- Lee, K., Ippolito, D., Nystrom, A., Zhang, C., Eck, D., Callison-Burch, C., & Carlini, N. (2022). Deduplicating Training Data Makes Language Models Better. *ACL 2022*. arXiv:2107.06499
- Buda, M., Maki, A., & Mazurowski, M. A. (2018). A systematic study of the class imbalance problem in convolutional neural networks. *Neural Networks*, 106, 249–259. https://arxiv.org/abs/1710.05381
- Geifman, Y., & El-Yaniv, R. (2017). Selective Classification for Deep Neural Networks. *NeurIPS 2017*, 4878–4887.
