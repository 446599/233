# 233 Screen 221

本目录的 service.py、status_model.py 和 web/ 来自整机包内的 233 服务。安装时由 S59u1-ui-plugin 启动。install/hub.json 是四口 Hub 的默认物理路径，插件按路径确认插口。

屏幕单独构建需要 Git、Docker、Python 3、Node.js、C++17 和 Noto Sans CJK SC 可变字体。先取回 [固定屏幕源码](https://github.com/446599/233/tree/4edbd50feb36e47d072b5cd4e516b9792b8b4ea9)，再按[屏幕构建与测试说明](screen/)操作。CJK_VF 可指定字体的本地路径。请使用完整 Git 仓库，GitHub 源码压缩包不含屏幕固定提交的历史。
