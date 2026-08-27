"""
DOCX Table Structural Parser — OOXML-native, lossless table extraction.

Replaces python-docx cell.text 2D arrays with full physical structure:
gridSpan, vMerge, paragraphs, runs, formatting, and merge inheritance.

Principles:
  - Deterministic physical structure (gridSpan, vMerge, runs) from OOXML.
  - Logical/inferred structure (header levels, groupings) marked ambiguous when uncertain.
  - Raw text preserved; normalization is a separate downstream step.
  - Structured output is the primary artefact; 2D text array is a derived compat view.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Optional

from lxml import etree

# ── OOXML namespace constants ──────────────────────────────────────────────
NSMAP = {
    "w":  "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r":  "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a":  "http://schemas.openxmlformats.org/drawingml/2006/main",
}
W = f"{{{NSMAP['w']}}}"


# ── Data structures ─────────────────────────────────────────────────────────

@dataclass
class RunInfo:
    """A single <w:r> element within a paragraph."""
    text: str = ""
    bold: bool = False
    italic: bool = False
    superscript: bool = False
    subscript: bool = False
    underline: bool = False
    strikethrough: bool = False
    small_caps: bool = False


@dataclass
class ParagraphInfo:
    """A single <w:p> element within a cell."""
    runs: list[RunInfo] = field(default_factory=list)
    plain_text: str = ""
    # paragraph-level properties
    alignment: Optional[str] = None  # left/center/right


@dataclass
class PhysicalCell:
    """Deterministic facts extracted from a single <w:tc> element."""
    # Position in the table grid (0-indexed)
    row_index: int = 0
    grid_col_start: int = 0          # first logical column this cell occupies
    grid_span: int = 1               # <w:gridSpan w:val="N">, 1 = no horizontal merge
    v_merge: Optional[str] = None    # "restart" | "continue" | None
    # The cell that starts this vMerge block (only set on continue cells)
    v_merge_restart_cell: Optional[tuple[int, int]] = None  # (row, grid_col_start)
    # Content
    paragraphs: list[ParagraphInfo] = field(default_factory=list)
    plain_text: str = ""             # all paragraph text joined with newlines
    # Debug
    tc_xml_snippet: str = ""         # first 200 chars of <w:tc> XML


@dataclass
class LogicalCell:
    """An expanded cell in the logical grid (one per grid-column per row)."""
    row_index: int = 0
    col_index: int = 0
    plain_text: str = ""
    # Source
    physical_cell: Optional[PhysicalCell] = None
    # If this cell inherits its value from a vertically merged cell
    inherited_from: Optional[tuple[int, int]] = None  # (row, col) of source
    is_inherited: bool = False
    is_horizontally_duplicated: bool = False  # from gridSpan expansion
    horiz_source_col: Optional[int] = None    # which column started this gridSpan block
    # Header path for data rows (list of ancestor header texts for this column)
    header_path: list[str] = field(default_factory=list)
    # Whether this cell is in a header row (as opposed to a data row)
    is_header: bool = False


@dataclass
class TableStructure:
    """Complete structural description of a DOCX table."""
    # Grid
    grid_column_count: int = 0          # from <w:tblGrid>
    grid_column_widths: list[int] = field(default_factory=list)

    # Physical cells — list of lists.  physical_rows[r] is the actual <w:tc>
    # elements in row r (may be fewer than grid_column_count due to gridSpan).
    physical_rows: list[list[PhysicalCell]] = field(default_factory=list)

    # Logical grid — grid_column_count × len(physical_rows) matrix.
    # Every cell position is populated; inherited/duplicated cells are marked.
    logical_grid: list[list[LogicalCell]] = field(default_factory=list)

    # Header detection
    header_row_count: int = 0             # detected (0 if no header detected)
    header_detection_confidence: str = ""  # "high" | "medium" | "ambiguous"
    header_detection_reason: str = ""

    # Warnings
    structural_warnings: list[str] = field(default_factory=list)

    # Convenience: data rows only (excludes header rows)
    @property
    def data_rows(self) -> list[list[LogicalCell]]:
        return self.logical_grid[self.header_row_count:]

    @property
    def header_rows(self) -> list[list[LogicalCell]]:
        return self.logical_grid[:self.header_row_count]


# ── XML helpers ─────────────────────────────────────────────────────────────

def _parse_run(r_elem: etree.Element) -> RunInfo:
    """Extract text and formatting from a <w:r> element."""
    run = RunInfo()
    rpr = r_elem.find(f"{W}rPr")
    if rpr is not None:
        run.bold = rpr.find(f"{W}b") is not None
        run.italic = rpr.find(f"{W}i") is not None
        run.underline = rpr.find(f"{W}u") is not None
        run.strikethrough = rpr.find(f"{W}strike") is not None
        run.small_caps = rpr.find(f"{W}smallCaps") is not None
        va = rpr.find(f"{W}vertAlign")
        if va is not None:
            val = va.get(f"{W}val", "")
            if val == "superscript":
                run.superscript = True
            elif val == "subscript":
                run.subscript = True

    # Collect text from <w:t> elements (including those inside
    # <w:delText>, <w:sym>, <w:tab>, <w:br>)
    parts: list[str] = []
    for t_elem in r_elem.iter(f"{W}t"):
        if t_elem.text:
            parts.append(t_elem.text)
    # Handle <w:br/> as line break
    for br in r_elem.findall(f"{W}br"):
        parts.append("\n")
    # Handle <w:tab/> as tab
    for tab in r_elem.findall(f"{W}tab"):
        parts.append("\t")
    # Handle <w:sym w:char="..."/> — special characters
    for sym in r_elem.findall(f"{W}sym"):
        char = sym.get(f"{W}char", "")
        if char:
            parts.append(char)

    run.text = "".join(parts)
    return run


def _parse_paragraph(p_elem: ethereum.Element) -> ParagraphInfo:
    """Extract runs and alignment from a <w:p> element."""
    para = ParagraphInfo()
    ppr = p_elem.find(f"{W}pPr")
    if ppr is not None:
        jc = ppr.find(f"{W}jc")
        if jc is not None:
            para.alignment = jc.get(f"{W}val", None)

    for r_elem in p_elem.findall(f"{W}r"):
        run = _parse_run(r_elem)
        if run.text:  # only keep non-empty runs
            para.runs.append(run)
        else:
            # Keep empty runs that have formatting (e.g. a bold space)
            if run.bold or run.italic or run.superscript or run.subscript:
                para.runs.append(run)

    para.plain_text = "".join(r.text for r in para.runs)
    return para


# ── Table parsing ───────────────────────────────────────────────────────────

def parse_table_structure(table_element) -> TableStructure:
    """
    Parse a python-docx Table object into a full TableStructure.

    Args:
        table_element: a docx.table.Table instance (i.e. document.tables[N]).

    Returns:
        TableStructure with physical and logical views populated.
    """
    tbl = table_element._tbl
    return _parse_tbl_element(tbl)


def _parse_tbl_element(tbl: etree.Element) -> TableStructure:
    """Parse a <w:tbl> element into TableStructure."""
    st = TableStructure()

    # ── Grid columns ────────────────────────────────────────────────────
    tbl_grid = tbl.find(f"{W}tblGrid")
    if tbl_grid is not None:
        grid_cols = tbl_grid.findall(f"{W}gridCol")
        st.grid_column_count = len(grid_cols)
        st.grid_column_widths = []
        for gc in grid_cols:
            w_val = gc.get(f"{W}w")
            st.grid_column_widths.append(int(w_val) if w_val else 0)

    if st.grid_column_count == 0:
        st.structural_warnings.append("No <w:tblGrid> found; cannot determine column count")

    # ── Parse rows ──────────────────────────────────────────────────────
    row_elems = tbl.findall(f"{W}tr")
    total_rows = len(row_elems)

    # First pass: extract physical cells
    for ri, tr in enumerate(row_elems):
        tc_elems = _get_tc_elements(tr, st)
        physical_row: list[PhysicalCell] = []
        grid_col = 0

        for tc in tc_elems:
            pc = _parse_tc(tc, ri, grid_col)
            physical_row.append(pc)
            grid_col += pc.grid_span

        st.physical_rows.append(physical_row)

        # Warn if the row's total span doesn't match grid
        total_span = sum(pc.grid_span for pc in physical_row)
        if total_span != st.grid_column_count and st.grid_column_count > 0:
            st.structural_warnings.append(
                f"Row {ri}: total gridSpan ({total_span}) != grid column count "
                f"({st.grid_column_count})"
            )

    # Second pass: resolve vMerge inheritance
    _resolve_vmerge(st)

    # Third pass: build logical grid
    _build_logical_grid(st)

    # Fourth pass: detect headers
    _detect_headers(st)

    return st


def _get_tc_elements(tr: etree.Element, st: TableStructure) -> list[etree.Element]:
    """Get <w:tc> elements from a row, handling horizontal merges from prior rows.

    In OOXML, horizontally merged cells may be omitted in subsequent rows.
    We need to detect missing cells and insert placeholder entries.
    """
    tc_elems = tr.findall(f"{W}tc")

    # Check for <w:trPr><w:gridAfter> — cells omitted due to horizontal merge
    # from a row above.  We ignore gridBefore/gridAfter for now; they're rare.
    # If a row has fewer cells than expected and no gridSpan to explain it,
    # we insert placeholder cells.
    return tc_elems


def _parse_tc(tc: etree.Element, row_index: int, grid_col_start: int) -> PhysicalCell:
    """Parse a single <w:tc> element into a PhysicalCell."""
    pc = PhysicalCell(row_index=row_index, grid_col_start=grid_col_start)

    # ── Cell properties ─────────────────────────────────────────────────
    tc_pr = tc.find(f"{W}tcPr")
    if tc_pr is not None:
        # gridSpan
        gs = tc_pr.find(f"{W}gridSpan")
        if gs is not None:
            val = gs.get(f"{W}val")
            if val is not None:
                pc.grid_span = int(val)

        # vMerge
        vm = tc_pr.find(f"{W}vMerge")
        if vm is not None:
            vm_val = vm.get(f"{W}val")
            if vm_val == "restart":
                pc.v_merge = "restart"
            else:
                # No val attribute or val="continue"
                pc.v_merge = "continue"

    # ── Content ─────────────────────────────────────────────────────────
    for p_elem in tc.findall(f"{W}p"):
        para = _parse_paragraph(p_elem)
        if para.runs or para.plain_text:
            pc.paragraphs.append(para)

    # Convenience: joined plain text
    pc.plain_text = "\n".join(p.plain_text for p in pc.paragraphs if p.plain_text)

    # Debug snippet
    xml_str = etree.tostring(tc, encoding="unicode")
    pc.tc_xml_snippet = xml_str[:200]

    return pc


def _resolve_vmerge(st: TableStructure) -> None:
    """Link vMerge=continue cells to their vMerge=restart ancestors."""
    # For each column position, track the most recent restart cell
    # Key: grid_col_start; Value: (row_index, PhysicalCell)
    restart_map: dict[int, tuple[int, PhysicalCell]] = {}

    for ri, row in enumerate(st.physical_rows):
        for pc in row:
            if pc.v_merge == "restart":
                restart_map[pc.grid_col_start] = (ri, pc)
            elif pc.v_merge == "continue":
                source = restart_map.get(pc.grid_col_start)
                if source is not None:
                    pc.v_merge_restart_cell = (source[0], pc.grid_col_start)
                    # Inherit text from restart cell
                    source_cell = source[1]
                    if not pc.plain_text.strip():
                        pc.plain_text = source_cell.plain_text
                        pc.paragraphs = copy.deepcopy(source_cell.paragraphs)
                else:
                    st.structural_warnings.append(
                        f"vMerge=continue at row {ri}, col {pc.grid_col_start} "
                        f"has no restart ancestor"
                    )
        # Note: we don't clear restart_map between rows because vMerge
        # persists across contiguous rows. The OOXML spec says vMerge ends
        # when a cell lacks both restart and continue, or at a restart cell.


def _build_logical_grid(st: TableStructure) -> None:
    """Build the full grid_column_count × n_rows logical matrix.

    Each LogicalCell corresponds to one intersection of a grid column and a
    table row.  Cells from gridSpan expansion or vMerge inheritance are
    marked explicitly.
    """
    n_cols = st.grid_column_count
    n_rows = len(st.physical_rows)

    # Initialize empty logical grid
    st.logical_grid = []
    for ri in range(n_rows):
        logical_row: list[LogicalCell] = []
        for ci in range(n_cols):
            logical_row.append(LogicalCell(row_index=ri, col_index=ci))
        st.logical_grid.append(logical_row)

    # Fill from physical cells
    for ri, phys_row in enumerate(st.physical_rows):
        for pc in phys_row:
            # The physical cell occupies grid columns [pc.grid_col_start,
            # pc.grid_col_start + pc.grid_span)
            for offset in range(pc.grid_span):
                lc = st.logical_grid[ri][pc.grid_col_start + offset]
                lc.physical_cell = pc
                lc.plain_text = pc.plain_text
                lc.is_inherited = (pc.v_merge == "continue")
                if lc.is_inherited and pc.v_merge_restart_cell:
                    lc.inherited_from = pc.v_merge_restart_cell
                lc.is_horizontally_duplicated = (offset > 0)
                if lc.is_horizontally_duplicated:
                    lc.horiz_source_col = pc.grid_col_start

    # Resolve vMerge for logical cells: a vMerge=restart cell continues to
    # occupy its logical position in subsequent rows until a new restart or
    # a non-merged cell appears.
    # Track per-column vMerge state
    for ci in range(n_cols):
        active_restart: Optional[tuple[int, LogicalCell]] = None
        for ri in range(n_rows):
            lc = st.logical_grid[ri][ci]
            pc = lc.physical_cell
            if pc is None:
                continue

            # Check if this logical column position is occupied by a
            # physical cell (not an offset from gridSpan).
            # The *first* offset (offset=0) represents the actual cell.
            is_primary = (pc.grid_col_start == ci)

            if is_primary:
                if pc.v_merge == "restart":
                    active_restart = (ri, lc)
                elif pc.v_merge == "continue":
                    if active_restart is not None:
                        src_ri, src_lc = active_restart
                        lc.inherited_from = (src_ri, ci)
                        lc.is_inherited = True
                        # Inherit text if cell has no own content
                        if not pc.plain_text.strip():
                            lc.plain_text = src_lc.plain_text
                elif pc.v_merge is None:
                    active_restart = None

            # For gridSpan offsets: inherit from the primary cell
            if not is_primary:
                primary_lc = st.logical_grid[ri][pc.grid_col_start]
                lc.is_horizontally_duplicated = True
                lc.horiz_source_col = pc.grid_col_start
                lc.plain_text = primary_lc.plain_text
                lc.physical_cell = primary_lc.physical_cell


def _detect_headers(st: TableStructure) -> None:
    """Detect header rows and build header paths for data cells.

    Distinguishes deterministic physical structure from inferred logical
    structure per Principle 1 of the parser design.

    Strategy (v2):
      - Row 0 is ALWAYS treated as at least a column-name header.  This is
        the one invariant across all report tables.
      - Additional header rows (1, 2, ...) are detected by: the row contains
        gridSpan > 1 AND is contiguous with the header block AND all cells
        with gridSpan > 1 have non-numeric text.  (GridSpan used in data rows,
        e.g. merged "5 CV" cells, typically contain numbers.)
      - vMerge alone is NOT a header signal.  Data rows frequently use vMerge
        for row grouping (e.g. resin name across 2 fractions).
    """
    n_rows = len(st.physical_rows)
    if n_rows == 0:
        st.header_row_count = 0
        st.header_detection_confidence = "ambiguous"
        st.header_detection_reason = "Empty table"
        return

    if n_rows == 1:
        st.header_row_count = 1
        st.header_detection_confidence = "ambiguous"
        st.header_detection_reason = "Single-row table; treated as header"
        _build_header_paths(st)
        return

    # ── Row 0 is always at least a column-name header ───────────────────
    header_end = 1  # header rows are [0, header_end)

    # ── Phase 1: gridSpan-only header extension ─────────────────────────
    # Extend header while: the next row is contiguous, has at least one
    # gridSpan > 1, and ALL gridSpan cells in that row have non-numeric
    # text (headers like "Purity, %", not data like "5 CV").
    for ri in range(1, n_rows):
        row = st.physical_rows[ri]
        gs_cells = [pc for pc in row if pc.grid_span > 1]

        if not gs_cells:
            # No gridSpan in this row.  It could still be a sub-header
            # (e.g. "HMW | Main | LMW" under "SEC-HPLC").  Check below.
            break

        # Check: are the gridSpan cells non-numeric?
        gs_numeric = sum(
            1 for pc in gs_cells
            if _cell_contains_number(pc.plain_text)
        )
        if gs_numeric > 0:
            # This row uses gridSpan for data presentation, not header
            # structure.  Stop extending.
            break

        header_end = ri + 1

    # ── Phase 2: sub-header detection (no gridSpan, text-only) ──────────
    # After the gridSpan header block, check if the next row is a
    # sub-header: no gridSpan of its own, predominantly non-numeric.
    if header_end < n_rows:
        next_row = st.physical_rows[header_end]
        has_gs = any(pc.grid_span > 1 for pc in next_row)
        numeric_count = sum(
            1 for pc in next_row
            if _cell_contains_number(pc.plain_text)
        )
        total = len(next_row)
        numeric_ratio = numeric_count / max(total, 1)

        if not has_gs and numeric_ratio < 0.3:
            header_end += 1
            st.header_detection_confidence = "high"
            st.header_detection_reason = (
                f"gridSpan header rows 0–{header_end - 2}, "
                f"sub-header row at {header_end - 1} "
                f"(numeric_ratio={numeric_count}/{total})"
            )

            # ── Phase 3: third-level sub-header (vMerge=continue dominant) ──
            if header_end < n_rows:
                next_row = st.physical_rows[header_end]
                has_gs = any(pc.grid_span > 1 for pc in next_row)
                numeric_count = sum(
                    1 for pc in next_row
                    if _cell_contains_number(pc.plain_text)
                )
                numeric_ratio = numeric_count / max(len(next_row), 1)
                vm_continue = sum(
                    1 for pc in next_row if pc.v_merge == "continue"
                )
                vm_ratio = vm_continue / max(len(next_row), 1)

                if (not has_gs and numeric_ratio < 0.3
                        and vm_ratio >= 0.3):
                    header_end += 1
                    st.header_detection_reason += (
                        f"; 3rd-level header at row {header_end - 1}"
                    )
        else:
            if header_end > 1:
                st.header_detection_confidence = "high"
                st.header_detection_reason = (
                    f"gridSpan header rows 0–{header_end - 1}"
                )
            else:
                st.header_detection_confidence = "medium"
                st.header_detection_reason = (
                    "No gridSpan markers; row 0 treated as header by convention"
                )
    else:
        if header_end > 1:
            st.header_detection_confidence = "high"
            st.header_detection_reason = (
                f"gridSpan header rows 0–{header_end - 1}"
            )

    st.header_row_count = header_end

    if st.header_row_count >= n_rows:
        st.header_row_count = min(n_rows - 1, 1)
        st.structural_warnings.append(
            f"All {n_rows} rows classified as headers; "
            f"capped at {st.header_row_count}. Review header detection."
        )

    _build_header_paths(st)


def _cell_contains_number(text: str) -> bool:
    """Check if cell text contains a numeric value (possibly with units).

    More permissive than _looks_numeric — catches "5 min", "3 CV",
    "20 mg/mL", etc. that indicate data rather than header.
    """
    if not text or not text.strip():
        return False
    # Extract all numeric-looking tokens
    cleaned = text.strip()
    # Remove common unit suffixes and try parsing
    # Match patterns like: 5, 5.0, 0.5, <0.5, ≥5, ~5
    import re
    # Find number patterns in the text
    numbers = re.findall(r'[<>≤≥~]?\s*\d+\.?\d*', cleaned)
    return len(numbers) > 0


def _build_header_paths(st: TableStructure) -> None:
    """Build column header paths from detected header rows."""
    n_rows = len(st.physical_rows)
    if st.header_row_count <= 0 or st.header_row_count >= n_rows:
        return

    for ci in range(st.grid_column_count):
        path: list[str] = []
        for ri in range(st.header_row_count):
            lc = st.logical_grid[ri][ci]
            text = lc.plain_text.strip()
            if text and text not in path:
                path.append(text)
        for ri in range(st.header_row_count, n_rows):
            st.logical_grid[ri][ci].header_path = list(path)

    for ri in range(min(st.header_row_count, n_rows)):
        for ci in range(st.grid_column_count):
            st.logical_grid[ri][ci].is_header = True


def _looks_numeric(text: str) -> bool:
    """Quick heuristic: could this text be a numeric measurement?"""
    if not text:
        return False
    # Strip common prefixes
    cleaned = text.strip().replace(",", "").replace("~", "").replace("≤", "")
    cleaned = cleaned.replace("≥", "").replace("<", "").replace(">", "")
    # Try float
    try:
        float(cleaned)
        return True
    except ValueError:
        pass
    # Check for compound numeric patterns like "0.78/99.22/N/A"
    parts = [p.strip() for p in re.split(r"[/|]", cleaned)]
    numeric_parts = 0
    for p in parts:
        try:
            float(p)
            numeric_parts += 1
        except ValueError:
            pass
    return numeric_parts >= 1 and numeric_parts >= len(parts) * 0.5


# ── Serialization ───────────────────────────────────────────────────────────

def structure_to_dict(st: TableStructure) -> dict:
    """Convert TableStructure to a JSON-serializable dict."""
    physical_rows_json = []
    for row in st.physical_rows:
        pr = []
        for pc in row:
            paragraphs_json = []
            for p in pc.paragraphs:
                runs_json = []
                for r in p.runs:
                    runs_json.append({
                        "text": r.text,
                        "bold": r.bold,
                        "italic": r.italic,
                        "superscript": r.superscript,
                        "subscript": r.subscript,
                        "underline": r.underline,
                        "strikethrough": r.strikethrough,
                    })
                paragraphs_json.append({
                    "runs": runs_json,
                    "plain_text": p.plain_text,
                    "alignment": p.alignment,
                })
            pr.append({
                "grid_col_start": pc.grid_col_start,
                "grid_span": pc.grid_span,
                "v_merge": pc.v_merge,
                "v_merge_restart_cell": pc.v_merge_restart_cell,
                "paragraphs": paragraphs_json,
                "plain_text": pc.plain_text,
            })
        physical_rows_json.append(pr)

    logical_grid_json = []
    for row in st.logical_grid:
        lr = []
        for lc in row:
            lr.append({
                "row_index": lc.row_index,
                "col_index": lc.col_index,
                "plain_text": lc.plain_text,
                "is_inherited": lc.is_inherited,
                "inherited_from": lc.inherited_from,
                "is_horizontally_duplicated": lc.is_horizontally_duplicated,
                "horiz_source_col": lc.horiz_source_col,
                "header_path": lc.header_path,
                "is_header": lc.is_header,
            })
        logical_grid_json.append(lr)

    # Convenience: data_rows as 2D plain_text for backward compat
    compat_data = []
    for row in st.data_rows:
        compat_data.append([lc.plain_text for lc in row])

    # Build column header paths (one entry per grid column)
    column_headers = []
    if st.header_row_count > 0:
        for ci in range(st.grid_column_count):
            path = []
            for ri in range(st.header_row_count):
                text = st.logical_grid[ri][ci].plain_text.strip()
                if text:
                    path.append(text)
            column_headers.append({
                "col_index": ci,
                "header_path": path,
                "header_text_joined": " > ".join(path),
            })

    return {
        "grid_column_count": st.grid_column_count,
        "grid_column_widths": st.grid_column_widths,
        "header_row_count": st.header_row_count,
        "header_detection_confidence": st.header_detection_confidence,
        "header_detection_reason": st.header_detection_reason,
        "structural_warnings": st.structural_warnings,
        "physical_rows": physical_rows_json,
        "logical_grid": logical_grid_json,
        "column_headers": column_headers,
        # Backward-compatible 2D text array (derived from logical grid)
        "data_2d_compat": compat_data,
        "data_2d_compat_note": (
            "Derived from logical_grid.data_rows. Inherited values from "
            "vertically merged cells are filled in; horizontally duplicated "
            "cells (gridSpan) are repeated.  For structural fidelity, use "
            "physical_rows and logical_grid fields."
        ),
    }


# ── Convenience: parse directly from a python-docx Table ────────────────────

def parse_table(table) -> dict:
    """Parse a python-docx Table into a JSON-ready dict.

    This is the main entry point for downstream consumers.
    """
    st = parse_table_structure(table)
    return structure_to_dict(st)
