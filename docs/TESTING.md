# 安装与验收 · Installation and tests

[首页](../README.md) · [English](../README.en.md) · [Job format](INPUTS.md)

## Environment

Atlas Render 0.2.0 已在 Windows x64 和 64 位 CPython 3.11 上验证。安装使用当前项目下的两个虚拟环境，渲染器用独立进程运行。打开 PowerShell，在项目根目录执行命令。两套环境的 NumPy 版本不同，请勿合并 requirements。升级源代码后重新运行 Install.cmd 以重建 CLI 包。安装阶段需要足够的临时和缓存空间，建议至少预留 3 GiB，另计场景和渲染图。

Use 64-bit CPython 3.11 on Windows x64. The CLI installs a wheel into the geometry environment. Rerun the installer after a source update. Keep the Blender interpreter separate. Allow at least 3 GiB of free space for installation, caches and temporary files, plus output storage.

```powershell
.\Install.cmd --step
.\atlas.cmd doctor --step
.\.atlas\geo\Scripts\python.exe -I -B -m pip check
.\.atlas\studio\Scripts\python.exe -I -B -m pip check
```

安装器不向个人技能目录写入文件。它只将项目包、指定依赖和就绪记录安装在本项目的 `.atlas` 下。标准 pip 和运行时可能使用操作系统缓存。重建目录时请保留本地成果，在一个新副本里安装。

## Offline wheelhouse

在可联网的相同平台按组下载依赖，保留锁文件和目录层级。没有 STEP 需求可省略第三组及安装参数。离线机器仍需 Windows x64 和 Python 3.11。推荐在完整源码副本中执行。

Download the wheels on a matching connected machine, copy the wheelhouse and checkout, and install using the offline switch. The STEP group is optional.

```powershell
foreach ($group in 'geo','studio','step') {
    py -3.11 -m pip download --only-binary=:all: --require-hashes -r "requirements/$group.txt" --dest ".local/wheels/$group"
    if ($LASTEXITCODE) { throw "Download failed for $group" }
}
.\Install.cmd --wheelhouse .local/wheels --step
```

## Release checks

### 完整测试 · Full suite

覆盖装配表、STEP 模式、启动页命令和 Gerber 工作流。

```powershell
.\.atlas\geo\Scripts\python.exe -I -B -X utf8 -m unittest discover -s tests
```

### 单项测试和渲染检查 · Individual checks

```powershell
.\.atlas\geo\Scripts\python.exe -I -B -X utf8 tests/test_render.py
.\.atlas\geo\Scripts\python.exe -I -B -X utf8 tests/test_workflow.py
.\atlas.cmd selftest --render --out renders/witness
.\atlas.cmd demo --side all --device CPU --threads 4 --strict --out renders/review
.\atlas.cmd demo --side top --quality final --views hero flat '@U1' '@J1' --out renders/top
.\atlas.cmd verify renders/top --standard
```

- 第一组测试从原始程序重建样板、比较全部样板字节，检查装配状态、正反面、开窗、丝印、过孔、单位、XLSX、STL、元数据等。STEP 可选，未安装会跳过该项。
- 第二组测试从临时目录调用实际命令，检查中文路径、空格、只存场景、严格模式、禁止覆盖、离线页面文本转义及输入和输出改动检测。
- 自测包含 3 个正确的几何任务和 8 个预期失败。可选的 `--render` 还渲染 3 张 CPU 小图，并确认低采样图无法通过标准档。该自测专门构造一个有钢网开口的空贴位，出现一次相关提示是预期结果。
- ARC 36 顶面 40 件实装，156 个检查点，底面 14 件实装，56 个检查点。裸板无器件、无锡。每面 4 个通孔和 45 个盖油过孔。检查覆盖以 CAM 面域和网格覆盖为依据，不能用于证明加工间距或电气正确性。

Run tests with the installed geometry interpreter and isolated mode. The geometry suite reconstructs the coupon and checks support for both faces and optional STEP. Workflow tests exercise the Windows wrapper and deliberate artifact changes. The separate witness includes three valid jobs, eight rejected inputs and an intentional paste-on-DNP warning. ARC 36 has 156 top and 56 bottom finish probes. The bare board has no bodies or solder.

## Failure handling

| 现象 / Symptom | 处理 / Action |
|---|---|
| 安装失败 | 核对 Python 位数和版本、安装路径、磁盘空间以及对应 wheel 哈希。Check the interpreter, path length, storage and wheel hashes. |
| 未匹配开窗 | 确认当前板面、是否漏位号、拼板或钢网分窗。Check side, datum, split pads, DNP and tinned sites. |
| 找不到显卡 | 选择 CPU。Automatic fallback only applies to AUTO. |
| Gerber 任务只有日志，没有 run.json | 检查失败，保留目录用于排查。Review build.log and choose a new directory for the next attempt. |
| 追溯原图 | 保留原始 job、Gerber、CPL、模型和可选 look。Keep the original inputs. A receipt is a local consistency check, not a digital signature. |

出图后手工查看俯视、斜视和特写。分享前复核板名、位号、丝印、模型使用范围与本地日志。项目不会主动上传设计数据。

## 原生装配回归

按首页 PowerShell 示例中前三条底面 STEP 命令依次追加 `--out renders/basic`、`--out renders/enhanced`、`--out renders/fine`，保留样板的 BOM 参数。然后执行下列命令，逐个重新打开场景，检查 R7、板面和孔壁材质、相机、输入文件哈希及分享包。仅用于随附的原生样板。

```powershell
.\.atlas\studio\Scripts\python.exe -I -B tests/verify_native.py renders/basic renders/enhanced renders/fine
```
