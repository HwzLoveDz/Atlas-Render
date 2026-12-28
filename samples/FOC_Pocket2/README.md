# FOC_Pocket2 · 可拆卸尾板 / Breakaway tab

这份样板使用嘉立创 EDA 专业版导出的双面装配 STEP。基础模式可以查看两面并调整机位。随附的 Gerber、BOM 和 CPL 仅包含底面所需的数据，增强和精细模式请选底面。

The STEP includes components on both faces. Use Basic to view either side. The supplied fabrication and placement data cover the bottom only, so choose Bottom for Enhanced and Fine. [Run the sample](../../README.en.md)

| 文件 | 来源和边界 |
|---|---|
| board.step | 原生 STEP，保持完整装配。含顶面 J5 和底面 J6，底面 R7 在源中有实体。以 BOM 选择装配，源文件不改写。 |
| fab.zip | 从同版制板包提取 GKO、GBL、GBS、GBP、GBO 及三份 DRL，保留原层文件。无内层、顶层或主工程，禁止用于投板。 |
| bom.csv、cpl.csv | 按位号匹配网表与制板包中的元件表，仅含底面。51 行含 R7 空贴。坐标从 mil 转为毫米，保持原板顶视，渲染时翻面一次。 |
| parts.json | 三个示意短码，用于预览。实物批次可能不同。 |

使用默认底面机位时，先核对 J2 在上、J4 在右、黑色 J6 靠左、底边 W / V / U 丝印可读。用这套样板练习时，建议先看基础档，加入制板图后观察走线、丝印、开窗，再核对精细档位号和焊料。请勿据此判断电气正确性、插接干涉、回流焊或生产质量。

<details>
<summary>样板来源与核对记录 · Source</summary>

装配 STEP 和制板包导出于 2026-12-29。飞针表中的 85 条元件记录、307 条引脚记录与该版主板归档一致。底面贴装表含 50 个实装位和 1 个空贴位。原始 STEP 保留 R7，首页三条底面命令均按 BOM 隐藏它。

The source STEP retains R7. The example commands hide it using the BOM, leaving 50 fitted components on the bottom.

</details>

## 样板范围

FOC_Pocket2 的样板文件用于运行、修改和复现渲染示例。软件 GPL 许可不覆盖硬件设计、个人 Logo 和展示图片。此处仅包含渲染所需的部分制板数据，不能直接投板。

The fixture supports local experimentation and reproduction of the example renders. The hardware, personal logo and images are separate from the software license. This is an incomplete fabrication set.
