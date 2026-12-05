# 运行依赖与许可证记录

| 运行依赖 | 使用方式 | 上游说明 |
| --- | --- | --- |
| Blender Python API | 使用 Blender 自带的 bpy，未打包 Blender | [Blender FAQ](https://www.blender.org/support/faq/) |
| Krita Python API | 在已安装的 Krita 中加载扩展，未打包 Krita | [Krita 许可证](https://krita.org/en/about/license/) |
| PyQt5 | 使用 Krita 运行环境中的 Qt Python 绑定，未打包 PyQt5 或 Qt | [Riverbank PyQt 许可证](https://www.riverbankcomputing.com/software/pyqt/) |
| Python 标准库 | 使用宿主应用提供的 Python，未打包 Python | [Python 许可证](https://docs.python.org/3/license.html) |
| Adobe Photoshop 和 Windows COM | 通过本机软件提供的 COM 和 ExtendScript 接口通信，未打包 Adobe 软件、SDK 或 Windows 组件 | [Adobe Photoshop 脚本参考](https://github.com/Adobe-CEP/CEP-Resources/tree/master/Documentation/Product%20specific%20Documentation/Photoshop%20Scripting) |

当前仓库未发现随附的第三方源码或运行时。发布包只包含两端的项目源码。Blender 和 Krita 上游均说明，通过其应用 API 实现的插件对外分发时须考虑 GPL 要求；PyQt 同时提供 GPL v3 和商业许可。

本仓库及 Release 用于私有备份和维护。项目暂未指定对外开源许可。公开仓库、公开附件或向外部人员分发前，请重新确认上游条款及许可证选择。
