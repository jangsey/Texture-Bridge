# Texture Bridge 0.2.0

Blender 5.1.x 的外部贴图编辑桥接插件，支持 Photoshop PSD 与 Krita KRA。内部插件目录保留为 ps_texture_bridge，0.1.x Photoshop 关联可继续使用。

当前为阶段性维护状态。后续根据实际使用反馈修复问题或更新功能。

## 已验证环境

Windows 环境，Blender 5.1.2、Photoshop 25.0、Krita 5.3.5。Photoshop 通过已注册的 Windows COM 联动；Krita 端需要支持 PyQt5 的 Python 插件环境。其他软件版本、非 Windows 系统和独立便携版尚未完整验收。

## 安装

1. 从私有仓库的 Releases 下载 Blender ZIP。打开 Blender 的「编辑 → 偏好设置 → 扩展」，在右上角菜单选择「从磁盘安装」，选中 Blender ZIP，然后启用 Texture Bridge。
2. 使用 Krita 时解压配套 Krita ZIP，把其中的 .desktop 文件和扩展模块目录一同复制到 Krita 资源目录的 pykrita 文件夹。可从 Krita 的「设置 → 管理资源 → 打开资源文件夹」定位该目录。
3. 在 Krita 的「设置 → 配置 Krita → Python 插件管理器」勾选 Texture Bridge，再重新启动 Krita。在 Blender 面板选择 Krita 后可查看连接状态。
4. 可使用 Release 中的 SHA256SUMS.txt 校验两个下载包。PowerShell 中使用 Get-FileHash，并将 SHA-256 与清单对应文件名的值比对。

## 开始使用

1. Blender 图像编辑器选择已保存、未打包的贴图，打开 N 面板的「PS 联动」分类。
2. 选择 Photoshop 或 Krita，点击对应的编辑按钮。Krita 可自动查找安装版，也可手动填写便携版目录或 krita.exe。
3. 在外部编辑器保存 PSD 或 KRA，再点「同步贴图」。需要随保存自动回传时，主动开启「自动同步」。
4. 每张贴图可分别保留 PSD 和 KRA。面板显示当前生效的编辑端、最近同步和错误；只有该编辑端参与自动监听。

## Krita 扩展

Krita 需要启用随插件提供的 Texture Bridge 扩展。安装后如果提示未连接，请在 Krita 的「设置 → 配置 Krita → Python 插件管理器」勾选 Texture Bridge 并重启 Krita。Blender 面板会显示是否连接。便携版若使用自定义资源目录，也需将 krita_extension 中的 .desktop 文件和模块目录复制到该资源目录的 pykrita 文件夹。

保留插件创建的顶层 UV 参考层名称。保存时 UV 隐藏，可直接提取合成图；UV 可见，由当前 Krita 扩展在临时副本中导出。手动同步读取已保存的版本。更新 UV 时，可把生成的 PNG 导入并替换该层内容，保留原层名。

重渲染会避开正在输入的时机，Krita 应用线程仍需处理临时文档。较大或有复杂图层的贴图可能有短暂停顿。希望减少等待时，可先隐藏 UV 再保存。

## 文件保护

同步校验 PNG、尺寸、Alpha 和图像状态。已有工程与旧导出文件保留，材质节点继续使用原 Blender 图像数据块。Blender 贴图有未保存绘画时暂停同步。当前支持已保存、未打包的单张外部贴图。

## 双端架构

- Blender 保存图像与编辑文档的关联、导出 UV、追踪文件保存，并在主线程验证和重载同一个图像数据块。
- Photoshop 通过 COM 与 ExtendScript 从已保存的 PSD 副本导出。Krita 使用本地临时任务目录。UV 可见的 KRA 由当前 Krita 扩展从副本导出，UV 隐藏时可直接读取已保存的合成图。
- 发布包只含两端源码，依赖说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 开发和维护

使用 Blender 后台运行 `tests/blender_smoke.py`，使用 Python 运行 `tests/test_krita_archive.py`。两者只生成临时样本。使用 `tools/build_release.py` 打包到忽略的 `dist/` 目录。稳定版本采用 `vMAJOR.MINOR.PATCH` 标签，同步维护 [CHANGELOG.md](CHANGELOG.md) 与 [PROGRESS.md](PROGRESS.md)。
