# 素材整理助手

在电脑上整理 OPPO 手机里的照片和视频。用 USB 连接手机，右侧选择待分类素材，中间查看大图或播放视频，点击左侧图集即可归类。移动成功后自动预览下一条。

[下载 v0.1.2 预览版](https://github.com/JellyDang/materials_organize/releases/tag/v0.1.2) · [手机整理与快捷键](#手机整理) · [只读兼容性检测](#只读兼容性检测) · [从源码运行与构建](#从源码运行与构建)

![素材整理助手的演示工作台，左侧为目标图集，中间为预览，右侧为待分类素材](docs/workbench.png)

## 下载与启动

**v0.1.2 修复了 v0.1.0 启动闪退的问题，连接页标题改为「连接你的手机」。** 已下载旧版的用户请重新下载，退出旧版并使用新解压的应用。原有设置和整理记录保留。

| 平台 | 应用包 | 解压后启动 |
| --- | --- | --- |
| Windows 10 / 11 x64 | [Windows 便携包](https://github.com/JellyDang/materials_organize/releases/download/v0.1.2/MaterialsOrganize-Windows-x64.zip) | 完整解压到可写目录，双击 `launch_windows.cmd`。首次连接若缺少 ADB，先运行 `check_windows.cmd`，按提示安装或手动放入 Platform-Tools。 |
| macOS · Apple 芯片 | [macOS ARM64 应用](https://github.com/JellyDang/materials_organize/releases/download/v0.1.2/MaterialsOrganize-macOS-arm64.zip) | 解压后将 `素材整理助手.app` 拖入「应用程序」并打开，已包含 ADB。 |

两个应用包均无需另装 Python。可用 [SHA256SUMS.txt](https://github.com/JellyDang/materials_organize/releases/download/v0.1.2/SHA256SUMS.txt) 核对下载文件。Windows PowerShell 使用 `Get-FileHash .\MaterialsOrganize-Windows-x64.zip`，macOS 终端使用 `shasum -a 256 MaterialsOrganize-macOS-arm64.zip`。

> **预览版验证范围**
> macOS 包已验证正常启动和离线演示。Windows 包已检查压缩包和运行依赖，尚未在 Windows 上启动验证。应用未经发行签名及 macOS 公证，系统可能提示无法验证开发者。
> OPPO 真机读写及 ColorOS 相册刷新仍待验证。**分类会移动手机上的原文件**，请先备份，用少量测试副本验证移动和撤销。

## 第一次使用

1. **先体验演示。** 未接手机时点击「体验演示」，可用 9 张待分类照片、2 段无声短片和 6 个图集试用分类、批量移动和撤销。退出演示或刷新时重置演示数据，保留桌面设置，不改动任何原片。
2. **连接手机。** 开启 USB 调试，以数据线连接并解锁手机，在手机上允许这台电脑调试。可先运行[只读检测](#只读兼容性检测)了解设备型号、系统版本和媒体库可读性。
3. **确认自建图集。** 在「管理图集」中勾选自己创建的图集。待分类列表会显示这些图集以外的所有可读图片和视频，包括相机、截图及其他来源。选择按设备保存在电脑上。
4. **开始分类。** 在「全部 / 图片 / 视频」中筛选，单击右侧缩略图预览。点击左侧目标图集移动当前素材。只想浏览已整理内容时，请从图集的「…」菜单选择「查看图集内容」。

## 桌面操作

- **多选与批量移动**　点击右侧「多选」逐项勾选，或用 Ctrl（Mac 用 ⌘）+ 单击增减选项。Shift + 单击选取连续范围，Ctrl / ⌘ + Shift 可追加连续范围。Ctrl / ⌘ A 或「全选」选择当前筛选结果。选好后点击左侧图集。筛选、反转顺序或退出多选时清除选择。蓝色外框表示当前预览，蓝色对勾才表示批量选中。
- **安全与撤销**　真机批量移动多个原文件前会确认目标和数量，允许包含尚未逐条预览的素材。先检查整批同名冲突，每个文件单独核验和记录。「停止批次」在当前项结束后生效。部分失败会暂停并显示完成数，结果不明时请先刷新。Ctrl / ⌘ Z 按相反顺序撤销上一批可核对的成功项目。撤销中途停止后可再次撤销剩余项目。
- **图集管理**　右键或悬停点击图集行右侧的「…」可置顶、取消置顶或查看图集。拖动行到目标行的上半或下半，插入其上方或下方。拖入置顶区自动置顶，移出则取消。顺序和置顶只保存在本机，按设备区分。数字快捷键对应完整列表中前九个图集，搜索不会改变编号。
- **只读浏览**　打开「查看图集内容」后，右侧只列出该图集的图片和视频，切换左侧图集只改变浏览内容。左下角「返回待分类」或 Esc 恢复之前的筛选和位置。
- **栏宽与播放**　拖动中间预览两侧的分隔线调宽度，缩小窗口时优先保留预览空间。播放器右侧有静音、独立音量滑块和倍速按钮。点击右上角齿轮可还原栏宽、开关动画、预加载、自动播放及循环播放，调整音量、倍速与缓存。连接页也可打开设置。
- **本机缓存**　默认将最多 512 MB 的 JPEG 缩略图保存在应用数据目录的 `thumbnails-v1.sqlite`，图片内容未加密。按设备和素材元数据区分，超限会淘汰较早访问的缩略图。可设置 128 MB 至 2 GB 或关闭。关闭只停止读写，点击「立即清空」才删除已有磁盘缓存，当前窗口已加载的缩略图仍可显示。清空操作立即生效，不影响原文件或移动记录。

<details>
<summary>查看桌面设置界面</summary>

![播放、预加载与缓存设置](docs/preferences.png)

</details>

## 手机整理

1. 按下方说明开启 USB 调试并授权一台手机。工具自动载入主存储内 Android 媒体库可见的图片和视频。连接后读取媒体信息，也会读取当前、下一条图片和可见缩略图对应的媒体内容。
2. 首次连接在「管理图集」里只勾选自己创建的目标图集，其他目录作为待分类来源。手机媒体库没有通用的自建标记，所以这个选择由用户确认，按设备保存。可随时在左下角修改，修改勾选本身不会移动内容。手机新建或移除目录后请刷新并检查勾选。
3. 顶部按全部、图片、视频筛选，右侧单击素材进行预览。左上角加号会在手机 `Pictures` 下创建新文件夹。空目录可能要放入第一条素材后才在原生相册中出现。
4. **真机待分类列表中，单条模式单击左侧图集或按对应数字键会立即尝试移动手机原文件。** 工具先检查文件和目标目录，写入本机操作记录，再按媒体 ID 更新 MediaStore 相对路径。仅在媒体库、新位置、文件大小和旧位置校验通过后自动切换。重名时停止，绝不主动删除或覆盖文件。特别注意，手机端的云同步服务可能另行同步这些变更。
5. 用撤销按钮或 Ctrl / ⌘ Z 反向移动。中途断线请重连并刷新。程序只核对中断记录，不会自动重复写入。遇到移动结果不明确或系统拒绝时，先在手机核对原文件和目标目录，再刷新。
6. 真机验证尚待进行。第一次请使用已备份的普通测试照片和视频，检查「新建 → 分类 → 原生相册可见 → 撤销」全过程。不要用未备份的唯一原件进行兼容性测试。

| 操作 | 鼠标或键盘 |
|---|---|
| 移动当前素材 | 单击左侧目标图集，或按 1 至 9 |
| 新建图集 | 左侧加号，或 Ctrl / ⌘ N |
| 上一条、下一条、跳过 | ←、→、S |
| 切换大图模式 | F、Esc 或双击图片 |
| 图片缩放与拖动 | 滚轮、放大后拖拽 |
| 视频播放暂停 | 空格，或播放栏按钮 |
| 撤销上一次分类 | Ctrl / ⌘ Z |

### 范围和数据

- 仅适配 Android 主用户内部共享存储。Android 10 起尝试 MediaStore 移动，旧版提供浏览。厂商私有图集、智能分类、云端独有文件、私密空间、外置卡、隐藏及不兼容路径不在支持范围。相册能否立即刷新取决于系统。不能用检测脚本成功来推断写入权限。
- 图片最长边预览上限 4096 像素，超大文件或不兼容编码可能无法预览。缩略图由电脑按需解码，部分照片需要读取整个文件。视频通过本机随机端口、随机地址和 USB 分段读取，仅绑定 127.0.0.1。视频分段只在内存中复用，最多保留 24 个 1 MiB 片段。开启预加载时会预取下一视频的首尾片段。不上传或另存原片。
- 识别到同目录同名照片和视频时会阻止拆分移动。厂商动态照片和多文件素材无法保证完整识别，请先在手机内处理。普通单条模式须预览成功后才能移动。
- SQLite 存在 Qt 应用数据目录 `MaterialsOrganize/library.sqlite`，包含关联的设备标识摘要、图集选择、筛选位置、已移动素材的名称、原路径和目标路径。与下方只读 JSON 报告不同，请勿公开分享此库。

## 从源码运行与构建

使用 Python 3.12 创建虚拟环境并安装 `requirements.txt`。桌面端使用 PySide6 Widgets、Qt Multimedia、PyAV 和 Pillow。演示图片来源见 `assets/README.md`。

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python main.py --demo
.venv/bin/python main.py --self-test
.venv/bin/python -m unittest discover -s tests -v
```

以上命令在 macOS 运行。Windows 使用 `.venv\Scripts\python.exe` 替换 `.venv/bin/python`。去掉 `--demo` 即可进入正常连接页。`--self-test` 使用隔离的演示环境，自动测试运行锁、预览、移动、视频播放和撤销后退出。

macOS 构建使用本机 CPU 架构，需在虚拟环境安装 PyInstaller，将官方 Platform-Tools 解压在 `.tools/` 后执行 `sh scripts/build_mac.sh`。Windows x64 便携包可在本机用 `python3 scripts/build_desktop_windows.py` 交叉组装，依赖 uv 下载 Windows 轮子和官方嵌入版 Python。更改依赖版本后使用空的 `.tools/winpkgs` 目录重建。应用未做发行签名或公证。

---

## 只读兼容性检测

下方说明仅适用于检测脚本。检测脚本不创建、移动、删除手机素材，也不会在手机安装应用。

### 第一次连接

1. 用支持数据传输的 USB 线连接一台手机并解锁。在手机设置中搜索“开发者选项”，开启“USB 调试”。如果找不到开发者选项，一般可以在“关于本机”下的版本信息页连续点击版本号，按手机提示开启。
2. macOS 使用源码目录中的 `检测手机.command`。Windows 10/11 x64 请先完整解压便携包到可写目录，再双击 `check_windows.cmd`。两种启动器都等待连接和授权最多 180 秒。
3. 手机询问是否允许 USB 调试时，核对电脑并允许本次连接。只授权自己的可信电脑。用完可在开发者选项中关闭调试或撤销授权。
4. 终端显示设备信息和每个目录的图片、视频数量。检测结束后按回车退出。查看本目录下 `reports/device_*.json`。无连接或未授权时不会生成空报告。

macOS 独立检测脚本需要单独准备 ADB，可放在项目的 `.tools/platform-tools/` 下。Windows 便携包包含 Python x64，首次找不到 ADB 时会提示是否下载 Google Platform-Tools，只有输入 Y 才会下载并校验。下载后在当前目录解压，不修改系统 PATH。已安装 ADB 或手动放置后可离线检测。

手动安装可从 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) 下载对应系统的压缩包，解压后把整个 `platform-tools` 文件夹放在启动器旁边。Windows 请保留同目录的 DLL。若使用源码，需要 Python 3.9 或更高版本，仅用标准库。ADB 查找顺序为指定路径、项目内、Android SDK 目录、PATH。

### 如何理解报告

- `device` 包含品牌、商品名、型号代码、Android、API 和 ColorOS。优先使用 `ro.build.version.oplusrom`，再尝试旧版 `ro.build.version.opporom` 和其他候选属性。属性缺失时保留未知，不用 Android 版本推算 ColorOS。相册应用按已知包名匹配，匹配到的应用不一定是默认相册。
- `media` 分别记录图片和视频。先尝试新版 MediaStore 的卷名和相对路径，再尝试仅相对路径、旧版文件路径和仅计数。API 28 和更早版本直接从旧版路径开始。新系统优先显式排除写入中和回收站记录，回退时如标为 `provider_default` 则由系统决定可见范围。权限拒绝不会当成 0 项。
- `directories` 只按可见的媒体目录统计。**待分类指所有未移入用户自建图集的图片和视频。** 目录名无法证明创建者，常见来源仅作提示，其他目录标为待确认，不计算可能误导的未分类总数。可在终端对照手机已有自建图集名称和数量。卷名缺失时不同存储卷的同名相对路径可能合并。媒体库看不到的空目录、云端、私密或虚拟图集可能不出现。
- `legacy_thumbnail_index` 仅检查第一条媒体是否有旧版缩略图索引。没有记录或查询不可用不代表无法生成缩略图。默认不读取素材内容。
- `status` 为 `ok` 表示当前只读检测完成，`partial` 表示有未识别或未完成的项目，请查看 `warnings`。两者都不能证明手机原生图集可写或能自动刷新，`write_test` 固定为 `not_run`。
- 默认 JSON 不含序列号、素材文件名、目录名或内容，仍含手机型号、版本和数量。双击启动会在本机终端显示目录名，分享时留意截图隐私。工具不会上传报告。

### 命令行

在项目根目录运行。Windows 便携包将下面的 `python3` 替换为 `.\runtime\python.exe`。

```sh
# 立即检测，终端也不显示目录名
python3 scripts/check_device.py

# 等待连接并在本机显示目录
python3 scripts/check_device.py --wait 180 --show-paths

# 可选。抽样读取首张图片前 64 KiB、首条视频前 4 MiB，内容仅留在内存
python3 scripts/check_device.py --sample-read

# 多设备时指定一台。指定报告路径时不会覆盖已有文件
python3 scripts/check_device.py --serial 设备序列号 --output my_report.json

# 运行模拟测试
python3 -m unittest discover -s tests -p test_device_probe.py -v
```

抽样耗时包含命令启动和 USB 传输开销，不能等同于持续播放速度或解码能力。命令行默认忽略模拟器及常见无线 ADB 设备。退出码 0 为完成，2 为部分结果或参数错误，1 为未完成，130 为用户停止。

### 连接排查

- 未检测到手机时检查数据线、USB 调试和手机解锁状态。可切换到“文件传输”模式，尝试直连电脑 USB 端口。Windows 如仍未识别，请检查设备管理器中的 Android ADB 驱动。
- 一直等待授权时查看手机弹窗，必要时重新插拔。设备离线或检测途中断开时，重新连接后再跑一次。
- 手机已连接但媒体查询失败时，先解锁并确认系统相册有本地素材。保留报告中的失败信息。无需给工具 Root 权限。
- 只读检测通过后，仍需另用测试素材验证新建图集、移动、原生相册刷新和撤销。

参考 [Android USB 调试说明](https://developer.android.com/tools/adb)、[Android 媒体存储](https://developer.android.com/training/data-storage/shared/media) 和 [Fastfetch 的 Android 系统识别逻辑](https://github.com/fastfetch-cli/fastfetch/blob/dev/src/detection/displayserver/displayserver_android.c)。
