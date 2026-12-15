# U1 223.1 整机包构建记录

使用 [222.1 的整机升级包](https://github.com/446599/233/releases/tag/v2.2.0-233-222.1) 与原厂 2.2.0.262 进行打包和比对。具体摘要见 [版本清单](../../233-firmware.json)。只替换屏幕和配套版本信息，沿用 222.1 的 Hub 初始化和 233 服务。

在隔离的 ARM64 Linux 容器里准备 /build/scripts 和编译好的 /build/tools。把本目录挂到 /w/src，创建可写的 /w/assets，将 [屏幕构建产物](../233-ui-plugin/screen/) 置于 /sc/screen-223.tar.gz。在 /build 运行以下命令，将两个输入展开至全新目录。

~~~sh
scripts/helpers/unpack_firmware.sh /fw/U1_233_2.2.0-233-222.1_upgrade.bin prev
scripts/helpers/unpack_firmware.sh /stock.bin stock
unsquashfs -no-progress -d port prev/rk-unpacked/rootfs.img
bash /w/src/build.sh
~~~

build.sh 固定了发布包输入的校验值，重新编译产生不同的二进制时需要重新核对这些值。脚本重新打包后回拆，与原厂逐一比对启动和 MCU 文件，再运行 test.sh 进行 chroot 安装验证。容器工具链、字体、原厂输入和中间产物需另备。安装测试不覆盖真实打印机启动、运动和附件供电。
