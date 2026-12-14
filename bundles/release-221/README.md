# 221.1 整机包构建记录

[版本清单](../../233-firmware.json)记录各输入摘要。port.sh、integrate.py 和 layer.py 记录 207.1 首次移植流程，extruder_220.py 是随系统分发的 233 适配层。历史移植脚本依赖外部工作目录和当时的输入，不能从空目录直接生成固件。

本次使用 209.1 集成镜像和原厂 2.2.0.262。在隔离的 ARM64 构建容器中，将二者用 scripts/helpers/unpack_firmware.sh 分别展开至 /build/prev 和 /build/stock。将 prev/rk-unpacked/rootfs.img 用 unsquashfs 解至 /build/port。/build 下需有 scripts 和已编译的 tools。

将本目录放在 /w/src，创建 /w/assets，挂载屏幕归档至 /sc/screen-221.tar.gz。用 bash /w/src/build.sh 更新版本、屏幕和缺省映射初始化逻辑，打包后回拆并执行 test.sh。该脚本只在容器内使用。保留旧版 233 服务及上游 MultiACE 归档。完整构建依赖未随源码分发的中间镜像、字体和工具。成品及校验清单见 Release 附件。
