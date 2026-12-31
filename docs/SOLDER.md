# 焊点观察与试片 / Solder inspection

用精细模式渲染后，打开结果目录的 `index.html`，选择 **查看焊点与过孔**。有待核对项时，列表先显示这些位置。可按贴片、通孔或盘中孔筛选，切换定位圈查看锡面。坐标按原始顶视毫米标注，底面无需手动镜像。画册放大当前成图，封装下方被遮住的部分需换视角或在 Blender 中查看。

## 怎样判断少了一处焊点

| 现象 | 检查依据 |
| --- | --- |
| 卧贴开关只有信号脚有锡 | 分别核对两侧固定脚的贴板面、钢网开口和露铜区域。没有开口时保留裸露铜面，有孤立开口时保留平面锡层。 |
| 直插开关根部缺口 | 仅对有明确孔属性、连续露铜环和穿板金属引脚的圆形金属化孔生成示意锡脚。锡面跟随实际引脚截面和偏心位置。空孔、槽孔和过孔不套用这个轮廓。 |
| QFN 边缘锡量少 | 普通底端子以底面接触为准。只有确认封装支持可润湿侧翼时，才在工艺文件中单独注明。分割钢网的中央散热焊盘可有多处开口。 |
| LED 焊盘上有深孔 | 钻孔和阻焊层不能证明已填孔盖铜。先核对板厂工艺单，再按孔指定。开孔、盖油和油墨塞孔都不会生成导电盖铜。 |

`manifest.json` 的 `reflow.windows` 每条对应一个钢网开口。查看 `refs`、`xy_mm`、`state`、`reason` 和可用的 `profile`，按坐标回查输入。编号只在本次记录内有效。另看 `dry_contacts`（接触面缺开口或重叠不足）、`partial`（有些脚匹配、有些脚待核对）和 `through.holes`（通孔依据）。`joint_count` 仍只统计立体贴片锡面，通孔数量单列在 `through.joint_count`。模拟外观不能用来验收实物焊接质量。

## 缺少装配表时

有完整 BOM、CPL 时沿用标准精细模式。只有 STEP 和 Gerber 时，默认仍用增强模式。若要观察焊点，可在桌面选择 **使用自己的板 → 精细 → 精细选项**，开启辅助重建，或显式添加 `--infer-assembly`。辅助预览按 STEP 中可见的独立位号显示，**实装、空贴和料号均未核实**。请勿用作生产装配表。

- 同版 Gerber ZIP 内可以有一份 `FlyingProbeTesting.json` 或支持的 IPC-D-356 数据（`.ipc`、`.ipc356`、`.356`、`.d356`）。多个候选用 `--probe` 指定外部文件。无飞针资料时只按 STEP 几何判断。
- 飞针记录可辅助核对板面和位置。IPC 测试点是引脚坐标，不能直接当器件中心。板面冲突、明显错位或重复位号会停止。飞针记录有位号但没有模型时，不补造器件，也不标为空贴。
- `assembly_inference` 列出位置依据和未找到模型的位号。辅助重建与 BOM、CPL、器件外观覆盖文件互斥。不确定是哪一版时，先补齐资料。

## 只覆盖已确认的工艺

在精细选项中指定本板面的 JSON，或添加 `--process 文件路径`。下面是试片配置的一部分。

```json
{
  "wettable_flanks": ["U3"],
  "through_holes": true,
  "vias": [
    {"side": "top", "x_mm": 36.915, "y_mm": 14.4, "diameter_mm": 0.31, "finish": "copper-capped"}
  ]
}
```

- 只列本次板面。按原始顶视坐标匹配明确标注为 VIA 的钻孔，中心距离不超过 0.015 mm，孔径差不超过 0.010 mm。重复、冲突、未匹配或缺少完整铜环的盖铜请求会停止。
- 可用 `auto`、`open`、`tented`、`ink-plugged`、`copper-capped`。整面相同时才使用 `--via-finish` 或 JSON 内的 `via_finish`，二者选一。逐孔条目优先。未标为 VIA 的孔不会被自动填平。盖铜位于阻焊下时仍保留阻焊。
- `through_holes` 设为 `false` 可关闭通孔焊点，画册中已识别的引脚位置仍可查看。非金属化钻孔只保留孔形，即使文件名带有 PTH 或 VIA 也不会加锡或盖铜。
- 默认不指定可润湿侧翼。原始制板文件始终不变，`raw_overlap` 记录原始锡膏重合率，`original_paste_overlap` 保留覆盖工艺前的有效重合率，最终板面仍需通过 95% 核对。

## 复现 40 × 32 mm 试片

[生成器](../tests/solder_coupon.py)使用参数化 STEP、独立焊盘和同一组坐标生成各层。每种结构放置一个代表件，无走线。第一排是 0402、0805、SOT-23 和 SOIC，第二排是 QFN、DFN、细间距 QFP 和盘中孔 LED，最后一排是卧贴按键、偏心矩形插脚、圆针和插座固定脚。右上角 R3 是空贴对照。尺寸和料号用于外观测试，请勿投板。

先按 [README](../README.md) 完成 STEP 安装。下面的目录应为新目录。试片用 `source` 固定合成器件外观，避免查询虚构料号。

```powershell
$w = "renders\solder-tile"
.\.atlas\geo\Scripts\python.exe -I -B tests\solder_coupon.py $w
$job = @("step", "$w\Witness.step", "--gerber", "$w\fab.zip", "--side", "top", "--appearance", "source", "--azimuth", "0", "--elevation", "57", "--quality", "final")
$tables = @("--bom", "$w\bom.csv", "--cpl", "$w\cpl.csv")
.\atlas.cmd @job @tables --check --out renders\solder-tile-check
.\atlas.cmd @job @tables --out renders\solder-tile-default
.\atlas.cmd @job @tables --process "$w\process.json" --out renders\solder-tile-process
.\.atlas\studio\Scripts\python.exe -I -B tests\verify_solder.py coupon renders\solder-tile-default renders\solder-tile-process
```

对照图应有 87 处开口、85 处立体贴片焊点、2 个空贴裸焊盘和 4 处独立的通孔焊点。两版用同一板和相机。LED 左右的 OPEN、CAP 标识是对照位置。未提供工艺时两孔均可见，提供工艺后只有右孔盖铜，U3 显示可润湿侧翼。

另生成一个故障版，去掉 SW1 一侧固定脚的钢网开口和 U7 的 STEP 模型。保留飞针记录，不传装配表。应能定位一处缺开口和六处缺模型的开口，此时 R3 的空贴状态未知。

```powershell
$f = "renders\solder-tile-fault"
.\.atlas\geo\Scripts\python.exe -I -B tests\solder_coupon.py $f --faults
.\atlas.cmd step "$f\Witness.step" --gerber "$f\fab.zip" --side top --infer-assembly --appearance source --azimuth 0 --elevation 57 --quality proof --out renders\solder-tile-review
.\.atlas\studio\Scripts\python.exe -I -B tests\verify_solder.py fault renders\solder-tile-review
```

## English

After a Fine render, open `index.html` and select **Inspect solder and vias**. Filter by review status, SMT, through-hole or via in pad. The target uses top-view millimetres projected by the saved camera. Open the Blender scene to inspect hidden terminals. Counts refer to illustrative surfaces, not physical solder integrity.

With STEP and Gerbers alone, Enhanced remains the default. Opt in to `--infer-assembly` for a Fine preview based on visible STEP references and optional flying-probe data. Use `--probe` for a specific file. Missing models are reported separately. Population, DNP and part numbers remain unknown. Keep complete BOM and CPL inputs for normal Fine runs.

Use `--process` only for documented finishes on the selected side. The JSON above identifies one wettable-flank part and one copper-capped via. Coordinates use the original top view. A plated through-hole, mounting hole or slot does not qualify as a via. Use `--via-finish` only for a uniform process. Open, tented and ink-plugged holes never acquire conductive caps. Non-plated drills remain holes even if a filename suggests PTH or VIA. Setting `through_holes` to `false` hides the fillets and keeps pin locations available for inspection.

The PowerShell examples build an unwired visual test coupon, render two controls and reopen the scenes to test contacts. Expect 85 SMT fillets, two bare DNP sites and four through-hole fillets. The fault example omits one switch aperture and the U7 model while retaining six probe pads. Keep the coupon for rendering tests only.
