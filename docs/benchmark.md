# 曝光和高光保护对比 · Exposure and highlight protection

[中文首页](../README.md) · [English](../README.en.md)

白色插座的边缘有时会亮成一片。上排放大了 J2 的外壳和金属引脚，下排是黑色的 J6。对比左、右两列，观察白壳折面重新显现时，黑壳上的三角标记是否仍然清晰。

Both columns use Atlas Render. Compare the white housing on J2 (top) and the triangle on J6 (bottom) before (left) and after (right) exposure adjustment. These crops come from the DeepSeek fine-mode run.

![J2 与 J6 局部对照，左为原曝光，右为调整后](images/pocket2/j2-j6.png)

## 实验条件 · Method

实验使用较早的 FOC_Pocket2 样板。每组固定几何、材质、82 mm 相机和灯光。千问 3 4B 与 DeepSeek R1 Distill Qwen 7B 各自根据初始成图的亮度统计选择保护档位和曝光偏移，再由 Cycles 渲染。输出为 2880 × 2160，采样上限 56。下图上排是千问，下排是 DeepSeek。这里只保留对比图，当前下载包中的样板版本不同。

The upper row uses settings chosen by Qwen 3 4B and the lower row by DeepSeek R1 Distill Qwen 7B. Each selected a highlight preset and exposure bias from the initial image statistics. Within each pair, geometry, materials, lighting and the 82 mm camera stayed fixed. Cycles rendered at 2880 × 2160 with a 56-sample cap. These static examples use an earlier board revision. Neither language model is required to render a board.

| 增强模式 · 优化前 → 优化后 | 精细模式 · 优化前 → 优化后 |
|:---:|:---:|
| [![FOC_Pocket2 · exposure-enhanced](images/pocket2/exposure-enhanced.png)](images/pocket2/exposure-enhanced.png) | [![FOC_Pocket2 · exposure-fine](images/pocket2/exposure-fine.png)](images/pocket2/exposure-fine.png) |

| 全图近白像素占比 | 增强模式 | 精细模式 |
|---|---:|---:|
| 千问 3 4B | 0.018744% → 0.000225% | 1.058385% → 0.002668% |
| DeepSeek R1 Distill Qwen 7B | 0.002910% → 0.000016% | 7.768068% → 0.001865% |

按 8 位输出图中 RGB 三通道均 ≥ 245 统计，白色塑料和丝印也计入。这个数值只描述这四组画面中的亮部面积，判断细节还要看局部图。旧版实验仅附静态图。


The table reports the fraction of pixels with all three 8-bit RGB channels at or above 245. This includes white silkscreen and plastic. Inspect the crops to judge detail.
