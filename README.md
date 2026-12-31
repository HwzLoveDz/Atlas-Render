# Atlas Render

**中文** · [English](README.en.md) · Windows x64 · 0.3.0

**从装配 STEP 到 PCB 产品图，无需另装 Blender，也不用下载 AI 模型。**

从嘉立创 EDA 专业版、KiCad、Altium Designer 等工具导出装配 STEP，就能在本机生成产品图和可编辑的 Blender 场景。补齐同版 Gerber 和贴装资料，还能看到走线、丝印和焊点。

<p align="center">
<a href="docs/images/showcase/knob.png"><img src="docs/images/showcase/knob.jpg" width="22%" alt="力反馈旋钮"></a><a href="docs/images/showcase/assembly.png"><img src="docs/images/showcase/assembly.jpg" width="22%" alt="底部装配"></a><a href="docs/images/showcase/bottom.png"><img src="docs/images/showcase/bottom.jpg" width="27%" alt="PCB 底面"></a><a href="docs/images/showcase/top.png"><img src="docs/images/showcase/top.jpg" width="27%" alt="PCB 顶面"></a>
</p>

<p align="center"><sub>FOC_Pocket2 · 旋钮、底部装配、PCB 底面与正面</sub></p>

**[免安装体验](https://hwzlovedz.github.io/Atlas-Render/workflow.html)** · [正反面画册](#在浏览器里看正反面和特写) · [AI 工作流](#配合-ai-使用) · [上手视频](docs/quickstart.mp4)

## 先渲染一张样板图

1. 在 GitHub 选择 **Code → Download ZIP**，完整解压到本地短路径。只想看效果，双击 **Demo.cmd** 就能离线浏览 FOC_Pocket2 画册，无需 Python。
2. 安装 64 位 [Python 3.11](https://www.python.org/downloads/release/python-3119/)，保留 Tcl/Tk 组件。双击 **Start.cmd**，在「外观」里确认资料来源，再点 **开始渲染**。
   - 默认选「联网查询」。程序先用缓存，再按需查询立创商城商品图和 TI 原厂顶标。画册里的「核对器件资料」可按匹配的料号打开原厂资料（如有），或到 DigiKey、Mouser 继续比对。
   - 选「仅用本地」可关闭器件联网查询。画册会在图上方提示部分器件丝印或顶标为示意，点「如何查询」可查看切换方法。
3. 点 **看画册** 放大 J2 引脚。**结果目录** 里有 `actual.png` 和 `scene.blend`，手动编辑场景才需要另装 Blender。

首次渲染会自动下载约 399 MiB 依赖。安装至少预留 3 GiB，另留出图空间。

[离线安装](docs/TESTING.md) · [只有 Gerber，没有 STEP？](docs/gerber.zh.md)

## 三种模式有什么区别？

这三张底面图用的是同一份 STEP、同一机位和灯光，都能用随附样板重渲。先看可掰尾板上的丝印，再看 J2 引脚下的焊锡。

| 基础 | 增强 | 精细 |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine-2880.png) |
| 装配 STEP | 再加 Gerber ZIP（含钻孔） | 再加 BOM 和贴片坐标表（CPL） |
| 看板形、插座方向和器件外形 | 还原铜纹、阻焊开窗和丝印 | 核对实装位号，模拟立体焊点 |

[查看精细模式原图 · 2880 × 2160](docs/images/pocket2/fine-2880.png)　·　[设置器件外观](docs/STEP-MODES.md#器件外观)

精细模式根据引脚、钢网开口和露铜范围生成焊点，自动处理器件外观。原始网格保留在 Blender 的隐藏集合里。已知顶标、材质或尺寸时，可以用 `--parts` 指定。

在成图画册中点 **查看焊点与过孔**，可按位置放大固定脚、通孔和盘中孔。没有 BOM 和 CPL 时，可在 **精细选项** 中开启辅助重建，仅预览 STEP 中可见的器件。实装和空贴仍需装配表确认。[焊点观察、工艺设置与测试板](docs/SOLDER.md)

## 在浏览器里看正反面和特写

双击 **Demo.cmd** 先看底面，按 **→** 切到正面。点 **查看焊点与过孔** 可逐个查看焊点和盘中孔，按 **Esc** 返回。

[![FOC_Pocket2 正面精渲画册，21 个实装位号，R3 空贴，150 个模拟焊点](docs/images/gallery.png)](docs/images/pocket2/top-fine-2880.png)

**查看 2880 × 2160 原图**　[底面 · J2 与 U3](docs/images/pocket2/fine-2880.png)　·　[正面 · STM32G473](docs/images/pocket2/top-fine-2880.png)

这张正面精渲仅用本地资料，部分器件丝印或顶标为示意。正面精渲还需要同版正面制板和贴装资料。随附样板的制板和贴装资料仅覆盖底面，可重渲底面三种模式和正面基础模式。

自己渲染后，打开结果目录里的 `index.html` 查看本次成图、场景和记录。移动画册时保留整个目录。只分享图片可以用 `share.zip`，其中的 PNG 已去除文本元数据，板上的可见标识仍会保留。

## 配合 AI 使用

让能读取本地文件并执行命令的助手先读 [Atlas Render Skill](skills/atlas-render/SKILL.md)，再把工程目录交给它。

> 用 Atlas Render 渲染这个目录里的 PCB，先核对文件，再给我看底面。

以 FOC_Pocket2 为例，助手找到装配 STEP、Gerber、BOM 和贴片坐标表（CPL）后，就能选用精细模式，先用 `--check` 核对底面的 50 个实装位号，再调用 Atlas Render 出图。

[![FOC_Pocket2 的 J2 引脚特写，左侧为增强模式，右侧为精细模式](docs/images/workflow.png)](https://hwzlovedz.github.io/Atlas-Render/workflow.html)

**[打开交互示例](https://hwzlovedz.github.io/Atlas-Render/workflow.html)**，选「J2 引脚」拖动分界线，看焊锡如何包住引脚。切换到「U3 顶标」和「R7 空贴」，可以核对 `CLG` 字样和两个裸焊盘。离线可打开 `docs/workflow.html`。演示页只切换成图，不会运行命令。

## 换成自己的 PCB

点 **使用自己的板**，载入同一版文件。点 **仅检查** 核对位号和图层，再点 **开始渲染**。装配 STEP 需要保留独立的板体和器件。嘉立创 EDA 专业版与 KiCad 10 的样板已跑通三种模式，Altium Designer 样板已验证基础和增强模式。[各家 EDA 的导出要求和样例](docs/STEP-MODES.md#当前支持的输入)

- **器件外观**　加入 BOM 后，程序可区分连接器外壳与引脚、按键、LED 和电感，并把识别出的顶标印在器件本体。每次最多补查 20 个不同的立创编号，工程文件留在本机。使用联网助手时，还可按完整订货号和封装比对原厂手册与国内外分销商的实物图。[顶标来源与限制](docs/STEP-MODES.md#器件外观)
- **空贴**　BOM 标记为 DNP 的器件会隐藏。精细模式还会逐项核对贴片坐标表（CPL）。
- **板面**　可指定顶面或底面，两个面的坐标都按顶视提供，无需镜像。
- **分辨率**　自动优先使用兼容独显。精细模式在显存充足时输出 5760 × 4320，其他 GPU 配置默认 2880 × 2160，CPU 默认 1120 × 840。可手动选择分辨率。
- **机位**　角度留空时会为突出的插座留出画面空间。只填方位角时，仰角默认为 60°。只填仰角时，方位角默认为 0°。
- **高光**　白色插座太亮、边缘看不清时，把「高光」从「平衡」切到「强保护」。[查看曝光对比](docs/benchmark.md)

[文件要求与摄影设置](docs/STEP-MODES.md) · [表格模板](samples/templates) · [样板说明](samples/FOC_Pocket2/README.md)

## 在 PowerShell 中渲染

在项目根目录执行安装和环境检查，再选择一条 `step` 命令。三条命令依次对应基础、增强和精细模式。样板的 BOM 将 R7 标为空贴，所以三张图都隐藏了 R7。

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
$p = ".\samples\FOC_Pocket2"
.\atlas.cmd step "$p\board.step" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --quality final
```

用基础模式查看[随附样板的顶面](docs/images/pocket2/top.png)，运行下面这条命令。

```powershell
.\atlas.cmd step samples/FOC_Pocket2/board.step --side top --azimuth -25 --elevation 55 --dnp-bom samples/FOC_Pocket2/bom.csv
```

`--check` 只检查输入，不联网。默认的 `--appearance auto` 对应「联网查询」，`--offline` 对应「仅用本地」，`--appearance source` 对应「仅按原资料」。显卡忙时可用 `--device CPU --quality proof`。`--out` 需指定新目录，省略时自动在 `renders` 下创建。

渲染图用于检查外观。焊锡、颜色和顶标为模拟效果，电气性能与装配公差需另行验证。

[Gerber 教程](docs/gerber.zh.md) · [简化模型与原生 STEP](docs/model-comparison.md) · [测试与排障](docs/TESTING.md)

## 许可

代码和 ARC 36 采用 [GPL-3.0-only](LICENSE)。另见[样板使用范围](samples/FOC_Pocket2/README.md)和[第三方依赖](THIRD_PARTY.md)。
