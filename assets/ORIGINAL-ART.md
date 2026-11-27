# 原创素材说明

本项目的雪花图标、雪人、帽子、围巾、手套、煤炭表情、胡萝卜、树枝、扫帚、烟斗、松树、树饰、礼物、彩灯、推雪车、便签界面均由本项目使用矢量路径、渐变和几何图形绘制。没有下载、挪用或临摹任何第三方精灵、截图、壁纸、品牌图案。运行时绘画在 `src/snowdesktop/decorations.py`、`ui_panel.py`、`overlay.py`，图标另提供原创 SVG。

字体使用系统已有字体，并未复制或分发字体文件。没有音频素材。所依赖的 PySide6、python-xlib、Pillow、numpy 分别遵循各自的上游许可；本说明不替代上游许可。

`snow-desktop.ico` 是本项目原创冬日图标，延续 `snowflake.svg` 的深蓝底、六臂雪晶与金色中心。使用 `generate_icon.py` 中的 Pillow 几何绘图生成，可在项目根目录运行 `.venv/bin/python assets/generate_icon.py` 重建。包含 16、24、32、48、64、128、256 px 帧；16/32 px 单独简化枝杈，未使用第三方图像或商标。
