# 从 STEP 开始拍一张产品图

只选你手里已有的资料。把文件放在一个本地目录中，在 Atlas Render 目录执行一次 `Install.cmd --step`。下面命令均以 Windows PowerShell 为例，文件名可换为路径。三档都从空场景读取源文件，输出 PNG、可编辑的 Blender 工程和核对记录。

|模式|所需文件|渲染内容|限制|
|---|---|---|---|
|基础|立创专业版导出的装配 STEP|器件几何、板边、材质与摄影棚|缺失的铜纹、丝印、精确焊盘留空。部分焊锡按端头估计|
|增强|再给同一次改版的 Gerber ZIP（含钻孔）|所选面布线、沉金开窗、丝印，焊锡位置受钢网约束|没有器件资料时，保留模型自带标字|
|精细|再给 BOM 与 CPL（CSV 或单工作表 XLSX），可附器件外观 JSON|对照位号与空贴，按封装细分材质，结合钢网细化焊锡|顶标按外部资料示意，焊锡和阻焊颜色为模拟|

```powershell
.\atlas.cmd step board.step
.\atlas.cmd step board.step --gerber fab.zip
.\atlas.cmd step board.step --gerber fab.zip --bom bom.csv --cpl cpl.csv --parts parts.json --quality final
```

不指定模式时按资料自动选择。也能显式传 `--mode basic`、`--mode enhanced` 或 `--mode fine`。指定的档位与输入不符时会停止并提示补充。只做检查用 `--check`，终稿用 `--quality final`（2880 × 2160、最多 56 采样）。输出默认在 renders 的新目录，另存可用 `--out` 指定不存在的路径。输入副本与中间网格只在临时目录处理。仅检查时只保存 manifest.json。正常出图生成 actual.png、scene.blend、manifest.json、actual.json 和只含成图的 share.zip。Blender 保存相对输出路径 //actual.png，复拍前请另存或改名以免覆盖。

## 当前支持的输入

- 仅支持已验证的 EasyEDA Pro 两级装配命名结构，板体为 Board，底面为 Z=0，底面元件在负 Z，毫米，同原点、无额外旋转和镜像。默认底面。用 `--side top` 选择顶面。方位角从相机位于板下方（−Y）朝右（+X）增加。仰角 90° 是俯视。在导出前检查模型完整性，缺件不会自动补造。
- 增强需要单板 GKO、所选面的 GBL、GBS、GBP、GBO 或 GTL、GTS、GTP、GTO 和公制十进制 DRL。请使用同一次出图的文件，支持公制绝对坐标 X/Y 到 X/Y 的 G85 长槽，不支持拼板。板框与 STEP 外接范围、开窗和锡膏重叠都会核对，仍需人工确认版本与孔位，结果不能用于制造验收。
- 支持 UTF-8、GB18030 CSV 和不含公式的单工作表 XLSX。首行必须是表头，所选面实装位号须能双向匹配。参照[中文样板](../samples/FOC_Pocket2)或[英文模板](../samples/templates)。支持常见立创字段组合，其他表头按模板重命名。
- BOM 接受位号 / Designator / ref、制造商料号 / Manufacturer Part / mpn、封装 / Footprint / package、装配 / fit。一个单元格可列多个逗号分隔的位号。空贴写 DNP。转 PCB 为 no 或装配为 EXCLUDE 的行会记入排除清单。缺装配列或状态空白按实装处理，缺具体封装值会提示并保留 STEP 外形。
- CPL 每个位置一行。位号 / Designator / ref、层 / Layer / side、中心X(mm) / Mid X / x_mm、中心Y(mm) / Mid Y / y_mm、旋转角度 / Rotation / deg。底层写 B、Bottom Layer 或底层。顶层写 T、Top Layer 或顶层。支持 mm、mil、in，表头与数值单位冲突会停止，未标数值默认 mm。角度单位为度。
- 实装 BOM 请提供匹配 CPL，或一并裁成所选面集合。重复位号、坐标异常、未知面、缺实装模型、未知的所选面实例和空贴实例身份冲突会停止。位置以 STEP 为准，CPL 用来核对平面中心，不自动移动器件，也不证明封装、方向和引脚正确。
- 可选的器件外观 JSON 支持单行、双行顶标、触点色、片式器件外观尺寸和陶瓷色号。没有这些资料时省略 `--parts`。详见下方[器件外观](#器件外观)。
- 阻焊可设 `--palette green|blue|black|red|purple|white`（任选一项），默认绿，焊盘默认沉金。焊锡为外观近似，未模拟回流焊或焊接质量。精细档的封装细化目前覆盖常用无源、QFN、USIP 等少量类型，无料号联网下载。

## 装配与板面

基础和增强可追加 `--dnp-bom bom.csv`。精细档使用 `--bom` 和 `--cpl`。三个模式都只隐藏明确标为 DNP 的实例，原始 STEP、钢网和装配表保持不变。`manifest.json` 中的 `source_groups` 与 `step_groups` 统计处理前后的材质组数，`suppressed` 列出隐藏的位号。

增强和精细档会查找空贴器件在 STEP 中的接触面。仅当钢网开口能归属到单个空贴位且没有实装引脚占用时，画面才保留裸焊盘。若 STEP 本来就缺失这个实例，精细档还可按 CPL 位置、方向、封装尺寸和成对焊盘识别常用两端无源器件。归属不明的开口保留钢网外观。实际钢网是否要开孔，须按装配工艺另行核对。

精细档按器件的实际端头、引脚和钢网开口生成锡脚，并把边缘裁到阻焊开窗内的铜面。片式电阻、电容须同时匹配封装尺寸、贴装角度和两端焊盘。匹配后再生成绝缘体、包覆端头和弯曲的锡面。支持的部分晶振、电源模块与小型封装还能显示金属盖、载板和方向凹点。没有足够依据时保留原模型。

板体是平板且轮廓与钻孔吻合时，精细档用制板轮廓生成板边、槽壁和过孔内壁。局部开窗的过孔按实际开窗裁切阻焊。所选面的装配位置沿用 STEP 的 XY 坐标，器件沿法向略微抬升以表现焊层。外观尺寸不能用于机械干涉核算。

打开 `scene.blend`，在大纲视图中展开 `01 | Original STEP parts` 可查看被替换的原始网格，`02 | Package finish` 是对应的外观件。若要复核单个器件，先隐藏该位号的外观件，再在原始集合里查看对应网格。

可在 `actual.json` 查看这些记录。

| 字段 | 含义 |
|---|---|
| `mask_plane_mm2` | 板面基底面积，未扣除阻焊开窗 |
| `reflow.joints_by_ref` | 按位号统计有立体锡脚的钢网开口数。一个散热焊盘可能包含多个开口 |
| `reflow.bare_dnp` | 因空贴而在画面中露出金属面的开口数 |
| `reflow.flat_only`、`reflow.unmatched_windows` | 已识别引脚但仅保留平面焊料的开口，以及无法确认归属的开口 |
| `reflow.original_stencil_mm2`、`reflow.visible_tin_mm2` | 钢网与可用焊盘的相交面积、模拟后的可见焊料覆盖面积。原始重叠检查独立进行 |
| `standoff_mm`、`rolled_chips` | 按位号记录的视觉抬升量与端头圆角处理清单 |
| `reflow.profiles` | 细化的封装、外观尺寸和端头数。片式器件的 `dimension_source` 记录尺寸来自模型 `step`、内置外观 `profile` 或用户文件 `parts` |
| `via_mask` | `covered` 全盖、`partial` 局部开窗、`open` 全开，按所选面区分 |
| `module_bonds` | 模块内部载板上的端头效果，单独统计，不计入 PCB 钢网开口 |

## 器件外观

以下是[样板配置](../samples/FOC_Pocket2/parts.json)的节选。只需短码时可以省略 `style` 和 `warm_contacts`。

```json
{
  "marks": {"U3": "CLG6\n6A17", "Y2": "32"},
  "style": {
    "U3": {"size": 0.598, "angle": 0, "aspect": 0.925, "bar": true, "index": "NW"},
    "Y2": {"size": 0.298, "angle": -45, "aspect": 0.91}
  },
  "warm_contacts": ["J6"]
}
```

- `marks` 最多两行，每行 1 至 10 个可打印字符。字号 `size` 为 0.05 至 2 mm 的标称值，渲染时会按可用平面缩小。未找到可用顶面的位号记录在 `unprinted_marks`。
- `aspect` 调整字宽，范围 0.6 至 1.25。`angle` 以所选面的板面坐标为准，逆时针为正，范围 −360° 至 360°。省略时跟随顶面长边。`bar` 控制字码上方横线。`index` 指定局部顶面四角之一（NW、NE、SW、SE），默认 `none`。方向标记须自行核对。
- `warm_contacts` 给列出的 J 或 CN 连接器内可识别的成排触点加暖金色。普通连接器保留锡色焊尾。样板 J6 的 504050-0491 在料号和两排端子几何都匹配时，触点和焊尾用金色，固定片用锡色。焊锡单独建模。
- 只用工程文件时，程序会核对料号、封装与 STEP 实际外形。已匹配的 0402WGF 系列片阻和两款 MLCC 有内置外观尺寸。若需自行调整，在 `parts.json` 中增加 `"chip_sizes_mm": {"你的料号": [0.50, 0.35, 0.18]}`。三项分别是宽度、高度和端头包覆长度，单位 mm，器件长度由 STEP 确定。与模型明显不符时会报错。
- `"ceramic_tones": {"C5": 4}` 可给实装电容指定 1 至 4 号陶瓷色。只有外观选项、没有顶标时，保留 `"marks": {}`。

## 曝光与高光

三档输入默认开启自动测光，也适用于普通的 demo 和 render。已有工程复拍时保持机位和灯光不变。先用 Cycles 在同一个镜头下做低采样试渲染，读取线性亮度分布，再结合画面中间调和亮度的第 99 百分位决定 EV。高光保护使用 Blender 合成节点，只压缩超过阈值的亮部，并让红、绿、蓝共用同一缩放比例。节点保存在 Blender 工程里。

|参数|用途|
|---|---|
|`--exposure balanced`|默认设置。兼顾连接器白壳、焊锡反射和黑色封装。|
|`--exposure detail`|更早压缩高光，适合白色塑料、镀锡端头较多的画面。|
|`--ev-bias -0.1`|在自动曝光中稍微压暗。可用范围 −0.5 到 +0.5 EV，保护上限优先。|
|`--exposure off`|复现原有曝光设置，关闭自动测光和保护。此时偏移须为 0。|

仅准备数据或只建场景不测光。多镜头输出逐个测光，保存的主工程采用首个镜头的设置。仅改变活动相机不会重新测光。STEP 模式查看 actual.json 中的 meter，常规渲染查看 render.json 中的 exposure。拍摄环境过暗或没有有效光线时应先检查灯光。亮色面积不等于过曝面积，仍需放大核对塑料棱线和金属反射。

### 插座长槽

增强与精细档同时记录原始锡膏重合率 `raw_overlap`、金属化 G85 槽内锡膏面积 `plated_slot_paste_mm2` 和槽外重合率 `paste_overlap`。仅对 Drill_PTH_Through.DRL 的明确长槽按槽外有效面积检查 95% 门限。圆孔、过孔及非金属化槽仍参与检查。请另外复核实际插脚、钢网和焊接工艺。
