# Atlas Render

**中文** · [English](README.en.md)　|　Windows x64 · Python 3.11 · 0.3.0.dev0 开发版

从嘉立创 EDA 专业版导出 PCB 装配 STEP（KiCad、Altium Designer 等其他 EDA 也可以），就能在本机生成产品图和可编辑的 Blender 场景。提供同版 Gerber 和贴装资料，还能呈现走线、丝印和焊点。

<p align="center">
<a href="docs/images/showcase/knob.png"><img src="docs/images/showcase/knob.jpg" width="22%" alt="力反馈旋钮"></a><a href="docs/images/showcase/assembly.png"><img src="docs/images/showcase/assembly.jpg" width="22%" alt="底部装配"></a><a href="docs/images/showcase/bottom.png"><img src="docs/images/showcase/bottom.jpg" width="27%" alt="PCB 底面"></a><a href="docs/images/showcase/top.png"><img src="docs/images/showcase/top.jpg" width="27%" alt="PCB 顶面"></a>
</p>

<p align="center"><sub>FOC_Pocket2 设计展示 · 旋钮、底部装配、PCB 底面和顶面。点击查看原图。</sub></p>

[一分钟上手视频（无声）](docs/quickstart.mp4) · [只有 Gerber，没有 STEP？](docs/gerber.zh.md) · [离线安装](docs/TESTING.md)

## 先渲染一张样板图

1. 在 GitHub 选择 **Code → Download ZIP**，完整解压到本地短路径。安装 64 位 [Python 3.11](https://www.python.org/downloads/release/python-3119/)，保留 Tcl/Tk 组件。预留至少 3 GiB 安装空间，另留出图空间。
2. 双击 **Start.cmd**，保留「精细」「自动选面」和「自动分辨率」，点击 **开始渲染**。首次运行会下载约 399 MiB 的依赖。想先快速看构图，可选「预览 1120」。
3. 完成后点 **结果目录**。打开 `actual.png` 看底面成图，左侧是黑色 J6 插座，右侧是白色 J4。放大中间的 U3，可以看到自动生成的 `CLG` 顶标。要调整灯光、材质或相机，可在 Blender 中打开 `scene.blend`。

出图无需另装 Blender、登录 EDA 或下载大模型。`share.zip` 只包含去除文本元数据的成图，分享前仍需检查板上的标识和丝印。

## 三种模式有什么区别？

三张图取自同一份装配 STEP，底面机位和灯光相同。先看尾板的丝印，再放大精细图里的 J2 引脚、Y2 金属盖和 R7 的两个空焊盘。首屏展示的是设计过程中的作品，下方三张图可以用随附文件重渲。

| 基础 | 增强 | 精细 |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine-2880.png) |
| 装配 STEP | 再加 Gerber ZIP（含钻孔） | 再加 BOM、CPL，可选器件外观 JSON |
| 看板形、插座方向和器件外形 | 还原铜纹、阻焊开窗和丝印 | 核对装配，按引脚、钢网和露铜范围生成立体焊点 |

[查看精细模式原图 · 2880 × 2160](docs/images/pocket2/fine-2880.png)　·　[设置器件外观](docs/STEP-MODES.md#器件外观)

精细模式按钢网开口和露铜位置匹配引脚，生成端头包覆和弧形焊点。原始网格保留在 Blender 的隐藏集合里。只给四份工程文件也能自动处理器件外观。`--parts` 可选，用来指定已知的顶标、材质和尺寸。

## 换成自己的 PCB

点 **使用自己的板**，载入同一版文件。点 **仅检查** 核对位号和图层，再点 **开始渲染**。装配 STEP 需要保留独立的板体和器件。嘉立创 EDA 专业版与 KiCad 10 的样板已跑通三种模式，Altium Designer 样板已验证基础和增强模式。[各家 EDA 的导出要求和样例](docs/STEP-MODES.md#当前支持的输入)

- **器件外观**　加入 BOM 后，程序会区分连接器外壳与引脚、按键、LED 和电感，并把可识别的顶标印在器件本体。先读取全部有效缓存，每次再联网补查最多 20 个不同的立创编号。匹配后可查商品图和 TI 顶标。工程文件留在本机，离线可选「仅用本地」。[顶标来源与限制](docs/STEP-MODES.md#器件外观)
- **空贴**　BOM 标记为 DNP 的器件会隐藏。精细模式还会逐项核对贴片坐标表（CPL）。
- **板面**　随附样板仅包含底面的制板和贴装数据。查看顶面请选择基础模式。自己的板可指定顶面或底面，坐标均按顶视提供，无需镜像。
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

`--check` 只检查输入，不查询网络。`--offline` 关闭本次物料查询，`--appearance source` 关闭自动外观增强。显卡忙时可用 `--device CPU --quality proof`。`--out` 需指定新目录，省略时自动在 `renders` 下创建。

## 配合 AI 使用

让支持 Skill 的助手读取 [Atlas Render Skill](skills/atlas-render/SKILL.md)，给它工程文件所在的目录即可。

> 帮我把这个目录里的 PCB 渲染出来。

渲染结果适合检查外观。焊锡、颜色和顶标是模拟效果，不能据此判断电气性能或装配公差。

[Gerber 教程与 ARC 36 样板](docs/gerber.zh.md) · [简化模型与原生 STEP](docs/model-comparison.md) · [测试与排障](docs/TESTING.md)

## 许可

代码和 ARC 36 采用 [GPL-3.0-only](LICENSE)。另见[样板使用范围](samples/FOC_Pocket2/README.md)和[第三方依赖](THIRD_PARTY.md)。
