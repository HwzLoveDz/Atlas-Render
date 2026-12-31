# 从 STEP 开始拍一张产品图

只选你手里已有的资料。把文件放在一个本地目录中，在 Atlas Render 目录执行一次 `Install.cmd --step`。下面命令均以 Windows PowerShell 为例，文件名可换为路径。三档都从空场景读取源文件，输出 PNG、可编辑的 Blender 工程和核对记录。

|模式|所需文件|渲染内容|限制|
|---|---|---|---|
|基础|PCB 装配 STEP|器件几何、板边、材质与摄影棚|缺失的铜纹、丝印、精确焊盘留空。部分焊锡按端头估计|
|增强|再给同一次改版的 Gerber ZIP（含钻孔）|所选面布线、沉金开窗、丝印，焊锡位置受钢网约束|没有器件资料时，保留模型自带标字|
|精细|再给 BOM 与 CPL（CSV 或单工作表 XLSX），可附器件外观 JSON|对照位号与空贴，按封装细分材质，结合钢网细化焊锡|顶标按外部资料示意，焊锡和阻焊颜色为模拟|

```powershell
.\atlas.cmd step board.step
.\atlas.cmd step board.step --gerber fab.zip
.\atlas.cmd step board.step --gerber fab.zip --bom bom.csv --cpl cpl.csv --quality final
```

不用指定模式，程序会按输入自动选档。显式指定 `--mode basic`、`--mode enhanced` 或 `--mode fine` 时，资料不足会提示补充。加 `--check` 只做本地检查，生成 `manifest.json`。出图后点「看画册」打开 `index.html`。同一目录还包括 `actual.png`、`scene.blend`、`actual.json` 和只含成图的 `share.zip`。默认在 `renders` 下建新目录，可用 `--out` 另指定新目录。Blender 保存的相对输出路径是 `//actual.png`，复拍前请另存。

双击 `Demo.cmd` 可直接浏览随附的 FOC_Pocket2 画册。安装 STEP 依赖后，`.\atlas.cmd demo` 会重新渲染样板底面。若已有两次渲染结果，例如 `renders/front` 和 `renders/back`，执行 `.\atlas.cmd gallery renders/front renders/back --out renders/views.html` 即可合成多视图画册，不用重新渲染。

## 当前支持的输入

- 装配 STEP 要能区分板体和器件。保留层级和实例位号，板面平行 XY，建议把单块主板命名为 PCB。不要合并成单个实体。其他 EDA 可先用基础模式加 `--check` 核对板厚、器件分组和选面。核对缺件还需要 BOM 和 CPL。缺少位号的模型只按几何和原始颜色显示，不能逐件关联 BOM。
- 只给 STEP 时，默认选凸出器件较多的一面。增强模式先看哪面有完整图层，两面都有时按器件数选择。精细模式也会核对 CPL 的面别，两面资料完整时选坐标行更多的一面。数量相同选底面。用 `--side top` 或 `--side bottom` 指定板面。方位角从相机位于 −Y 朝 +X 增加，仰角 90° 为俯视。
- 增强、精细模式要求同版单板。STEP、Gerber、钻孔和贴装坐标共用原点和轴向，无额外旋转和镜像。提供板框、所选面的铜层、阻焊、锡膏、丝印和 Excellon 钻孔。支持 GKO、GM、GM1、GML、GBL/GBS/GBP/GBO、GTL/GTS/GTP/GTO，也识别 KiCad 常见的 Edge_Cuts 和 F/B 层文件名。钻孔优先使用明确标注 METRIC 或 INCH 的十进制绝对坐标，直槽用 G85。除 DRL 外，也识别带 M48 文件头的 TXT、XLN 和 EXC。省零坐标须给出 `FILE_FORMAT` 和 LZ/TZ。增量坐标、铣刀路径请重新导出。
- 支持 UTF-8、GB18030 CSV 和不含公式的单工作表 XLSX。首行使用表头。识别 Altium Designer Pick and Place Locations 导出的表格前言，自动跳到 Designator 行。精细模式的所选面实装位号须能双向匹配。参照[中文样板](../samples/FOC_Pocket2)或[英文模板](../samples/templates)。支持常见立创字段组合，其他表头按模板重命名。
- BOM 接受位号 / Designator / ref、制造商料号 / Manufacturer Part / mpn、封装 / Footprint / package、装配 / fit。精细模式的实装件需有制造商料号或立创编号（如 `LCSC Part #`）。手焊件可用 `fit=HAND` 并填写封装，仍需对应的 STEP 实体和 CPL 坐标。一个单元格可列多个逗号分隔的位号。空贴写 DNP。转 PCB 为 no 或装配为 EXCLUDE 的行会记入排除清单。缺装配列或状态空白按实装处理。
- CPL 每个位置一行。支持位号 / Designator / ref、层 / Layer / side、中心X(mm) / Mid X / PosX / x_mm、中心Y(mm) / Mid Y / PosY / y_mm、旋转角度 / Rotation / Rot / deg。底层可写 B、back、Bottom Layer 或底层，顶层可写 T、front、Top Layer 或顶层。支持 mm、mil、in，表头与数值单位冲突会停止，未标数值默认 mm。角度单位为度。
- 实装 BOM 请提供匹配 CPL，或一并裁成所选面集合。重复位号、坐标异常、未知面、缺实装模型、未知的所选面实例和空贴实例身份冲突会停止。位置以 STEP 为准，CPL 用来核对平面中心，不自动移动器件，也不证明封装、方向和引脚正确。
- 可选的器件外观 JSON 支持单行、双行顶标、触点色、片式器件外观尺寸和陶瓷色号。没有这些资料时省略 `--parts`。详见下方[器件外观](#器件外观)。
- 阻焊可设 `--palette green|blue|black|red|purple|white`（任选一项），默认绿，焊盘默认沉金。焊锡为外观近似，未模拟回流焊或焊接质量。精细档的封装细化目前覆盖常用无源、QFN、USIP 等部分类型。

### 其他 EDA 的导出示例

- **[KiCad 10](https://docs.kicad.org/10.0/en/cli/cli.html)** 可用 `kicad-cli pcb export step --subst-models -o board.step board.kicad_pcb`。保留器件，避免合并几何。只有 VRML 模型时，`--subst-models` 需要能找到同名的 STEP 或 IGS。精细模式还要检查贴片表是否漏掉手焊插座。
- **[Altium Designer](https://www.altium.com/documentation/altium-designer/design-tools-interfacing/mechanical-data-import-export)** 在 PCB 编辑器中选 **File → Export → STEP 3D**，在 3D 器件和焊盘孔选项中导出全部所需对象，关闭 **Export as Single Part**。只导出了裸板时，先确认器件封装已关联 3D 模型。
- 先运行 `.\atlas.cmd step board.step --check`。如需叠加铜层，用同一原点导出 Gerber、钻孔和贴装表，避免在任一文件里单独平移或翻转底层。

| 工程 | 已验证 | 需要留意 |
|---|---|---|
| [KiCad 10 · Dukki Bridge](https://github.com/lachlanhurst/dukki/tree/889d3ad7a3d381e258b0a792caa97122c5b641fe/hardware/bridge) | 基础、增强、精细 | STEP 中有 66 个位号。原机贴表只有 54 个。精细验证额外从同版 PCB 文件补入了 10 个连接器和 2 个模块的封装、面别和位置，单列为手焊件。 |
| [KiCad 5.1 · EJA-M Buoy](https://github.com/leonardoward/eja-m-pcb-design/tree/8136def2e6b3cd1a0b78e0333b1449027323a0f3/buoy-c) | 基础、增强 | 这份 STEP 没有器件位号。可显示几何和 Gerber 细节，精细模式需要重新导出带位号的装配。 |
| [Altium Designer · BitDogLab V7](https://github.com/BitDogLab/BitDogLab/tree/dc78dca9242cf40a0fdf8abd657a1aa9497610ea/pcb-prototyping/BitDogLab%20V7) | 基础、增强 | 增强档识别了 GM 板框和 TXT 钻孔。原表的标志行没有贴装坐标。STEP 有 90 个位号，缺少贴装表内的 J3、J4，部分模块的坐标参考点也不同。仅验证导入和叠图。 |

验证针对表里的具体导出文件。其他版本请先核对 `manifest.json` 中的 `assembly`、`side`、`gerber_layers` 和贴装检查结果，再查看渲染图。

## 装配与板面

基础和增强可追加 `--dnp-bom bom.csv`。精细档使用 `--bom` 和 `--cpl`。三个模式都只隐藏明确标为 DNP 的实例，原始 STEP、钢网和装配表保持不变。`manifest.json` 中的 `source_groups` 与 `step_groups` 统计处理前后的材质组数，`suppressed` 列出隐藏的位号。

增强和精细档会查找空贴器件在 STEP 中的接触面。仅当钢网开口能归属到单个空贴位且没有实装引脚占用时，画面才保留裸焊盘。若 STEP 本来就缺失这个实例，精细档还可按 CPL 位置、方向、封装尺寸和成对焊盘识别常用两端无源器件。归属不明的开口保留钢网外观。实际钢网是否要开孔，须按装配工艺另行核对。

精细档按器件的实际端头、引脚和钢网开口生成锡脚，并把边缘裁到阻焊开窗内的铜面。片式电阻、电容须同时匹配封装尺寸、贴装角度和两端焊盘。匹配后再生成绝缘体、包覆端头和弯曲的锡面。支持的部分晶振、电源模块与小型封装还能显示金属盖、载板和方向凹点。没有足够依据时保留原模型。

精细画册中的 **查看焊点与过孔** 可逐个定位。缺少 BOM 和 CPL 时，可选择 `--infer-assembly` 辅助预览，不会自动改变增强档。不要依据焊盘上的孔形推断填孔工艺。参见[焊点观察、工艺文件和试片](SOLDER.md)。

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

只用四份工程文件即可自动查料，基础和增强模式可用 `--appearance-bom`（同 `--dnp-bom`）增加外观和空贴信息。保留制造商料号、立创编号、标称值与精度。缺料号时，只尝试从 STEP 的完整标识精确匹配已知型号。

- **联网查询**（默认 `--appearance auto`）先读取有效缓存，再按需查询立创商城的商品资料。每次最多补查 20 个不同的立创 C 编号。优先查接口、按键、电感和 LED，同类优先查占板面积大的器件。相同编号共用查询结果，各位号分别核对型号。仍有余量时会重试缺失的商品图。
- 匹配 TI 物料时，程序还会用公开订货号查原厂顶标。不会上传设计文件、位号或坐标。商品摘要、图片摘要和来源在本地缓存 30 天，原图不写进工程。断网、超时或资料缺失时保留可用的本地规则。
- **核对器件资料**　联网模式取得匹配的公开料号后，可在画册中展开这个入口，打开已有原厂资料、立创商城商品页，或按料号在 DigiKey、Mouser 搜索。只有点击链接才会访问相应网站，搜索入口不代表已核实顶标。使用联网助手时，请先核实原厂订货号和封装，再比对国内外分销商的实物图。通用配图不作为刻字依据，批号和日期留空。
- **仅用本地**（`--offline`）只用本地规则和已有缓存。图上方会提示「部分器件丝印或顶标为示意」。**仅按原资料**（`--appearance source`）关闭自动材质细分与顶标补充。两者均不联网查料。首次安装依赖可按[离线安装说明](TESTING.md)准备。
- 顶标优先用 `--parts` 和 BOM 明示值。BOM 的 `marking` 写 `NONE` 可指定该件不印字。原厂短码和按实物图核对的字码优先于根据阻值、电感值或芯片料号推算的示意字码。不生成批号、日期和厂标。小尺寸片阻通常留空，LED 默认不点亮，极性条依原模型保留。
- 精细模式下，部分方形 QFN 可从 STEP 散热焊盘的切角和丝印层独立方标推断定位凹点。两处方向须一致，且需要完整的外围引脚和钢网匹配。方向有歧义时保留原模型。以 [MA600A](https://www.monolithicpower.com/en/documentview/productdocument/index/version/2/document_type/Datasheet/lang/EN/sku/MA600A#page=3) 为例，自动顶标只输出 `CLG`，为年份和批次预留空位。
- 精细模式会按完整料号、封装和实际顶面匹配已核对的排版。对 STM32G473CEU6、DRV8311HRRWR 和 TCAN3413DRBR，只有 STEP 自带的定位凹点与板上独立丝印方标同向时，才按该方向分行排字。信息不足时保留基础字码。对 XL7EL89COI-111YLC-16M，需同时匹配 2016 封装和金属盖长轴才会补上 `YXC` 和 `16.000`。这些规则离线也能使用。联网查询不会自动识读任意照片上的文字。
- 在 `manifest.json` 的 `appearance.items` 查看主字码依据 `basis`。其中 `manufacturer` 是原厂资料，`product-photo` 是已核对的实物图，`value-illustration` 和 `model-illustration` 均为示意。`layout_source` 说明方向依据，`layout_reference` 和 `secondary_basis` 分别记录排版参考和附加行的来源。
- 对照 `planned_marks`、`printed_marks` 和 `actual.json` 里的 `unprinted_marks` 可找出未印出的字码。`mark_surfaces` 记录实际选用的面、尺寸、字号和角度。自动和手动顶标共用顶面检查。若模型占位凸字与引脚相互独立，且凸字完全落在识别出的字区内，渲染时会用可关闭的 `Hide raised lettering` 修改器隐藏凸字，保留 STEP 网格。可在 `component_finishes` 的 `masked_relief` 中核查处理记录。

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

渲染默认选择一块可用的 Cycles 独显。自动分辨率在精细模式检测到至少 7500 MiB 总显存及 3072 MiB 可用显存时选 5760 × 4320，其他 GPU 选 2880 × 2160，CPU 选 1120 × 840。可显式使用 `--quality proof`、`--quality final` 或 `--quality ultra`，分别对应这三种宽度中的 1120、2880、5760。用 `render_device`、`resolution` 和 `resolved_quality` 核对实际结果。

三档输入默认开启自动测光，也适用于普通的 demo 和 render。已有工程复拍时保持机位和灯光不变。先用 Cycles 在同一个镜头下做低采样试渲染，读取线性亮度分布，再结合画面中间调和亮度的第 99 百分位决定 EV。高光保护使用 Blender 合成节点，只压缩超过阈值的亮部，并让红、绿、蓝共用同一缩放比例。节点保存在 Blender 工程里。

|参数|用途|
|---|---|
|`--exposure balanced`|默认设置。兼顾连接器白壳、焊锡反射和黑色封装。|
|`--exposure detail`|更早压缩高光，适合白色塑料、镀锡端头较多的画面。|
|`--ev-bias -0.1`|在自动曝光中稍微压暗。可用范围 −0.5 到 +0.5 EV，保护上限优先。|
|`--exposure off`|复现原有曝光设置，关闭自动测光和保护。此时偏移须为 0。|

仅准备数据或只建场景不测光。多镜头输出逐个测光，保存的主工程采用首个镜头的设置。仅改变活动相机不会重新测光。STEP 模式查看 actual.json 中的 meter，常规渲染查看 render.json 中的 exposure。拍摄环境过暗或没有有效光线时应先检查灯光。亮色面积不等于过曝面积，仍需放大核对塑料棱线和金属反射。

### 插座长槽

增强和精细档同时记录原始锡膏重合率 `raw_overlap`、金属化 G85 槽内锡膏面积 `plated_slot_paste_mm2` 和槽外重合率 `paste_overlap`。只有明确标为金属化通孔的 G85 长槽才从 95% 重合率核对中扣除。圆孔、过孔及非金属化槽仍参与检查。请另外复核实际插脚、钢网和焊接工艺。
