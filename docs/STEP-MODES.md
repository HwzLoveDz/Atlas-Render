# 从 STEP 开始拍一张产品图

只选你手里已有的资料。把文件放在一个本地目录中，在 Atlas Render 目录执行一次 `Install.cmd --step`。下面命令均以 Windows PowerShell 为例，文件名可换为路径。三档都从空场景读取源文件，输出 PNG、可重开的 Blender 工程和核对记录。

|模式|需要给什么|能看到什么|还缺什么|
|---|---|---|---|
|基础|立创专业版导出的装配 STEP|器件几何、板边、材质与摄影棚|缺失的铜纹、丝印、精确焊盘留空。部分焊锡按端头估计|
|增强|再给同一次改版的 Gerber ZIP（含钻孔）|所选面布线、沉金开窗、丝印，焊锡位置受钢网约束|没有器件资料时，保留模型自带标字|
|精细|再给 BOM 与 CPL（CSV 或单工作表 XLSX），可附器件顶标 JSON|对照位号与空贴，按封装细分材质，结合钢网细化焊锡|顶标按外部资料示意，焊锡和阻焊颜色为模拟|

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
- 顶标资料格式示例 `{"marks":{"U1":"A12"}}`。仅提供实物或器件资料中能确认的短码，示例中的 A12 不代表任何特定器件。缺少时省略 --parts。微小字形、封装方向和某些形状需人工核对。
- 阻焊可设 `--palette green|blue|black|red|purple|white`（任选一项），默认绿，焊盘默认沉金。焊锡为外观近似，未模拟回流焊或焊接质量。精细档的封装细化目前覆盖常用无源、QFN、USIP 等少量类型，无料号联网下载。

## 装配与板面

基础和增强可追加 --dnp-bom bom.csv。只对明确的 DNP 位号隐藏完整实例及其模拟焊点，保留真实制板层，包括原始钢网开窗。没有 BOM 时不会猜测空贴。精细档使用 --bom 和 --cpl。三个模式都不修改源文件。manifest.json 中 source_groups 和 step_groups 统计处理前后的材质组数，suppressed 列出实际隐藏的位号。空贴清单与钢网是否合理仍需单独审核。

原生装配以底面 Z=0 为基准。按三角面的法向和顶点位置分配阻焊材质，铣边、孔壁仍为 FR-4。实际渲染后的 actual.json 记录 mask_plane_mm2，表示板面基底面积，未扣除焊盘开窗。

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
