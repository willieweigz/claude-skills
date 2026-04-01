#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF 转 Markdown 增强版 v4
功能：
  - 自动检测 PDF 类型（文字型 or 扫描件）
  - 文字型：正确提取中文文本，智能识别标题层级，自动清除水印
  - 扫描件：使用 PaddleOCR 进行 OCR 识别（需安装 paddlepaddle paddleocr）
  - 生成格式美观的 Markdown + YAML frontmatter

依赖：
  pip install pymupdf
  pip install paddlepaddle paddleocr   # 仅扫描件需要
用法：
  python pdf_to_md.py                    # 转换目录下所有 PDF
  python pdf_to_md.py 文件1.pdf 文件2.pdf # 转换指定文件
"""

import os
import sys
import re
import html
from collections import Counter, defaultdict
from statistics import median

import fitz  # PyMuPDF


# ─────────────────────────────────────────────────────────────────
# 配置区（修改这里指向你的目录）
# ─────────────────────────────────────────────────────────────────
PDF_DIR = r"G:\力力工作室\52 尹烨·健康参考（年度日更）"
MD_DIR  = r"G:\力力工作室\52 尹烨·健康参考（年度日更）\md"

# 判断扫描件的阈值：每页平均可提取字符数低于此值 → 视为扫描件
SCAN_THRESHOLD = 50


# ─────────────────────────────────────────────────────────────────
# PDF 类型检测
# ─────────────────────────────────────────────────────────────────

def detect_pdf_type(doc: fitz.Document) -> str:
    """
    检测 PDF 类型。
    返回 'text'（文字型）或 'scan'（扫描件）。
    """
    total_chars = 0
    for page in doc:
        total_chars += len(page.get_text('text').strip())
    avg_chars = total_chars / len(doc) if len(doc) > 0 else 0
    return 'text' if avg_chars >= SCAN_THRESHOLD else 'scan'


# ─────────────────────────────────────────────────────────────────
# HTML 解析（文字型 PDF 使用）
# ─────────────────────────────────────────────────────────────────

def parse_html_page(raw_html: str, page_height: float) -> list[dict]:
    """
    解析页面 HTML，返回 span 列表。
    每个 span: {text, font_size, is_bold, top_abs (pt), left_abs (pt), rel_top}
    """
    spans = []
    for p_match in re.finditer(r'<p\s+style="([^"]*)">(.*?)</p>', raw_html, re.DOTALL):
        p_style = p_match.group(1)
        p_inner = p_match.group(2)

        top_m  = re.search(r'top:([\d.]+)pt', p_style)
        left_m = re.search(r'left:([\d.]+)pt', p_style)
        top_abs  = float(top_m.group(1))  if top_m  else 0.0
        left_abs = float(left_m.group(1)) if left_m else 0.0
        rel_top  = top_abs / page_height if page_height else 0.0

        is_bold = bool(re.search(r'<b>', p_inner))

        for span_match in re.finditer(r'<span\s+style="([^"]*)">(.*?)</span>', p_inner, re.DOTALL):
            s_style = span_match.group(1)
            s_inner = span_match.group(2)

            size_m    = re.search(r'font-size:([\d.]+)pt', s_style)
            font_size = float(size_m.group(1)) if size_m else 12.0

            text = html.unescape(s_inner)
            text = re.sub(r'<[^>]+>', '', text).strip()
            if not text:
                continue

            spans.append({
                'text':     text,
                'font_size': font_size,
                'is_bold':  is_bold,
                'top_abs':  top_abs,
                'left_abs': left_abs,
                'rel_top':  rel_top,
            })
    return spans


# ─────────────────────────────────────────────────────────────────
# 水印检测
# ─────────────────────────────────────────────────────────────────

def detect_watermarks(doc: fitz.Document) -> set[str]:
    """
    检测水印：在 >=60% 页面、相同相对位置（±0.02）、相同文字 → 水印。
    返回需要过滤的文字集合。
    """
    n = len(doc)
    if n < 2:
        return set()

    text_occurrences: dict[str, list] = defaultdict(list)
    for i in range(n):
        page = doc[i]
        raw_html = page.get_text('html')
        spans = parse_html_page(raw_html, page.rect.height)
        seen_in_page = set()
        for s in spans:
            key = s['text']
            if key not in seen_in_page:
                text_occurrences[key].append((i, s['rel_top']))
                seen_in_page.add(key)

    watermarks = set()
    threshold = max(2, n * 0.6)
    for text, occ in text_occurrences.items():
        if len(occ) < threshold:
            continue
        tops = [o[1] for o in occ]
        avg_top = sum(tops) / len(tops)
        spread  = max(tops) - min(tops)
        if spread < 0.05 and (avg_top < 0.15 or avg_top > 0.85):
            watermarks.add(text)

    return watermarks


# ─────────────────────────────────────────────────────────────────
# 字体角色判断
# ─────────────────────────────────────────────────────────────────

def build_size_role_map(all_spans: list[dict]) -> dict:
    """
    根据字体大小分布，推断各尺寸的语义角色。
    - 出现最频繁的尺寸 → body（正文）
    - 比正文大 ≥15% 的尺寸 → heading（按从大到小依次为 h1/h2/h3）
    """
    size_counter = Counter(round(s['font_size'], 1) for s in all_spans)
    body_size = size_counter.most_common(1)[0][0]

    heading_sizes = sorted(
        [sz for sz in size_counter if sz >= body_size * 1.15],
        reverse=True
    )

    role_map = {}
    heading_labels = ['h1', 'h2', 'h3']
    for i, sz in enumerate(heading_sizes):
        role_map[sz] = heading_labels[i] if i < len(heading_labels) else 'h3'

    for sz in size_counter:
        if sz not in role_map:
            role_map[sz] = 'body'

    return role_map, body_size


# ─────────────────────────────────────────────────────────────────
# 段落合并与 Markdown 生成
# ─────────────────────────────────────────────────────────────────

def group_into_paragraphs(spans: list[dict], role_map: dict, body_size: float) -> list[dict]:
    """
    将 spans 按语义角色和行间距合并为段落块。
    返回段落列表，每个段落: {role, text, top_abs}
    """
    if not spans:
        return []

    body_spans = [s for s in spans if role_map.get(round(s['font_size'], 1)) == 'body']
    if len(body_spans) >= 2:
        diffs = []
        for i in range(1, len(body_spans)):
            d = body_spans[i]['top_abs'] - body_spans[i-1]['top_abs']
            if 0 < d < 50:
                diffs.append(d)
        typical_line_h = median(diffs) if diffs else body_size * 1.5
    else:
        typical_line_h = body_size * 1.5

    para_gap = typical_line_h * 1.8

    paragraphs = []
    current_role = None
    current_texts = []
    current_top = None

    def flush():
        if current_texts:
            paragraphs.append({
                'role': current_role,
                'text': ''.join(current_texts),
                'top_abs': current_top,
            })

    for span in spans:
        sz_key = round(span['font_size'], 1)
        role   = role_map.get(sz_key, 'body')
        top    = span['top_abs']

        if role != 'body':
            flush()
            current_role  = None
            current_texts = []
            current_top   = None
            paragraphs.append({'role': role, 'text': span['text'], 'top_abs': top})
            continue

        if current_role == 'body' and current_top is not None:
            gap = top - current_top
            if gap > para_gap:
                flush()
                current_role  = 'body'
                current_texts = [span['text']]
                current_top   = top
            else:
                current_texts.append(span['text'])
                current_top = top
        else:
            flush()
            current_role  = 'body'
            current_texts = [span['text']]
            current_top   = top

    flush()
    return paragraphs


def paragraphs_to_markdown(paragraphs: list[dict]) -> str:
    """将段落块列表转为 Markdown 文本"""
    lines = []
    for para in paragraphs:
        role = para['role']
        text = para['text'].strip()
        if not text:
            continue
        if role == 'h1':
            lines.append(f'\n# {text}\n')
        elif role == 'h2':
            lines.append(f'\n## {text}\n')
        elif role == 'h3':
            lines.append(f'\n### {text}\n')
        else:
            lines.append(text)
            lines.append('')

    result = '\n'.join(lines)
    result = re.sub(r'\n{3,}', '\n\n', result)
    return result.strip()


# ─────────────────────────────────────────────────────────────────
# 后处理 & Frontmatter
# ─────────────────────────────────────────────────────────────────

def post_process(text: str) -> str:
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text


def add_frontmatter(title: str, source_file: str, tags: list[str] = None) -> str:
    if tags is None:
        tags = []
    tag_str = ', '.join(f'"{t}"' for t in tags) if tags else ''
    return f'---\ntitle: "{title}"\nsource: "{source_file}"\ntags: [{tag_str}]\n---\n\n'


# ─────────────────────────────────────────────────────────────────
# 文字型 PDF 转换
# ─────────────────────────────────────────────────────────────────

def convert_text_pdf(doc: fitz.Document, filename: str, md_path: str, tags: list[str] = None) -> bool:
    watermarks = detect_watermarks(doc)
    if watermarks:
        print(f'    检测到 {len(watermarks)} 处水印，已清除')

    all_spans = []
    page_offset = 0.0
    for page_num in range(len(doc)):
        page = doc[page_num]
        raw_html = page.get_text('html')
        spans = parse_html_page(raw_html, page.rect.height)
        spans = [s for s in spans if s['text'] not in watermarks]
        for s in spans:
            s['top_abs'] += page_offset
        if spans:
            page_offset = max(s['top_abs'] for s in spans) + 50
        all_spans.extend(spans)

    title = os.path.splitext(filename)[0]
    if not all_spans:
        md_content = add_frontmatter(title, filename, tags)
        md_content += f'# {title}\n\n（此 PDF 未提取到文本内容）\n'
    else:
        role_map, body_size = build_size_role_map(all_spans)
        paragraphs = group_into_paragraphs(all_spans, role_map, body_size)
        frontmatter = add_frontmatter(title, filename, tags)
        md_body = paragraphs_to_markdown(paragraphs)
        md_content = frontmatter + md_body

    md_content = post_process(md_content)
    os.makedirs(os.path.dirname(md_path), exist_ok=True)
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)
    return True


# ─────────────────────────────────────────────────────────────────
# 扫描件 OCR 转换（PaddleOCR）
# ─────────────────────────────────────────────────────────────────

def convert_scan_pdf(doc: fitz.Document, filename: str, md_path: str, tags: list[str] = None) -> bool:
    try:
        from paddleocr import PaddleOCR
    except ImportError:
        print('  错误：检测到扫描件，但未安装 PaddleOCR')
        print('  请运行：pip install paddlepaddle paddleocr')
        return False

    ocr = PaddleOCR(use_angle_cls=True, lang='ch', show_log=False)
    all_lines = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        # 2x 放大提高 OCR 识别精度
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        img_bytes = pix.tobytes('png')

        result = ocr.ocr(img_bytes, cls=True)
        if result and result[0]:
            for line in result[0]:
                text = line[1][0].strip()
                if text:
                    all_lines.append(text)

        print(f'    OCR 第 {page_num + 1}/{len(doc)} 页完成')

    title = os.path.splitext(filename)[0]
    frontmatter = add_frontmatter(title, filename, tags)
    md_body = '\n\n'.join(all_lines) if all_lines else '（OCR 未识别到文字内容）'
    md_content = post_process(frontmatter + md_body)

    os.makedirs(os.path.dirname(md_path), exist_ok=True)
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_content)
    return True


# ─────────────────────────────────────────────────────────────────
# 核心转换入口（自动判断类型）
# ─────────────────────────────────────────────────────────────────

def convert_pdf_to_md(pdf_path: str, md_path: str, tags: list[str] = None) -> bool:
    filename = os.path.basename(pdf_path)
    print(f'  转换: {filename}')

    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f'  错误：无法打开 PDF — {e}')
        return False

    pdf_type = detect_pdf_type(doc)
    print(f'    类型: {"文字型" if pdf_type == "text" else "扫描件（将使用 OCR）"}')

    try:
        if pdf_type == 'text':
            ok = convert_text_pdf(doc, filename, md_path, tags)
        else:
            ok = convert_scan_pdf(doc, filename, md_path, tags)
    except Exception as e:
        print(f'  错误：转换失败 — {e}')
        ok = False
    finally:
        doc.close()

    if ok:
        print(f'  完成: {os.path.basename(md_path)}')
    return ok


# ─────────────────────────────────────────────────────────────────
# 批量转换
# ─────────────────────────────────────────────────────────────────

def batch_convert(pdf_dir: str, md_dir: str,
                  specific_files: list[str] = None,
                  tags: list[str] = None,
                  overwrite: bool = False):
    os.makedirs(md_dir, exist_ok=True)

    if specific_files:
        pdf_files = [f for f in specific_files if f.lower().endswith('.pdf')]
    else:
        pdf_files = sorted(f for f in os.listdir(pdf_dir) if f.lower().endswith('.pdf'))

    if not pdf_files:
        print('没有找到 PDF 文件')
        return

    print(f'找到 {len(pdf_files)} 个 PDF，开始转换…')
    print('─' * 60)

    success = fail = skipped = 0
    for pdf_file in pdf_files:
        pdf_path = os.path.join(pdf_dir, pdf_file)
        md_file  = os.path.splitext(pdf_file)[0] + '.md'
        md_path  = os.path.join(md_dir, md_file)

        if not overwrite and os.path.exists(md_path):
            print(f'  跳过（已存在）: {md_file}')
            skipped += 1
            continue

        if convert_pdf_to_md(pdf_path, md_path, tags=tags):
            success += 1
        else:
            fail += 1

    print('─' * 60)
    print(f'完成：成功 {success}，失败 {fail}，跳过 {skipped}')


# ─────────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    if len(sys.argv) > 1:
        batch_convert(PDF_DIR, MD_DIR, specific_files=sys.argv[1:], overwrite=True)
    else:
        batch_convert(PDF_DIR, MD_DIR, overwrite=True)
