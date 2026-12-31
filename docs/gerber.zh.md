# 用 Gerber 和贴片坐标渲染 PCB

[中文首页](../README.md) · [English](../README.en.md) · [中文教程](gerber.zh.md) · [English guide](gerber.en.md)

通过 Gerber、钻孔和贴片坐标也可以生成可编辑的 Blender 场景，拍整板或按位号检查局部。

![ARC 36 正面，深绿色阻焊、沉金开窗和六位连接器](images/arc36.png)

| J1 插口 | U1 与周围的 0402 器件 |
|:---:|:---:|
| [![J1 特写](images/socket.png)](images/socket.png) | [![U1 特写](images/controller.png)](images/controller.png) |

这里的三张图由同一份 [ARC 36 样板](../atlas_render/examples/arc36) 直接渲染，宽 1200 px，采样上限 10。ARC 36 是原创的 36 × 25.2 mm 双面摄影样板，走线用于观察光影，不能拿去投产。

## 运行 ARC 36

在 **Windows x64 和 64 位 CPython 3.11** 上，将项目解压到本地短路径。运行 `.\Install.cmd`，再执行 `.\atlas.cmd demo --side top`，生成正面斜视、俯视和 J1 特写。根据终端提示打开结果目录里的 `index.html`，无需网页服务。

也可以使用 PowerShell 一次看完正、反面和裸板。

```powershell
.\Install.cmd
.\atlas.cmd doctor
.\atlas.cmd demo --side all --out renders/first
```

不含 STEP 的安装约需下载 355 MiB 的依赖。项目会建立 `.atlas/geo` 和 `.atlas/studio` 两个虚拟环境，分别运行几何处理与 Blender Cycles。无需另装 Blender，无需登录 EDA，无需全局安装技能。渲染和看图都在本地完成。另有[离线安装和自测说明](TESTING.md)。

- 需要 STEP 时运行 `.\Install.cmd --step`，再运行 `.\atlas.cmd doctor --step`。
- 显卡正在忙时可加 `--device CPU --threads 4`。默认 `AUTO` 会尝试使用可用的计算设备。
- 目录名可以有中文和空格。每次选择一个**新输出目录**，已有结果不会被覆盖。

## 使用自己的 Gerber 与贴片坐标

先复制可编辑样板，确认路径和命令都能跑通。用自己的制板文件时按[输入说明](INPUTS.md)替换数据，把板面、原点、装配状态和位号与这一版工程核对好。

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
| 自动化流程 | 用 `--strict` 将警告视为失败。可选的 [Atlas Render 项目技能](../skills/atlas-render/SKILL.md) 随仓库提供。 |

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
