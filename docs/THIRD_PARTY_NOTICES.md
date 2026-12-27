# 素材整理助手 v0.4.0 第三方组件与版权声明

本应用使用 Qt for Python、Qt、FFmpeg、libheif 和 libde265 等动态库。你可以依照各自的许可获取源码、修改、替换、重新链接并运行修改后的库，也可以为调试这些修改进行必要的逆向工程。项目自定义许可中的打包、分发和销售限制不限制这些权利。第三方作品的版权归各自权利人所有。

## 许可与源码

进入「关于 → 使用协议」可离线选择声明、许可全文和源码地址。Windows 文件位于 docs 目录，Mac 文件位于应用包 Contents/Resources/docs 目录。Windows 的 Python 及 Pillow 原文另见 runtime/LICENSE.txt 和 runtime/pillow-12.3.0.dist-info/licenses/LICENSE。

发布时请将 MaterialsOrganize-ThirdParty-Sources.zip 与同版本的应用包一同发布，供用户免费获取，校验值在 SHA256SUMS.txt。源码包内含上游源码压缩包、本声明、许可全文及 sources.json。也可按 sources.json 中的 HTTPS 地址分别下载，用对应 SHA-256 核验。如需报告缺失文件，请通过项目 Issues 联系维护者。

项目地址 https://github.com/JellyDang/materials_organize

Windows 独立启动器包含与便携版一致的 ZIP。启动器由项目自有 C 代码编译，调用系统的 tar.exe 解压。Mac DMG 内的应用与 Mac 更新包一致。Zig、ds-store、mac-alias 和 pefile 仅用于构建或检查，不需要用户另行安装。

## 组件清单

- PySide6、Shiboken 和 Qt 6.11.3，© The Qt Company Ltd. 和 Qt 贡献者。所用模块采用 LGPLv3。包括 Qt Base、SVG、Image Formats、Multimedia、Multimedia Widgets 和相关插件。许可见 LGPLv3.txt、GPLv3.txt，Qt 所含其他第三方代码及署名见 Qt-attributions.txt。未使用 Qt PDF 或 Qt Virtual Keyboard。
- FFmpeg 7.1.5，© FFmpeg developers。Qt 随附的共享库采用 LGPL 2.1 或更高版本，见 LGPLv2.1.txt 及 FFmpeg.txt。应用使用 libavcodec、libavformat、libavutil、libswscale 和 libswresample 播放并提取视频首帧。未更改这些库的源码。
- pi-heif 1.4.0，© 2021–2023 Pillow-Heif contributors，Python 代码使用 BSD-3-Clause，详见 pi-heif.txt。预编译包声明为 LGPLv3。其上游 LICENSES_bundled.txt 列出的底层库版本较旧，请按以下实际构建版本查找源码。
- libheif 1.23.0，© 2017–2020 Struktur AG、2017–2026 Dirk Farin 等。libde265 在 Mac 为 1.1.0，在 Windows 为 1.1.1，© 2013–2014 Struktur AG、2013–2026 Dirk Farin 等。库按 LGPLv3 提供。见 libheif.txt、libde265.txt、LGPLv3.txt 及 GPLv3.txt。用 HEVC 解码器读取 HEIC 图像，未随包分发 x265 编码器。
- Pillow 12.3.0 及其随附库采用各自的许可。Mac 见 Pillow-macOS.txt，Windows 见上述 runtime 目录。
- CPython，© Python Software Foundation。Mac 3.12.14 见 Python-macOS.txt，Windows 3.14.11 见 runtime/LICENSE.txt。Mac 还使用 PyInstaller 6.22.3 的引导程序，见 PyInstaller.txt 的引导程序例外和 GPLv2.txt。
- Windows 的 MinGW-w64、winpthreads、libgcc 和 libstdc++ 相关声明见 MinGW-runtime.txt 和 GPLv3.txt。Microsoft 运行库沿用上游发行包，适用微软的运行库条款。
- Android Debug Bridge 1.0.41（Platform-Tools 35.0.2），© The Android Open Source Project，Apache License 2.0。以独立进程运行。Mac 包内含 adb，Windows 包内含 adb.exe、AdbWinApi.dll 和 AdbWinUsbApi.dll。保留对应平台未删改的 ADB-NOTICE.txt，其中也列有未随应用提供的 SDK 工具。USB 后端使用的 libusb 见 LGPLv2.1.txt 及组件源码中的 COPYING、NOTICE。
- 演示照片来源见 assets/photos.txt，遵循 https://unsplash.com/license 。软件包含由独立 JPEG 小组完成的工作（This software is based in part on the work of the Independent JPEG Group）。

## 修改和替换库

1. 退出应用，保留原安装包及完整副本。在测试副本中替换与当前平台、CPU 和动态库接口兼容的库。Windows 在 runtime/PySide6、runtime/shiboken6 和 runtime 下，Mac 在 Contents/Frameworks 下，包括 PySide6/Qt/lib 和 pi_heif/.dylibs。保持文件名、相对路径及链接关系。
2. Mac 修改后需要对测试副本中的嵌套组件和应用重新签名。本地开发测试可在终端使用 codesign --force --deep --sign - "/完整路径/素材整理助手.app"。请仅对自己检查过的测试副本操作。
3. 可在测试副本执行自检。Windows 在解压目录运行 runtime\python.exe main.py --self-test，Mac 运行应用内的 Contents/MacOS/素材整理助手 --self-test。自检使用隔离的临时素材。也可参照仓库 README 从源码重建，并用自行构建的库替换对应版本。更新应用时请保留自己的改动。
4. 组件源码包提供 Qt 分模块源码、pyside-setup、FFmpeg、pi-heif、libheif、两版 libde265 及 Pillow。各组件的构建文件和说明在相应压缩包中。HEIC 只需启用 libde265 解码，构建 libheif 时禁用 x265。应用未给上述 LGPL 库打源码补丁。

## 手机连接组件

ADB 文件直接取自 https://dl.google.com/android/repository/platform-tools_r35.0.2-darwin.zip 和 https://dl.google.com/android/repository/platform-tools_r35.0.2-win.zip ，不修改二进制文件。原包和各文件校验值见 scripts/bundle_adb.py 和 scripts/bridge.py。SDK 条款见 https://developer.android.com/studio/terms 第 3.4、3.5 节。应用不包含完整 SDK、fastboot 或 USB 驱动。

组件源码包内含 AOSP 同名版本标签 platform-tools-35.0.2 的 packages/modules/adb、external/libusb、development/host/windows/usb 和构建清单 manifest。Gitiles 每次下载会改变时间戳。sources.json 中标为 gitiles-tar-v1 的条目使用 scripts/release.py 的 normalize_aosp 去掉 gzip 封装并将文件时间归零后校验。发布包内的 .tar 可直接核对。

可按 https://source.android.com/docs/setup/download 的说明使用 repo init -u https://android.googlesource.com/platform/manifest -b platform-tools-35.0.2 和 repo sync 获取相应构建树。修改 external/libusb 后，按 Android.bp 及目标主机配置重建 adb。可在源码版 scripts/check_device.py 传 --adb 路径，或从源码运行桌面端，将自建 adb 放入项目 platform-tools 目录进行替换测试。重新打包时请在测试副本中同步更新脚本的校验值和组件清单。Windows 便携版从 runtime/adb 校验并复制到用户数据目录后运行，Mac 运行 Contents/Helpers/adb。

## Qt 附带的 FFmpeg 构建参数

从两端发布库的配置字符串读取。重建时可将编译器和本机依赖目录调整为自己的路径。

macOS arm64

    --disable-programs --disable-doc --disable-debug --enable-network --disable-lzma --enable-pic --disable-vulkan --disable-v4l2-m2m --disable-decoder=truemotion1 --disable-avdevice --disable-avfilter --enable-shared --disable-static --prefix=/usr/local/FFmpeg-n7.1.5 --enable-cross-compile --arch=arm64 --cc='clang -arch arm64'

Windows x64

    --disable-programs --disable-doc --disable-debug --enable-network --disable-lzma --enable-pic --disable-vulkan --disable-v4l2-m2m --disable-decoder=truemotion1 --disable-avdevice --disable-avfilter --enable-zlib --extra-cflags='-IC:/zlib-1.3.1/build/amd64' --extra-ldflags='-LIBPATH:C:/zlib-1.3.1/build/amd64' --toolchain=msvc --enable-shared --disable-static
