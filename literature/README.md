# 文献清单

本地阅读用 PDF 放 `literature/papers/`（`.gitignore` 忽略，不入库）。论文条目按主题记录；下载链接以出版社/DOI 为准。

## 印刷数字：SVM/经典方法 vs CNN

| 优先级 | 论文 | 场景 | 下载/出处 |
|---|---|---|---|
| 1 | 顾允迪、徐望明、何钦：字轮式仪表智能图像抄表系统的设计，《液晶与显示》2023, 38(7):985–996 | 字轮仪表数字；SVM/HOG+SVM/LeNet-5/VGG16/轻量 CNN | DOI: 10.37188/CJLCD.2022-0275；本地 `papers/meter_cn2023.pdf` |
| 2 | Haseeb 等：Automated Detection and Recognition of Seven-Segment Digits from Electric Meters Utilizing Digital Image Processing and Machine Learning，《VFAST Trans. Software Engineering》2024, 12(4):87–98 | 七段电表数字；KNN/DT/SVM/RF/CNN | DOI: 10.21015/vtse.v12i4.1923；本地 `papers/haseeb2024.pdf` |
| 3 | Kadir 等：Comparison of Convolutional Neural Network and Bag of Features for Multi-font Digit Recognition，《IJEECS》2019, 15(3):1322–1328 | Chars74K 多字体数字；CNN vs BoF+SURF+SVM | DOI: 10.11591/ijeecs.v15.i3.pp1322-1328；本地 `papers/kadir2019.pdf` |
| 4 | Chen & Huang：Digit Recognition Using Composite Features With Decision Tree Strategy，《IJIMAI》2023, 8(2):98–107 | E13B MICR 印刷数字；DT/MLP/AlexNet/CNN-SVM | DOI: 10.9781/ijimai.2022.12.001 |
| 5 | Derdour & Mouss：Digit recognition using multiple classifiers，ISPS 2015, pp. 1–6 | 多字体/多字号印刷数字；9 个经典分类器 | DOI: 10.1109/ISPS.2015.7244996 |

## 背景/相关

- Cecilia 等：Layout-Inclusive OMR（2026，arXiv:2611.27465）——版面包容 OMR 文献；本地 `papers/cecilia_2026_layout_inclusive_omr_2611.27465.pdf`（第三方 PDF 只作本地阅读，不入库）。
- Uchida, Ide, Iwana, Zhu：A Further Step to Perfect Accuracy by Training CNN with Larger Data，ICFHR 2016, pp. 405–410（DOI: 10.1109/ICFHR.2016.0082）。
- Wicht & Hennebert：Mixed handwritten and printed digit recognition in Sudoku with Convolutional Deep Belief Network，ICDAR 2015, pp. 861–865（DOI: 10.1109/ICDAR.2015.7333884）。
- Jabde 等：A systematic review of multilingual numeral recognition systems，Artificial Intelligence Review 2025, 58:106（DOI: 10.1007/s10462-025-11105-0）。
- Magre & Brown：Typography-MNIST (TMNIST)，arXiv:2202.08112（公开多字体数字数据集）。

## 避坑

- MNIST 是手写数字，不等于印刷数字。
- “Composite Method for Printed Written Number Identification”（2025）实际使用 MNIST + 手写 Kaggle 数据；“Unleashing Precision”（2025）是阿拉伯语手写数字。
