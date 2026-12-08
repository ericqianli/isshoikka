# 插花照片扩展成正方形：本地 Mac 工具

这个包包含脚本 `square_extend.py`、原图 `full_resolution_original.jpeg`、桌面光照参考 `table_lighting_reference.png` 和依赖列表。参考文件只用于确定新桌面的整体明暗；新增区域的墙面纹理、木纹都从原始照片的原分辨率像素取样。定稿版保留原本看起来自然的两处阳光三角形。

## 第一次运行（Mac 终端）

1. 解压下载的 ZIP，打开“终端”，输入 `cd `（后面有一个空格），把解压出的 `ikebana_square_tool` 文件夹拖进终端，再按回车。
2. 依次运行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python square_extend.py full_resolution_original.jpeg final_square.png
```

脚本会生成 **5683 × 5683** 的 PNG，并保持超过 **10 MB**。如果本地使用的是包内原图和参考文件，在本次制作环境中生成的文件与选定定稿版的 SHA-256 完全一致：

```text
7889e30ba35b30c1b51c7a597926656158daac5156a82f3cb78ae8a46a0f0f85
```

下次打开终端，在文件夹中运行 `source .venv/bin/activate`，再执行脚本即可。脚本使用 Pillow、NumPy 和 SciPy；Mac 本地不需要 AI 模型或 API。

## 处理下一张类似照片

准备一张纵向原图，以及一张展示期望的正方形构图与桌面光照的参考图（1024 × 1024 等小图也可以）。它应和原图是同一场景、同一摆设，墙面与桌面位置大致相同。然后运行：

```bash
python square_extend.py /path/to/new_photo.jpg /path/to/new_square.png --guide /path/to/square_guide.png
```

脚本默认适合相近的 3:4 画幅、墙面和木桌的构图。桌子高度不同时，可按**原图像素行号**调整三处位置：

```bash
python square_extend.py new_photo.jpg new_square.png \
  --guide square_guide.png \
  --table-top 4763 --front-lip 5460 --front-bottom 5592
```

这些数值是当前 4262 × 5683 照片的基准；其他尺寸不指定时会按比例缩放。也可用 `--left-wood-x` 和 `--right-wood-x` 更改用于扩展的原图木纹位置。使用 `python square_extend.py --help` 查看所有选项。另一张照片的桌面角度、阴影和主体位置可能不同，生成后应检查两侧接缝和桌边，必要时调整参数或参考图。这个预设不保证自动处理完全不同的场景。

## 处理过程和以后复用的要点

1. 输出边长等于原图高度，原图居中。中间的大部分像素直接复制，允许接缝附近作局部融合。
2. 墙面：从原图同方向取未经缩放的纹理，分离缓慢变化的光照并向两侧延伸，避免明显的竖向接缝。
3. 桌面：从原图取原尺寸木纹；检测桌板上沿、前板亮边和下沿，逐列校正透视比例，使三条线自然续接。
4. 后沿：从未遮挡的原图部分拟合浅曲线，只重映射两侧新增桌面的上段，让它沿原图的曲线延伸。
5. 最后用 PNG 输出并检查像素尺寸及文件大小。参考图只影响桌面新增部分的缓慢明暗变化，绝不把参考图的小尺寸木纹放大成成品纹理。

定稿选择是 **`Flower_arrangement_square_5683px_all_edges_curved.png`**。去除阳光三角形的后续试验版没有纳入本工具。
