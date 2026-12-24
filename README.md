# Texture Bridge

在 Photoshop 或 Krita 里画贴图，保存后回到 Blender 看效果。插件把 UV 线框放在独立参考层，回传时去掉参考线，保留分层文档和材质对原图像数据块的引用。

**[下载 v0.2.0](https://github.com/sygyzy-wdnmd/Texture-Bridge/releases/tag/v0.2.0)** · [安装与首次同步](#首次同步) · [实机测试记录](PROGRESS.md) · [版本变化](CHANGELOG.md) · [GPL-3.0-only](LICENSE)

![贴图往返流程示意。Blender 导出 UV，绘画端保存分层工程，插件校验并重载贴图。](docs/workflow.svg)

## 一次眼睛贴图修改

给角色瞳孔补一处高光，通常要隐藏 UV 参考线、导出透明 PNG、切回 Blender 再刷新。Texture Bridge 把这几步连在一起。用 Codex 辅助开发，插件运行时无需模型服务。

1. **保留分层文件。** 同一张贴图可以分别关联 PSD 和 KRA，自动同步只跟踪当前生效的编辑端。
2. **避免把 UV 烧进贴图。** Photoshop 从已保存的 PSD 副本导出。Krita 在 UV 隐藏时直接读取 KRA 合成图，UV 可见时在临时副本中隐藏参考层再渲染。
3. **先检查，再刷新。** 监听器等待文件变化稳定至少 0.8 秒。尺寸或透明通道异常时取消同步，Blender 里还有未保存的笔触时暂停更新。

> v0.2.0 将 Blender 图像指向联动目录中的导出 PNG。材质引用沿用原图像数据块，文件路径可能改变。请保留联动目录，先在工程副本上试用。

## 首次同步

实测环境为 Windows、Blender 5.1.2、Photoshop 25.0 和 Krita 5.3.5。任选一个绘画端即可。Photoshop 需要 Windows COM 注册，Krita 需要支持 PyQt5 的 Python 插件环境。

1. 在 [Releases](https://github.com/sygyzy-wdnmd/Texture-Bridge/releases/tag/v0.2.0) 下载 Blender ZIP。在 Blender「编辑 → 偏好设置 → 扩展」右上角选择「从磁盘安装」，选中 ZIP 并启用 Texture Bridge。
2. **使用 Krita 时**，另下载 Krita ZIP。解压后把 .desktop 文件和同名模块目录放进 Krita 资源目录的 `pykrita` 文件夹。可从「设置 → 管理资源 → 打开资源文件夹」定位。在「设置 → 配置 Krita → Python 插件管理器」启用 Texture Bridge，重启 Krita。
3. 保存测试工程，选中有 UV 的网格。在图像编辑器打开一张已保存、未打包的单张外部 PNG。按 N 打开「PS 联动」，选择编辑端，点「在 Photoshop 中编辑」或「在 Krita 中编辑」。
4. 在绘画层补一笔并保存 PSD 或 KRA。回到 Blender 点击「同步贴图」，检查笔触、透明区域和材质。确认无误后可开启「自动同步」，默认关闭。
5. 查看面板中的生效编辑端、最近成功时间和错误提示。请保留插件创建的顶层 UV 图层名称。更新 Krita 参考线时，用新导出的 UV PNG 替换该层内容并保留层名。

<details>
<summary>同步没有生效时，先检查这三项</summary>

- 面板显示 Krita 未连接时，检查扩展是否已启用并重启。便携版可手动指定程序和对应的资源目录，独立便携配置尚未完整验证。
- 两个编辑端都有关联时，确认保存的是当前生效的文件。手动同步读取磁盘上已保存的版本。
- 如果 Blender 还有未保存的绘制，请先另存保留笔触再决定采用哪一版。画布尺寸或透明通道不一致时，应先核对源文件。

</details>

## 两种 Krita 导出方式的耗时

| 贴图尺寸 | UV 隐藏，读取合成图 | UV 可见，副本重渲染 |
| --- | ---: | ---: |
| 1K | 0.31 秒 | 1.21 秒 |
| 2K | 0.36 秒 | 1.92 秒 |
| 4K | 0.55 秒 | 2.34 秒 |

每格为一次隔离测试，包含 Blender 解码和重载，不含监听等待。复杂分层工程可能短暂停顿。两列比较的是不同导出路径，不能据此推算手工流程的提效比例。[查看测试条件和限制](PROGRESS.md)

## 开发与验证

| 想了解的行为 | 代码入口 |
| --- | --- |
| 面板、关联和同步任务 | [panels.py](panels.py) · [operators.py](operators.py) |
| 连续保存与未保存保护 | [save_watcher.py](save_watcher.py) · [sync_manager.py](sync_manager.py) |
| UV 绘制与双端导出 | [uv_export.py](uv_export.py) · [Photoshop](photoshop_bridge.py) · [Krita](krita_bridge.py) · [Krita 扩展](krita_extension/) |

在仓库根目录运行以下命令。第二条需要 Blender 在 PATH 中，也可替换成实际可执行文件路径。

```powershell
python -B tests/test_krita_archive.py
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tests/blender_smoke.py
```

第一条用临时 KRA 样本验证合成图读取和重复参考层拦截。第二条验证注册、默认设置和合成图像的 Alpha。完整的 Photoshop / Krita 保存联动还需在对应软件中操作。UDIM、打包图像和多对象复杂材质不在已验证范围内。

[打包脚本](tools/build_release.py) 将两个源码 ZIP 与 SHA256SUMS.txt 写入空的 dist 目录。下载后可用 `Get-FileHash -Algorithm SHA256 *.zip` 对照清单。历史插件目录名为 `ps_texture_bridge`，兼容 0.1.x Photoshop 关联。

本项目源码及 v0.2.0 两个插件安装包采用 [GNU GPL v3.0 only](LICENSE)。[运行依赖与许可说明](THIRD_PARTY_NOTICES.md)
