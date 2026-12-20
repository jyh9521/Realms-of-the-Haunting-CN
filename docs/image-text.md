# 图片文字

逐项清单在 `locales/zh-CN/images.json`，每项有编号、所在文件、处理方式和保留原文的理由。`tools/check_project.py` 会核对清单与译文是否一一对应。

| 类别 | 已重画 | 译文 | 绘制工具 |
|---|---|---|---|
| 文档页、地图、剪报（DBASE300） | 49 张 | `pages/pages.json` | `page_render.py`、`page_layout.py` |
| 物品旋转特写（DBASE300） | 4 段 | `closeups/closeups.json` | `closeups.py` |
| 关卡贴图（ROTH/M） | 28 处，共 32 张贴图 | `textures/textures.json` | `textures.py` |
| 章节标题、“囚徒”标题、开场文字（DATA/GDV） | 23 处，共 22 段视频 | `films/films.json` | `film_text.py` |

保留原文的有三种：认不出的潦草旁注和涂鸦，AGLA、RIP、五芒星字母这类符号或缩写，签名和游戏标志。剪报贴图的正文只有 1 至 2 像素高，是版面纹理，只重画了标题。

还没决定或没处理的在清单里标为 `undetermined`，主要是过场视频，见[已知问题](KNOWN_ISSUES.md)。

## 查看方式

- 关卡贴图：六个 DAS 文件的静态贴图全部看过，带动画的看首帧
- 物品特写：134 段看过首帧和中间帧，有文字的 6 段逐帧看
- 文档页和图标：全部按原尺寸看过
- 过场视频：`GAUL01`、`EPILOGUE` 看过出现文字的镜头，其余每段抽 8 帧

## 图像格式

- 精灵图（ICONS.ALL、DBASE200、DBASE300 文档页）：首字节是标志（位 0 为 RLE，位 1 为无调色板，位 2 为多 8 字节文件头），+4 宽，+6 高，+8 起是数据。RLE 中小于 0xF1 的字节是一个像素，否则是重复次数加 0xF0，后跟像素值。ICONS.ALL 开头是偏移和长度表
- DBASE200 中标志为 0x1E 的是武器动画：+4 宽，+6 高，+8 帧数，每帧按行记录起点和长度
- DBASE300 物品特写：普通 GDV 视频，按非正方形像素绘制，纵向拉伸 1.2 倍才是真实比例
- DBASE100 物品记录：+0x08 是特写在 DBASE300 中的偏移除以 8，+0x0C 是图标在 DBASE200 中的偏移除以 8，+0x10 是名称在 DBASE400 中的偏移
- 关卡贴图 DAS：未压缩的 8 位索引图，按列存放

```powershell
python tools/imgscan.py "<游戏目录>/DATA" locales/zh-CN/catalog.json work/img
```

这条命令导出物品特写、图标和文档页的总览图。
