# 233 系统配置

从 1902.44 起，U1 的服务、屏幕和固件设置网页共用 `/home/lava/printer_data/config/extended/233.ini`。全新安装选用 233 屏幕并开启 MultiACE。自动测量管长也默认开启，开关仍在 MultiACE 网页的进退料设置中，保存在 `extended/ace.cfg` 的 `[ace] auto_bowden_length`。

从 PAXX 或旧版 233 升级时，首次启动读取旧的 `extended2.cfg`，导入已有选择。以后只读写 `233.ini`。明确选过原厂屏幕、关闭 MultiACE 或手动设置过管长的机器会保留这些选择。旧版固件的在线通道指向 PAXX，迁移时会关闭；升级 233 请使用 [233 发布页](https://github.com/446599/233/releases) 中对应的本地升级包。

日常升级请保留 `extended` 目录。耗材的材料、品牌和颜色可以在 MultiACE 网页或 233 触屏编辑，两者共用 `extended/multiace/slot_overrides.json`。重新安装、清除耗材记录或退出全部耗材都不是保存颜色所需的步骤。
