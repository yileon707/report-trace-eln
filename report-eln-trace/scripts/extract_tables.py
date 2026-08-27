#!/usr/bin/env python3
"""
Extract structured table data from CB1025 report DOCX.

v2.2: Uses docx_table_parser for OOXML-native structural extraction.
  - `structure` field: authoritative physical + logical table structure
    (gridSpan, vMerge, inheritance, header paths, runs, formatting).
  - `data` field: derived 2D string array for backward compatibility.
    **This is a secondary artefact — prefer `structure` for new consumers.**
  - `rows_count` / `cols_count`: physical grid dimensions.
  - All existing fields (table_number, title, chapter_path, eln_numbers,
    pdf_files) preserved unchanged from v2.1.

Usage:
  python extract_tables.py <docx_path> [--mapping data/mapping.json] [--output all_tables.json]
"""

import json
import sys
import os
from pathlib import Path

try:
    import docx
except ImportError:
    print("ERROR: python-docx not installed. Run: pip install python-docx")
    sys.exit(1)

# Import the new structural parser
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from docx_table_parser import parse_table


def extract_tables(docx_path: str, mapping_path: str, output_path: str):
    """Main extraction logic — now with structural parsing."""

    # ── Resolve mapping path ────────────────────────────────────────────
    script_dir = Path(__file__).resolve().parent
    skill_root = script_dir.parent

    if not os.path.isabs(mapping_path):
        # Try CWD first (eln_mapper.py outputs here), then skill root
        cwd_path = Path.cwd() / mapping_path
        if cwd_path.exists():
            mapping_path = str(cwd_path)
        else:
            mapping_path = str(skill_root / mapping_path)

    with open(mapping_path, 'r', encoding='utf-8') as f:
        mapping = json.load(f)

    # ── Load DOCX ──────────────────────────────────────────────────────
    doc = docx.Document(docx_path)
    total_docx_tables = len(doc.tables)

    # ── Extract each mapped table ──────────────────────────────────────
    results = []

    for m in mapping:
        tn = m.get('table_number')
        tidx = m.get('table_index', m.get('table_raw_idx'))

        if tn is None or tidx is None:
            continue

        if tidx >= total_docx_tables:
            print(f"  WARNING Table {tn}: idx={tidx} out of range "
                  f"(total tables={total_docx_tables})")
            continue

        table = doc.tables[tidx]

        # ── Structural parse ────────────────────────────────────────────
        structure = parse_table(table)

        # ── Build output record ─────────────────────────────────────────
        record = {
            'table_number': tn,
            'docx_index': tidx,
            'title': m.get('title', ''),
            'chapter_path': m.get('chapter_path', ''),
            'eln_numbers': m.get('eln_numbers', []),

            # Grid dimensions
            'rows_count': len(structure['physical_rows']),
            'cols_count': structure['grid_column_count'],

            # ── PRIMARY: full structural output ────────────────────────
            'structure': structure,

            # ── BACKWARD COMPAT: 2D string array from logical grid ─────
            'data': structure.get('data_2d_compat', []),
        }

        results.append(record)

    # ── Write output ───────────────────────────────────────────────────
    if not os.path.isabs(output_path):
        output_path = os.path.join(os.getcwd(), output_path)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    # ── Summary ────────────────────────────────────────────────────────
    print(f"Extracted {len(results)} tables -> {output_path}")
    print(f"  DOCX tables: {total_docx_tables}, Mapped audit tables: {len(results)}")
    print()

    # Stats
    with_structure = sum(1 for r in results
                         if 'structure' in r
                         and any(pc['grid_span'] > 1
                                for row in r['structure']['physical_rows']
                                for pc in row))
    with_vmerge = sum(1 for r in results
                      if 'structure' in r
                      and any(pc['v_merge'] is not None
                             for row in r['structure']['physical_rows']
                             for pc in row))
    total_inherited = sum(
        sum(1 for row in r['structure']['logical_grid'] for lc in row
            if lc['is_inherited'])
        for r in results if 'structure' in r
    )

    print(f"  Tables with gridSpan:  {with_structure}")
    print(f"  Tables with vMerge:    {with_vmerge}")
    print(f"  Total inherited cells: {total_inherited}")

    # Per-table summary
    for r in results:
        if 'structure' not in r:
            continue
        if not (4 <= (r['table_number'] or 0) <= 84):
            continue
        st = r['structure']
        header = st['header_row_count']
        data_rows = len(st.get('data_2d_compat', []))
        gs = any(pc['grid_span'] > 1 for row in st['physical_rows'] for pc in row)
        vm = any(pc['v_merge'] is not None for row in st['physical_rows'] for pc in row)
        markers = []
        if gs: markers.append('GS')
        if vm: markers.append('VM')
        marker_str = f" [{','.join(markers)}]" if markers else ""
        title_short = r['title'][:50] if r['title'] else '(no title)'
        print(f"   Table {r['table_number']:2d}: {title_short}{marker_str} | "
              f"{len(st['physical_rows'])}r x {st['grid_column_count']}c | "
              f"hdr={header} data={data_rows}r")

    return results


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(
        description='Extract CB1025 DOCX tables with structural parsing (v2.2)')
    parser.add_argument('docx_path', help='Path to report DOCX file')
    parser.add_argument('--mapping', default='mapping.json',
                        help='Path to mapping.json (generated by eln_mapper.py in Step 0a)')
    parser.add_argument('--output', default='all_tables.json',
                        help='Output JSON path')
    args = parser.parse_args()

    extract_tables(args.docx_path, args.mapping, args.output)
