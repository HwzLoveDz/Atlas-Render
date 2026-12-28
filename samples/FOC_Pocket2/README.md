# FOC_Pocket2 · F + J5

此样板用于本地验证 Atlas Render 三档底面斜视。来源为 2026-12-28 保存、关闭后重新核验的 FOC_Pocket2 主板，含可掰尾板、底面 J6 4P、Y2、C37、C38、R24。顶面 J5 和顶面其他装配不在此单面样板内。

| 文件 | 来源和边界 |
|---|---|
| board.step | 根据主板 GKO 直线、圆弧和钻孔重建。标称厚度 1 mm，包含四个安装槽。按原坐标、焊盘及封装资料独立建模 50 个底面实装件。壳体、接触片、内部结构、器件高度与颜色为简化外观。 |
| fab.zip | 从同版制板包提取 GKO、GBL、GBS、GBP、GBO 及三份 DRL，保留原层文件。无内层、顶层或主工程，禁止用于投板。 |
| bom.csv、cpl.csv | 用重开网表和制板包元件表按位号匹配，仅含底面。51 行含 R7 空贴。坐标从 mil 转为毫米，保持原板顶视，渲染时翻面一次。 |
| parts.json | 三个示意短码，用于预览。实物批次可能不同。 |

先核对 J2 在上、J4 在右、黑色 J6 靠左、底边 W / V / U 丝印可读。用这套样板练习时，建议先看基础档，加入制板图后观察走线、丝印、开窗，再核对精细档位号和焊料。请勿据此判断电气正确性、插接干涉、回流焊或生产质量。

## 预览授权

FOC_Pocket2 板级设计、Logo、展示图、上述样板文件和据此制作的样图不随软件代码授权。当前仅供本私有仓库的获授权成员在本地复制、修改和渲染以验证程序。未经权利人另行许可不公开分发、不用于制造。正式公开前须另行确认硬件、标识及图像许可，或从分发包移除相应内容。

Private evaluation only. The software license excludes this hardware fixture, the logo and FOC_Pocket2 imagery. Authorized private reviewers may copy, modify and render the sample locally for testing. No public redistribution or manufacturing permission is granted.
