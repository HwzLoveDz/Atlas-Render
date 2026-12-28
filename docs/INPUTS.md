# 输入约定 · Job format

[中文主页](../README.md) · [English home](../README.en.md) · [Example job](../atlas_render/examples/arc36/top.json)

One UTF-8 JSON file describes a single face, finish and population of one board. Use mm, degrees counterclockwise and a right-handed board frame. Gerber and component paths are relative to the job file. Every reference must have a reviewed population status. Keep original fabrication exports unchanged and work on a copy. A bare job must have no placement or population fields.

## 从能运行的例子开始

执行 `.\atlas.cmd example --out renders/example`，会得到以下六个文件。

| 文件 | 用途 |
|---|---|
| `arc36.zip` | 双面 Gerber、板框、通孔钻孔和过孔钻孔 |
| `placement.csv` | 顶面 42 个、底面 15 个位号，原点与 Gerber 对齐 |
| `socket.npz` | J1 塑料件、触点和固定脚的三角面 |
| `top.json` | 40 个实装件、R8 空贴、R19 仅上锡 |
| `bottom.json` | 14 个实装件、R21 空贴 |
| `bare.json` | 顶面裸板，未分配锡膏和器件 |

下面的最小裸板任务可放到样板目录直接运行。使用自己板子的尺寸、颜色和表面处理时，先在这个阶段检查板框、孔、开窗和丝印。

```json
{
  "identity": "ARC 36 / A1 / bare",
  "side": "top",
  "mode": "bare",
  "gerber": "arc36.zip",
  "size_mm": [36, 25.2],
  "thickness_mm": 1.0,
  "finish": "enig",
  "palette": "green"
}
```

## Fabrication layers · 制板层

- `size_mm` 为外接框宽高。默认使用单块闭合的 GKO 中心线，支持内部轮廓。拼板、刀具半径补偿和没有闭合的轮廓需要先处理。可以给出 `outline_mm` 外多边形和 `cutouts_mm` 内多边形数组，坐标与导出文件同原点。
- 自动查找唯一的 GTL/GTS/GTO/GTP 或 GBL/GBS/GBO/GBP。缺丝印会警告，无锡膏时仍要说明装配依据。歧义或其他扩展名须提供 `layers`，值为 ZIP 内的精确路径。举例 `{"outline":"fab/b.GKO","copper":"fab/b.GBL","mask":"fab/b.GBS","silk":"fab/b.GBO","paste":"fab/b.GBP"}`。默认 `mask_polarity` 为 `openings`，阻焊覆盖面用 `covered`。仅在核对后为大面积开窗设置 `large_opening_checked: true`。
- 自动识别 `Drill_PTH_Through.DRL`、`Drill_NPTH_Through.DRL` 和 `Drill_PTH_Through_Via.DRL`。其他名称用 `"drills": {"plated":"pth.drl","nonplated":"npth.drl","vias":"via.drl"}`，各项也可用文件名列表。只有确实无孔时才填 `{}`。过孔默认按阻焊与孔心关系区分开孔和盖油凹痕，全部开孔可声明 `open_vias: true`。未提供独立过孔分类时无法可靠还原盖油效果。
- `finish` 支持 `enig`、`hasl`、`copper`、`osp`，其中 OSP 以铜色近似。`palette` 支持 `green`、`blue`、`red`、`black`、`white` 和 `purple`。`custom_palette` 依次指定铜上阻焊、基材上阻焊和过孔凹面的三个六位 sRGB 十六进制颜色，无井号。`ink_color` 指定丝印色。`notes` 是用于记录假设的字符串数组。

Each ZIP role must resolve to a single file. For other naming conventions provide explicit `layers` and `drills` maps. The mask is interpreted as openings unless declared otherwise. Confirm a known mounting hole, edge, pad and asymmetric mechanical feature before accepting either side.

## Population · 装配

- 将 `mode` 设为 `assembled`。用 `placements` 读取纯值单表 XLSX 或 UTF-8 CSV，必要列为 `Designator,Footprint,Mid X,Mid Y,Rotation,Layer`，可选 `Pins,Pad X,Pad Y,Device`。面名支持 T、B、Top、Bottom。位置默认单位为 mm，也可带 mm、mil 或 in。含装配标志的原表应保留，用另存的坐标表和经 BOM 核对的任务明确装配。程序不判断到底要装哪一版 BOM。
- 也可用 `parts` 列出当前面的归一化零件，例如 `{"ref":"R1","at":[5,8,90],"kind":"resistor","pkg":"0603"}`。遗漏的空位用 `extra_parts` 补足。`expected_refs` 提供独立核对过的位号集合。`fitted` 列出实际安装的全部位号，`dnp` 为露出焊盘的空贴，`tinned_only` 为预上锡空位。只有确认其余全装时才用 `remaining_fitted_confirmed: true`。空贴位仍有锡膏开口时按露铜展示并发出警告，须复核钢网。
- 原始 Gerber 坐标为从顶面看，Y 向上。底面显示绕 Y 轴翻转。`xy_frame` 和 `angle_frame` 各自选择 `top` 或 `face`。若是顶面坐标，底面 X 取负，角度取 180° 减原角度。若已按当前板面转换，则选 `face`。其他原点或顺时针导出的文件先归一化。`offset_deg` 用于局部模型零角差。插口开向和一脚必须结合厂图核对。
- `overrides` 以位号为键。R 或 C 加英制 0201、0402、0603、0805、1206、1210 可使用默认体型。其他封装须给 `kind` 和 `body_mm` 或分件模型。参数化类型包括 `resistor`、`capacitor`、`qfn`、`inductor`、`crystal`。可声明 `end_mm`、电容 `tone`（1–4）、`mark`、`mark_mm`。`pin1_xy` 采用全板输入坐标，`pin1_local` 用局部坐标。一个点落在开口中不能证明方向一定正确。
- `pitch_mm` 为两端器件焊位中心距。`pads_mm` 是局部坐标下逐个开口的锚点，优先级更高。多脚器件可以用 `window_mm` 和 `apertures` 组合。裸露焊盘上的多个钢网开口分别计数，数量不一定等于芯片引脚数。无钢网开口的空贴位给出裸焊盘内部锚点。

Use a values-only CSV or one-sheet XLSX with the exact English headers above, or a list of normalized parts. `fitted`, `dnp` and `tinned_only` are disjoint. The renderer does not guess BOM variants. Bottom-side inputs in the top frame receive one X reflection and an angle of 180° minus the source rotation. Set the two frame keys independently to `face` if already converted. In `pads_mm`, give one component-local anchor per paste aperture, including split thermal pads.

## CAD and camera · 分件与取景

J1 是可直接参考的 `kind: cad` 例子。`pieces` 中每个分件给出 `file` 和 `material`。局部原点对应贴片坐标，Z 轴朝外，模型以毫米为单位。`bounds_mm` 用于核对分件组合的局部长、宽、高，默认容差 0.05 mm。`joint_z` 用于检查底部就座。可用行优先 4 × 4 `matrix` 旋转、平移或反射，不能缩放来迁就错位。

| 输入 | 约定 |
|---|---|
| STEP / STP | 另装 `--step`。OCP 三角化，默认 `tolerance_mm` 为 0.009。按材质拆件，不自动读取 STEP 颜色。 |
| STL | 仅二进制，单位 mm。 |
| NPZ | `N × 3 × 3` 数值三角形。默认数组名 `triangles`，用 `key` 指定其他数组。不启用 pickle。 |

常用材质有 `pa_black_matte`、`ni_sn`、`ni_au`、`nylon`、`epoxy`、`magcore`、`brushed`。见[程序化材质库](../atlas_render/engine/shaders.py)。局部模型应自行提供引脚、固定片和外露端子，焊接底层按开窗生成。

`hero` 是整板斜视，`flat` 是正交图，`@J1` 按位号对焦。自定义镜头写入任务或 `--look` JSON。同名镜头由后者覆盖。下例可以保存为单独的拍摄文件。

```json
{
  "shots": {
    "hero": {"offset": [-17,-34,72], "roll": 7, "lens": 82},
    "flat": {"ortho": true},
    "@J1": {"span": 14, "offset": [-10,-36,16], "roll": 4, "depth": 0.22}
  }
}
```

`offset` 为相对方向，`roll` 用度，`span` 控制取景宽度，`target` 为当前板面的世界坐标，`depth` 为景深参数，0 关闭。新命名的整板镜头可用 `full_board: true` 检查裁切。跨版本需要固定影棚时可指定 `studio.origin`、`scale` 和 `floor_z`。字体可在 `look.font` 指向本地受信任的字体文件，用到的字形在保存前转成几何。

Use component-local STEP, binary STL or numeric NPZ triangles. Model each material separately in mm, with the seating plane facing the PCB. A 4 × 4 rigid transform may reflect or rotate a part but cannot rescale it. Camera keys are `hero`, `flat`, and `@REF`. Reuse a shot file via `--look` and provide it again to `verify`. Recheck connector openings, contact placement, pin 1 and body height against mechanical drawings.
