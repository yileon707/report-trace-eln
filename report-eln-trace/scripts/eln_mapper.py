"""
ELN Mapping Engine — 从 DOCX 自动推导章节/表格 → ELN 映射关系。

两阶段算法：
  阶段一：遍历段落，维护章节栈 + 识别 ELN 声明 → 章节→ELN 字典
  阶段二：遍历表格，快照章节位置 + 两级分配 → 表格→ELN

输入：
  - docx_path: 报告 DOCX 文件路径
  - config: LLM 推理产出的配置 JSON

输出：mapping.json（list 格式，extract_tables.py 原生兼容）
  [{table_index, table_number, title, chapter_path, eln_numbers, rule}]

Usage:
  python eln_mapper.py <docx_path> --config config.json --output mapping.json
"""

import json
import re
import sys
from collections import defaultdict

try:
    from docx import Document
except ImportError:
    print("ERROR: python-docx not installed. Run: pip install python-docx")
    sys.exit(1)


def normalize_text(text: str) -> str:
    """Normalize text for ELN matching."""
    text = text.replace('–', '-').replace('—', '-').replace('－', '-')
    text = text.replace('（', '(').replace('）', ')')
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def normalize_title_for_match(text: str) -> str:
    """Normalize table titles for TOC/caption matching."""
    text = normalize_text(text)
    text = re.sub(r'^Table\s+\d+\s+', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\t\d+$', '', text)
    return re.sub(r'\s+', '', text).lower()


def parse_explicit_table_number(text: str):
    """Parse explicit `Table N ...` prefix when present."""
    normalized = normalize_text(text)
    normalized = re.sub(r'[\t ]+\d+$', '', normalized)
    match = re.match(r'^Table\s+(\d+)\s+(.+?)$', normalized, re.IGNORECASE)
    if not match:
        return None, text.strip()
    return int(match.group(1)), match.group(2).strip()


def build_caption_number_lookup(doc, table_caption_styles):
    """
    Resolve report-visible table numbers for caption paragraphs.

    Priority:
    1. Explicit `Table N ...` in the caption itself
    2. Match caption title against table entries in the table-of-contents
    """
    toc_entries = []
    caption_paragraphs = []

    for para in doc.paragraphs:
        style = para.style.name if para.style else ''
        text = para.text.strip()
        if not text:
            continue
        explicit_number, explicit_title = parse_explicit_table_number(text)
        if style.lower().startswith('toc') and explicit_number is not None:
            toc_entries.append({
                'table_number': explicit_number,
                'title': explicit_title,
                'normalized_title': normalize_title_for_match(explicit_title),
            })
        if style in table_caption_styles:
            caption_paragraphs.append(para)

    toc_cursor = 0
    caption_lookup = {}

    for para in caption_paragraphs:
        raw_text = para.text.strip()
        explicit_number, explicit_title = parse_explicit_table_number(raw_text)
        title = explicit_title.strip()
        table_number = explicit_number

        if table_number is None:
            normalized_title = normalize_title_for_match(title)
            matched_idx = None
            for idx in range(toc_cursor, len(toc_entries)):
                if toc_entries[idx]['normalized_title'] == normalized_title:
                    matched_idx = idx
                    break
            if matched_idx is not None:
                table_number = toc_entries[matched_idx]['table_number']
                toc_cursor = matched_idx + 1

        caption_lookup[para._element] = {
            'title': title,
            'table_number': table_number,
        }

    return caption_lookup


def build_mapping(docx_path: str, config: dict) -> list:
    """Execute two-phase mapping algorithm. Returns list of table entries."""
    doc = Document(docx_path)

    # ── Parse config ──
    heading_pattern = re.compile(config['heading_pattern'])
    body_styles = config.get('body_styles', [])
    table_caption_styles = config.get('table_caption_styles', [])
    exclude_styles = config.get('exclude_styles', [])
    eln_regex = re.compile(config['eln_number_regex'], re.IGNORECASE)
    eln_keywords = config.get('eln_keywords', [])

    def extract_level(style_name: str) -> int:
        m = re.search(config['level_extraction'], style_name)
        return int(m.group(1)) if m else 99

    # ── Phase 1: Build chapter → ELN dictionary ──
    chapter_stack = []
    chapter_to_eln = defaultdict(list)
    caption_lookup = build_caption_number_lookup(doc, table_caption_styles)

    for para in doc.paragraphs:
        style = para.style.name if para.style else ''
        text = para.text.strip()
        if style in exclude_styles:
            continue
        if heading_pattern.match(style):
            level = extract_level(style)
            while chapter_stack and chapter_stack[-1][0] >= level:
                chapter_stack.pop()
            chapter_stack.append((level, text))
            continue
        if not text or style not in body_styles:
            continue
        norm = normalize_text(text)
        has_keyword = not eln_keywords or any(
            kw.lower() in norm.lower() for kw in eln_keywords
        )
        eln_ids = eln_regex.findall(norm)
        if has_keyword and eln_ids:
            l2 = next((t for l, t in chapter_stack if l == 2), None)
            l3 = next((t for l, t in chapter_stack if l == 3), None)
            if l2 and l3:
                for eid in eln_ids:
                    if eid not in chapter_to_eln[(l2, l3)]:
                        chapter_to_eln[(l2, l3)].append(eid)

    # ── Phase 2: Assign ELN to tables ──
    chapter_stack = []
    results = []
    last_caption = None

    def assign_eln(l2, l3):
        if l2 and l3 and (l2, l3) in chapter_to_eln:
            return sorted(chapter_to_eln[(l2, l3)]), 'direct'
        if l2:
            inherited = sorted(set(
                e for (cl2, _), elns in chapter_to_eln.items()
                if cl2 == l2 for e in elns
            ))
            if inherited:
                return inherited, 'inherit'
        return [], 'none'

    def get_full_path():
        return ' > '.join(t for _, t in chapter_stack)

    def parse_table_caption(text: str):
        """Extract normalized caption title without a report table prefix."""
        _, title = parse_explicit_table_number(text.strip())
        return title.strip()

    table_idx = 0
    for element in doc.element.body:
        tag = element.tag.split('}')[-1] if '}' in element.tag else element.tag

        if tag == 'p':
            for para in doc.paragraphs:
                if para._element is element:
                    style = para.style.name if para.style else ''
                    text = para.text.strip()
                    if style in exclude_styles:
                        break
                    if heading_pattern.match(style):
                        level = extract_level(style)
                        while chapter_stack and chapter_stack[-1][0] >= level:
                            chapter_stack.pop()
                        chapter_stack.append((level, text))
                        break
                    if style in table_caption_styles:
                        caption_info = caption_lookup.get(para._element, {})
                        last_caption = {
                            'title': parse_table_caption(caption_info.get('title', text)),
                            'table_number': caption_info.get('table_number'),
                            'raw_text': text,
                        }
                    break

        if tag == 'tbl':
            l2 = next((t for l, t in chapter_stack if l == 2), None)
            l3 = next((t for l, t in chapter_stack if l == 3), None)
            path = get_full_path()
            elns, rule = assign_eln(l2, l3)
            title = last_caption['title'] if last_caption else ''
            table_number = last_caption['table_number'] if last_caption else None

            if last_caption and table_number is None:
                raise ValueError(
                    f"Unable to resolve report-visible table number for caption: {last_caption['raw_text']!r}"
                )

            results.append({
                'table_index': table_idx,
                'table_number': table_number,
                'title': title,
                'chapter_path': path,
                'eln_numbers': elns,
                'rule': rule
            })
            table_idx += 1
            last_caption = None

    return results


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='ELN Mapping Engine')
    parser.add_argument('docx_path', help='Path to report DOCX')
    parser.add_argument('--config', required=True, help='LLM-inferred config JSON')
    parser.add_argument('--output', default='mapping.json', help='Output mapping file')
    args = parser.parse_args()

    with open(args.config, 'r', encoding='utf-8') as f:
        config = json.load(f)

    result = build_mapping(args.docx_path, config)

    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    tables_with_eln = sum(1 for t in result if t['eln_numbers'])
    chapters = len(set(
        (t['chapter_path'].split(' > ')[1] if ' > ' in t['chapter_path'] else '')
        for t in result if t['eln_numbers']
    ))
    print(f'Mapping generated: {len(result)} tables ({tables_with_eln} with ELN) → {args.output}')
