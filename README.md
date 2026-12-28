# Atlas Render　·　0.2.0

**中文** · [English](README.en.md)

从一份装配 STEP 开始，用 Blender Cycles 拍一张 PCB 产品图。加上同版制板和贴装资料，就能把铜纹、丝印、焊盘和器件细节逐步还原。渲染在本机完成，灯光、相机和材质都能在 Blender 里继续调整。

[一分钟上手 · 无声图解视频](docs/quickstart.mp4) · [拍摄设置与输入](docs/STEP-MODES.md) · [测试方法](docs/TESTING.md)

| 顶面 · 原生装配 | 底面 · 制板与贴装数据 |
|---|---|
| ![顶面](docs/images/pocket2/top.png) | ![底面](docs/images/pocket2/fine.png) |

## 第一次使用 · Windows x64

下载并**完整解压**仓库。准备 64 位 [Python 3.11](https://www.python.org/downloads/release/python-3119/)，保留安装器的 Tcl/Tk 组件，建议使用本地短路径并预留 3 GiB 以上。无需安装 Blender，也无需连接 EDA。

1. 双击 **Start.cmd**。默认载入带可掰尾板的 **FOC_Pocket2 · F + J5**。启动页先显示样图，点击 **开始渲染** 才会在本机计算。
2. 首次运行自动安装约 399 MiB 依赖。保留窗口，进度条和剩余时间为估计值。网络安装失败会自动重试一次，也可改用[离线安装](docs/TESTING.md)。
3. 点击 **结果目录**，用 `actual.png` 看图，用 `scene.blend` 调整场景。`share.zip` 只含清理过文本元数据的成图。板上图案、丝印和顶标仍然可见。
4. 换成自己的板时点 **使用自己的板**，选择合适档位和文件。先点 **仅检查** 核对资料，再选预览或正式图。底面数据按顶视坐标提供，不要预镜像。

样板直接使用立创专业版的原生装配 STEP，含可掰尾板。三档共用同一台 82 mm 相机。原件保留 R7，渲染时按 BOM 空贴。查看[样板来源与限制](samples/FOC_Pocket2/README.md)。

### 选择板面和机位

启动页可以直接填方位角和仰角。留空沿用原来的底面斜视机位，切换到顶面也可复用这一机位。只改一个角度时，另一个默认取方位 0°、仰角 60°。自定义机位按器件边界取景。方位允许 −360° 到 360°，仰角允许 10° 到 90°。

随附样板只带底层制板与贴装数据。看顶面请选基础档。自己的板可以用顶面三档，增强档需 GTL、GTS、GTP、GTO、GKO 和公制钻孔，精细档再加对应 BOM 和顶视坐标 CPL。

```powershell
.\atlas.cmd step samples/FOC_Pocket2/board.step --side top --azimuth -25 --elevation 55 --dnp-bom samples/FOC_Pocket2/bom.csv
```

## 手里有哪些文件，就从哪一档开始

同一块带可掰尾板的 **FOC_Pocket2**，同一底面斜视机位和灯光。点击图片可放大，先看尾板上的丝印和板面走线，再看芯片顶标与焊脚。

| 基础 · Basic | 增强 · Enhanced | 精细 · Fine |
|:---:|:---:|:---:|
| [![FOC_Pocket2 · basic](docs/images/pocket2/basic.png)](docs/images/pocket2/basic.png) | [![FOC_Pocket2 · enhanced](docs/images/pocket2/enhanced.png)](docs/images/pocket2/enhanced.png) | [![FOC_Pocket2 · fine](docs/images/pocket2/fine.png)](docs/images/pocket2/fine.png) |
| 装配 STEP | 基础 + Gerber ZIP（含钻孔） | 增强 + BOM、CPL，可选顶标 JSON |
| 看板形、插座朝向和器件外形 | 按底层制板数据还原铜纹、阻焊开窗和丝印 | 核对位号与空贴状态，细分封装材质和焊锡外观 |

### 简化模型与原生装配对照

| RC1 · 简化外形 | 0.2 · 立创原生装配 |
|---|---|
| ![简化版](docs/images/pocket2/previous.png) | ![原生版](docs/images/pocket2/fine.png) |

重点看左侧 J6 插口下方的丝印、上方 J2 的引脚和左侧电源模块。原生模型保留库里的开口和固定结构。焊点及顶标为示意。两图均为精细预览，观察方向一致，按装配边界自动取景。

基础与增强档可选填 BOM 来隐藏明确标为空贴的器件。省略 --dnp-bom 时保留 STEP 原装配。精细档直接读 --bom，核对 CPL 后执行。板面按几何分配阻焊，孔壁与铣边保留基材颜色。

### 命令行复现三档

在项目根目录打开 PowerShell。安装与检查执行一次，再任选一条出图命令。示例使用同一版资料，顶标文件可省略。第三条使用正式档。

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
$p = ".\samples\FOC_Pocket2"
.\atlas.cmd step "$p\board.step" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --dnp-bom "$p\bom.csv"
.\atlas.cmd step "$p\board.step" --gerber "$p\fab.zip" --bom "$p\bom.csv" --cpl "$p\cpl.csv" --parts "$p\parts.json" --quality final
```

加 `--check` 只核对资料，`--out renders/my-shot` 指定不存在的目录。也可用 `--palette black` 切换阻焊。支持中英文表头 CSV 或单工作表 XLSX。[字段和坐标约定](docs/STEP-MODES.md) · [英文模板](samples/templates)

## 自动曝光和高光保护

以下为 **12 月 7 日旧版样板** 的历史 A/B 实验，与上方 F + J5 新样板分开记录。

**左边是优化前，右边是优化后。** 最明显的是上排 J2，白壳的折面和引脚边缘重新可见。下排 J6 的黑壳也更深，靠近插口的小三角变暗了。这里展示的是 DeepSeek 精细档的原尺寸局部。

[![FOC_Pocket2 · j2-j6](docs/images/pocket2/j2-j6.png)](docs/images/pocket2/j2-j6.png)

`step`、`demo` 和 `render` 默认使用 `--exposure balanced`。Cycles 先低采样测光，再调整曝光，用合成节点平滑压缩亮部。白色连接器较多时可试 `--exposure detail`，想略微提亮暗部可加 `--ev-bias 0.1`（范围 ±0.5 EV，保护上限优先）。用 `--exposure off` 可关闭两项处理，此时偏移须为零。

### 两个模型的整板对照

每一对都沿用上一轮的 Atlas 场景，固定几何、材质、82 mm 相机和灯光。千问 3 4B 与 DeepSeek R1 Distill Qwen 7B 分别依据上一轮画面统计选择保护档位和曝光偏移，再用 Blender Cycles 重渲染，输出 2880 × 2160，最多 56 采样。下面两张是静态对比图，每张上排为千问，下排为 DeepSeek。

| 增强模式 · 优化前 → 优化后 | 精细模式 · 优化前 → 优化后 |
|:---:|:---:|
| [![FOC_Pocket2 · exposure-enhanced](docs/images/pocket2/exposure-enhanced.png)](docs/images/pocket2/exposure-enhanced.png) | [![FOC_Pocket2 · exposure-fine](docs/images/pocket2/exposure-fine.png)](docs/images/pocket2/exposure-fine.png) |

| 全图近白像素占比 | 增强模式 | 精细模式 |
|---|---:|---:|
| 千问 3 4B | 0.018744% → 0.000225% | 1.058385% → 0.002668% |
| DeepSeek R1 Distill Qwen 7B | 0.002910% → 0.000016% | 7.768068% → 0.001865% |

按 8 位输出图中 RGB 三通道均 ≥ 245 统计，白色塑料和丝印也计入。这个数值只描述这四组画面中的亮部面积，判断细节还要看局部图。旧版实验仅附静态图。

## 没有 STEP 时，先试内置样板

通过 Gerber、钻孔和贴片坐标也可以生成可重开的 Blender 场景，拍整板或按位号检查局部。

![ARC 36 正面，深绿色阻焊、沉金开窗和六位连接器](docs/images/arc36.png)

| J1 插口 | U1 与周围的 0402 器件 |
|:---:|:---:|
| [![J1 特写](docs/images/socket.png)](docs/images/socket.png) | [![U1 特写](docs/images/controller.png)](docs/images/controller.png) |

这里的三张图由同一份 [ARC 36 样板](atlas_render/examples/arc36) 直接渲染，宽 1200 px，采样上限 10。ARC 36 是原创的 36 × 25.2 mm 双面摄影样板，走线用于观察光影，不能拿去投产。

### 运行 ARC 36

V0.2.0 面向 **Windows x64 和 64 位 CPython 3.11**。解压到一个本地短路径，双击 **Demo.cmd**。首次运行会安装依赖，然后输出正面斜视、俯视和 J1 特写。根据终端提示打开结果目录里的 `index.html`，无需网页服务。

也可以使用 PowerShell 一次看完正、反面和裸板。

```powershell
.\Install.cmd
.\atlas.cmd doctor
.\atlas.cmd demo --side all --out renders/first
```

不含 STEP 的安装约需下载 355 MiB 的依赖。项目会建立 `.atlas/geo` 和 `.atlas/studio` 两个虚拟环境，分别运行几何处理与 Blender Cycles。无需另装 Blender，无需登录 EDA，无需全局安装技能。渲染和看图都在本地完成。另有[离线安装和自测说明](docs/TESTING.md)。

- 需要 STEP 时运行 `.\Install.cmd --step`，再运行 `.\atlas.cmd doctor --step`。
- 显卡正在忙时可加 `--device CPU --threads 4`。默认 `AUTO` 会尝试使用可用的计算设备。
- 目录名可以有中文和空格。每次选择一个**新输出目录**，已有结果不会被覆盖。

## 使用自己的 Gerber 与贴片坐标

先复制可编辑样板，确认路径和命令都能跑通。用自己的制板文件时按[输入说明](docs/INPUTS.md)替换数据，把板面、原点、装配状态和位号与这一版工程核对好。

```powershell
.\atlas.cmd example --out renders/my-board
.\atlas.cmd prepare renders/my-board/top.json --out renders/check
.\atlas.cmd render renders/my-board/top.json --out renders/review --views hero flat '@J1' '@U1'
.\atlas.cmd render renders/my-board/top.json --out renders/print --quality final --views hero flat '@J1'
.\atlas.cmd verify renders/print --job renders/my-board/top.json --standard
.\atlas.cmd gallery renders/review renders/print --out renders/contact.html
```

| 想检查什么 | 做法 |
|---|---|
| 器件位置和焊盘 | 从 `flat` 正交图开始。底面单独建任务，坐标系和角度约定分别指定。 |
| 空贴与预上锡 | 分别设置 `dnp`、`tinned_only`。实装位、空贴位和仅上锡位互斥。 |
| 连接器或芯片 | 用 `'@J1'`、`'@U1'` 等真实位号。需要更准确的外形时使用已核对的分件模型。 |
| 不同阻焊颜色 | 用 `--palette black` 等参数单独出图。配色预览不会改输入任务。 |
| 只要可编辑场景 | 用 `--scene-only` 保存并重新打开场景，跳过 PNG。 |
| 自动化流程 | 用 `--strict` 将警告视为失败。可选的 [Atlas Render 项目技能](skills/atlas-render/SKILL.md) 随仓库提供。 |

## 核验 demo 和 render 的输出

`index.html` 支持切换视图、查看原尺寸和中英文切换。分享本地画册时保留目录结构，单独复制 HTML 不含图片。每次成功渲染同时生成以下内容。

| 文件 | 用途 |
|---|---|
| `images/*.png` | 4∶3 PNG。预览默认 1120 × 840，采样上限 8。正式档默认 2880 × 2160，采样上限 48。 |
| `images/board.blend` | 可编辑的场景、相机和灯光。出图使用的是保存后重新打开的场景。 |
| `geometry/board.json` 与 `board.npz` | 几何、位号、模型依据、制板数据摘要和焊盘覆盖检查。 |
| `images/render.json` 与 `run.json` | 成像参数、实际计算设备、检查结果和文件哈希。 |
| `build.log` | 本地诊断日志，可能含本机路径。 |

`verify` 会重新读取输入，核对 CAM 开窗与三角网格、图像、场景和检查记录。样板可直接用 `.\atlas.cmd verify renders/first/top`。自定义任务须同时提供原始 `--job` 和用过的 `--look`。哈希用来发现内容变化，不能证明源数据本身正确。

V0.2.0 每个场景生成一个板面，支持常见被动件、QFN、晶体、电感与局部 STEP、二进制 STL 或 NPZ 模型。近似材质、锡量和模型不替代实物、原厂尺寸及生产检查。只处理可信输入。

## 版本与授权

代码和 ARC 36 采用 [GPL-3.0-only](LICENSE)。另见[演示样板范围](samples/FOC_Pocket2/README.md)与[依赖说明](THIRD_PARTY.md)。
