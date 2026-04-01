---
name: pdf2md
description: 将 PDF 文件批量转换为格式美观的 Markdown 文件。功能包括：自动识别标题层级（按字体大小）、段落智能合并、自动检测并清除页眉页脚水印、生成 YAML frontmatter、自动识别扫描件并使用 OCR 提取文字。转换脚本已内置，依赖 PyMuPDF（pip install pymupdf），OCR 功能额外需要 PaddleOCR。触发场景：用户说 "/pdf2md"、"转换PDF"、"把PDF转成MD"、"PDF转Markdown"、"批量转换PDF"时使用。
---

# pdf2md · PDF 转 Markdown

## 依赖

```bash
# 基础依赖（文字型 PDF）
pip install pymupdf

# OCR 依赖（扫描件 PDF，可选）
pip install paddlepaddle paddleocr
```

## 工作流程

### 1. 收集参数

向用户确认以下参数（有默认值可直接用）：

| 参数 | 说明 | 示例 |
|------|------|------|
| `PDF_DIR` | PDF 所在目录（必填） | `G:\力力工作室\52 尹烨` |
| `MD_DIR` | MD 输出目录（默认：PDF_DIR 下的 `md` 子文件夹） | `G:\力力工作室\52 尹烨\md` |
| `tags` | YAML frontmatter 标签（可选） | `["健康", "尹烨"]` |
| `overwrite` | 是否覆盖已存在的 MD（默认 False） | True / False |

### 2. 修改脚本配置并执行

脚本位于：`C:\Users\jd\.claude\skills\pdf2md\scripts\pdf_to_md.py`

用 Edit 工具修改脚本顶部配置区的 `PDF_DIR`、`MD_DIR`，然后执行：

```bash
python "C:/Users/jd/.claude/skills/pdf2md/scripts/pdf_to_md.py"
```

或者直接用 `-c` 传参方式调用，避免修改脚本：

```bash
python - <<'EOF'
import sys
sys.argv = ['pdf_to_md.py']

# 覆盖配置
import importlib.util, types
spec = importlib.util.spec_from_file_location(
    "pdf_to_md",
    r"C:\Users\jd\.claude\skills\pdf2md\scripts\pdf_to_md.py"
)
mod = importlib.util.load_from_spec(spec)   # 不执行 __main__
spec.loader.exec_module(mod)

mod.batch_convert(
    pdf_dir=r"<PDF_DIR>",
    md_dir=r"<MD_DIR>",
    tags=["<tag1>", "<tag2>"],
    overwrite=False
)
EOF
```

**推荐方式**：直接用 Bash 调用 Python 一行命令：

```bash
python -c "
import sys; sys.path.insert(0, r'C:\Users\jd\.claude\skills\pdf2md\scripts')
from pdf_to_md import batch_convert
batch_convert(
    pdf_dir=r'<PDF_DIR>',
    md_dir=r'<MD_DIR>',
    tags=['<tag1>'],
    overwrite=False
)
"
```

### 3. 汇报结果

转换完成后告知用户：成功 / 失败 / 跳过数量，以及 MD 输出目录路径。

## 转换效果说明

- **标题**：字体比正文大 ≥15% → `# 一级标题`，依次类推
- **段落**：行间距超过 1.8 倍行高处自动分段，不加段首缩进
- **水印清除**：出现在 ≥60% 页面、相同相对位置的重复文字会被过滤
- **Frontmatter**：自动写入 title、source、tags

## 注意事项

- 脚本会自动检测 PDF 类型（文字型 or 扫描件），分别用不同方式转换
- 判断标准：每页平均可提取字符数 < 50 → 判定为扫描件，自动切换 OCR
- OCR 模式使用 PaddleOCR（中文识别）；如未安装会提示错误信息
- 如遇段落合并不理想，可调整脚本中 `para_gap = typical_line_h * 1.8` 的倍数
