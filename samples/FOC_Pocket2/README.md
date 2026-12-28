# FOC_Pocket2 · F + J5

2026-12-29 从立创专业版主板直接导出装配 STEP 与制板包。飞针表的 85 条元件记录和 307 条引脚记录与 F + J5 定版归档一致。STEP 含双面器件，画面固定为底面斜视。

| 文件 | 来源和边界 |
|---|---|
| board.step | 原生 STEP，保持完整装配。含顶面 J5 和底面 J6，底面 R7 在源中有实体。以 BOM 选择装配，源文件不改写。 |
| fab.zip | 从同版制板包提取 GKO、GBL、GBS、GBP、GBO 及三份 DRL，保留原层文件。无内层、顶层或主工程，禁止用于投板。 |
| bom.csv、cpl.csv | 用重开网表和制板包元件表按位号匹配，仅含底面。51 行含 R7 空贴。坐标从 mil 转为毫米，保持原板顶视，渲染时翻面一次。 |
| parts.json | 三个示意短码，用于预览。实物批次可能不同。 |

先核对 J2 在上、J4 在右、黑色 J6 靠左、底边 W / V / U 丝印可读。用这套样板练习时，建议先看基础档，加入制板图后观察走线、丝印、开窗，再核对精细档位号和焊料。请勿据此判断电气正确性、插接干涉、回流焊或生产质量。

## 预览授权

FOC_Pocket2 板级设计、Logo、展示图、上述样板文件和据此制作的样图不随软件代码授权。当前仅供本私有仓库的获授权成员在本地复制、修改和渲染以验证程序。未经权利人另行许可不公开分发、不用于制造。正式公开前须另行确认硬件、标识及图像许可，或从分发包移除相应内容。

Private evaluation only. The software license excludes this hardware fixture, the logo and FOC_Pocket2 imagery. Authorized private reviewers may copy, modify and render the sample locally for testing. No public redistribution or manufacturing permission is granted.

原生 STEP 含第三方器件库模型。软件许可不授予这些模型的再分发权。公开前单独核对或替换模型。
