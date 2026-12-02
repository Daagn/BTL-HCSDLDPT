"""
export_report_docx.py - Tạo báo cáo Phần IV hoàn chỉnh dạng Microsoft Word (.docx) chuẩn học thuật.

Tính năng:
- Sinh sơ đồ khối hệ thống sắc nét dạng PNG (results/fig_00_system_architecture.png) thay thế Mermaid.
- Sinh công thức toán học chuẩn LaTeX/STIX 300 DPI nhúng trực tiếp vào Word (không vỡ ký tự).
- Trình bày chuẩn báo cáo đại học Việt Nam: A4, Times New Roman 13pt, bảng chuẩn lặp tiêu đề,
  đầy đủ 6 hình minh họa, 10 bảng số liệu thật, Phụ lục A (Checklist IV-08) và Phụ lục B (Demo Phần V).
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent
RESULTS_DIR = PROJECT_ROOT / "results"
REPORT_DIR = PROJECT_ROOT / "report"


# ---------------------------------------------------------------------------
# 1. Sinh Sơ đồ khối hệ thống (Hình 4.1) & Công thức toán học 300 DPI
# ---------------------------------------------------------------------------

def generate_architecture_diagram(out_path: Path):
    """Vẽ sơ đồ khối kiến trúc hệ thống tìm kiếm tiếng chim Top-5 sắc nét."""
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    fig, ax = plt.subplots(figsize=(12.2, 7.1))
    ax.set_xlim(0, 12.6)
    ax.set_ylim(0, 7.6)
    ax.axis("off")

    def draw_box(x, y, w, h, title, body, fc="#eff6ff", ec="#1d4ed8", title_color="#1e3a8a", title_size=9.6, body_size=8.3):
        box = FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.08,rounding_size=0.14",
            facecolor=fc, edgecolor=ec, linewidth=1.6,
        )
        ax.add_patch(box)
        if body:
            ax.text(x + w / 2, y + h * 0.67, title, ha="center", va="center",
                    fontsize=title_size, fontweight="bold", color=title_color)
            ax.text(x + w / 2, y + h * 0.28, body, ha="center", va="center",
                    fontsize=body_size, color="#1f2937", linespacing=1.28)
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center",
                    fontsize=title_size, fontweight="bold", color=title_color)

    def draw_arrow(x1, y1, x2, y2, color="#334155"):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>,head_width=0.25,head_length=0.45", color=color, lw=1.6),
        )

    # Tiêu đề sơ đồ
    ax.text(6.15, 7.30, "SƠ ĐỒ KHỐI HỆ THỐNG TÌM KIẾM TIẾNG CHIM TƯƠNG ĐỒNG TOP-5",
            ha="center", va="center", fontsize=12.2, fontweight="bold", color="#0f172a")

    # Cột trái: Luồng xử lý truy vấn (Query Pipeline)
    draw_box(0.45, 5.95, 5.1, 0.85,
             "1. Tệp âm thanh truy vấn (.wav / .mp3)",
             "Loài đã có hoặc chưa có trong CSDL • Kiểm tra tồn tại & định dạng",
             fc="#fef3c7", ec="#d97706", title_color="#92400e")

    draw_box(0.45, 4.65, 5.1, 0.92,
             "2. Đọc & Tiền xử lý âm thanh (birdfeat.py)",
             "Nhận diện header (sniff_format) → Mono → Resample 48 kHz (Kaiser) → Bỏ DC",
             fc="#eff6ff", ec="#2563eb", title_color="#1e40af")

    draw_box(0.45, 3.30, 5.1, 0.95,
             "3. Trích xuất đặc trưng lưu trữ 66D (birdfeat.py)",
             "N_FFT=2048, HOP=512, FMAX=10 kHz, 128 Mel, 20 MFCC\nTổng hợp mean & std: RMS, ZCR, 4 phổ, 7 Contrast, 20 MFCC",
             fc="#eff6ff", ec="#2563eb", title_color="#1e40af")

    draw_box(0.45, 1.92, 5.1, 0.98,
             "4. Chuẩn hóa & Tạo vector tìm kiếm 62D",
             "log10 (RMS_*, ZCR_std, Centroid_std) → (g(v) − Median)/IQR → clip ±5\nLoại 4 chiều năng lượng (RMS_*, MFCC_C0_*) → Vector q62",
             fc="#eff6ff", ec="#2563eb", title_color="#1e40af")

    # Cột phải: CSDL & So khớp & Đầu ra
    draw_box(6.65, 5.25, 5.05, 1.55,
             "CSDL bird_sound_db_v2 (MySQL 8.x / SQLite mirror)",
             "• feature_norm_params: Median/IQR (n_ref = 500)\n"
             "• feature_vectors: 500 vector search 62D + 500 storage 66D\n"
             "• species, audio_recordings, audio_assets (500 loài)\n"
             "• search_sessions & search_results (lưu vết truy vấn)",
             fc="#ecfdf5", ec="#059669", title_color="#065f46", body_size=8.1)

    draw_box(6.65, 3.30, 5.05, 1.18,
             "5. So khớp & Xếp hạng Top-5 (search_engine.py)",
             "Tính khoảng cách cân bằng 3 nhóm: G1 ZCR (2D), G2 Phổ (22D), G3 MFCC (38D)\n"
             "d = √((d₁² + d₂² + d₃²) / 3)  •  S = 1/(1+d)  •  Sắp xếp lấy Top-5 (< 1 ms)",
             fc="#f5f3ff", ec="#7c3aed", title_color="#5b21b6", body_size=8.0)

    draw_box(6.65, 1.85, 5.05, 0.98,
             "6. Ghi lịch sử & Ánh xạ tệp âm thanh (db.py)",
             "INSERT search_sessions & search_results (5 hạng)\nÁnh xạ file_path DB → thư mục BirdDataset600 cục bộ",
             fc="#ecfdf5", ec="#059669", title_color="#065f46")

    draw_box(1.75, 0.35, 8.8, 1.02,
             "7. Giao diện Web Demo & CLI (web_app.py / app_streamlit.py / search_cli.py)",
             "Top-5 thuần tiếng Việt (vòng tròn tương đồng %, d, ZCR/Phổ/MFCC) • Trình phát Audio tùy biến\n"
             "Modal so sánh Spectrogram (0–10 kHz) • Bảng trung gian 66D→62D (4b) • Lịch sử & Thống kê",
             fc="#fff7ed", ec="#ea580c", title_color="#9a3412", body_size=8.1)

    # Mũi tên nối các khối (cân biên với pad=0.08 của FancyBboxPatch)
    draw_arrow(3.0, 5.87, 3.0, 5.65)
    draw_arrow(3.0, 4.57, 3.0, 4.33)
    draw_arrow(3.0, 3.22, 3.0, 2.98)

    # DB norm_params -> Chuẩn hóa 62D
    ax.annotate(
        "", xy=(5.63, 2.58), xytext=(6.57, 5.52),
        arrowprops=dict(arrowstyle="-|>,head_width=0.25,head_length=0.45",
                        color="#059669", lw=1.45, linestyle="--", connectionstyle="arc3,rad=0.08"),
    )
    ax.text(6.02, 4.22, "Median/IQR", fontsize=7.8, color="#065f46", rotation=70, fontweight="bold",
            ha="center", va="center", bbox=dict(facecolor="white", edgecolor="none", pad=1.2))

    # Vector q62 -> So khớp Top-5
    draw_arrow(5.63, 2.26, 6.57, 3.68, color="#2563eb")
    ax.text(6.14, 2.92, "Vector q62", fontsize=7.8, color="#1e40af", rotation=55, fontweight="bold",
            ha="center", va="center", bbox=dict(facecolor="white", edgecolor="none", pad=1.2))

    # DB 500 vectors -> So khớp Top-5
    draw_arrow(9.18, 5.17, 9.18, 4.56, color="#059669")
    ax.text(9.32, 4.86, "500 vector 62D", fontsize=7.8, color="#065f46", fontweight="bold")

    # So khớp -> Ghi lịch sử -> Giao diện
    draw_arrow(9.18, 3.22, 9.18, 2.91, color="#7c3aed")
    draw_arrow(8.25, 1.77, 7.65, 1.45, color="#059669")
    # Ghi lịch sử -> DB (vòng phản hồi bên phải thoáng, không đè chữ)
    ax.annotate(
        "", xy=(11.78, 5.85), xytext=(11.78, 2.34),
        arrowprops=dict(arrowstyle="-|>,head_width=0.25,head_length=0.45",
                        color="#059669", lw=1.4, linestyle="--", connectionstyle="arc3,rad=0.14"),
    )
    ax.text(12.26, 4.10, "Lưu log DB", fontsize=8.0, color="#065f46", fontweight="bold", rotation=90, va="center", ha="center")

    # Trung gian 66D/62D -> Giao diện
    draw_arrow(3.0, 1.84, 3.65, 1.45, color="#ea580c")
    ax.text(2.15, 1.62, "Dữ liệu trung gian 4b", fontsize=7.8, color="#9a3412", fontweight="bold", ha="center")

    fig.tight_layout(pad=0.2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=220, facecolor="white")
    plt.close(fig)


def render_equation_png(latex_expr: str, out_path: Path, fontsize: int = 13):
    """Render công thức toán học LaTeX bằng STIX font ở 300 DPI để nhúng vào Word."""
    plt.rcParams["mathtext.fontset"] = "stix"
    fig = plt.figure(figsize=(8.0, 0.9), dpi=300)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ax.text(0.5, 0.5, latex_expr, ha="center", va="center", fontsize=fontsize, color="#111827")
    fig.savefig(out_path, dpi=300, bbox_inches="tight", pad_inches=0.06, facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2. Tiện ích định dạng python-docx chuẩn báo cáo đại học Việt Nam
# ---------------------------------------------------------------------------

NAVY_HEX = "1F4E79"
LIGHT_BLUE_HEX = "EBF2F8"
ZEBRA_HEX = "F7FAFC"
BORDER_HEX = "BFCDDB"
NAVY_RGB = RGBColor(0x1F, 0x4E, 0x79)
DARK_RGB = RGBColor(0x11, 0x18, 0x27)
MUTED_RGB = RGBColor(0x4B, 0x55, 0x63)


def _set_cell_shading(cell, color_hex: str):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=80, bottom=80, left=110, right=110):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_table_borders(table, color_hex: str = BORDER_HEX):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="6" w:space="0" w:color="{NAVY_HEX}"/>'
        f'  <w:bottom w:val="single" w:sz="6" w:space="0" w:color="{NAVY_HEX}"/>'
        f'  <w:left w:val="single" w:sz="4" w:space="0" w:color="{color_hex}"/>'
        f'  <w:right w:val="single" w:sz="4" w:space="0" w:color="{color_hex}"/>'
        f'  <w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color_hex}"/>'
        f'  <w:insideV w:val="single" w:sz="4" w:space="0" w:color="{color_hex}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def _set_row_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:tblHeader"))


def _set_row_cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def _add_page_number_field(paragraph):
    run = paragraph.add_run("Trang ")
    run.font.name = "Times New Roman"
    run.font.size = Pt(10.5)
    run.font.color.rgb = MUTED_RGB

    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")

    r_pg = paragraph.add_run()
    r_pg.font.name = "Times New Roman"
    r_pg.font.size = Pt(10.5)
    r_pg.font.color.rgb = MUTED_RGB
    r_pg._r.append(fld_begin)
    r_pg._r.append(instr)
    r_pg._r.append(fld_sep)
    r_pg._r.append(fld_end)


def add_formatted_runs(p, text: str, base_size: float = 13.0, base_color=DARK_RGB):
    """Phân tích định dạng inline nhẹ (**in đậm**, *in nghiêng*, `mã`) cho đoạn văn Word."""
    token_re = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)")
    parts = token_re.split(text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            r = p.add_run(part[2:-2])
            r.bold = True
            r.font.name = "Times New Roman"
            r.font.size = Pt(base_size)
            r.font.color.rgb = base_color
        elif part.startswith("*") and part.endswith("*"):
            r = p.add_run(part[1:-1])
            r.italic = True
            r.font.name = "Times New Roman"
            r.font.size = Pt(base_size)
            r.font.color.rgb = base_color
        elif part.startswith("`") and part.endswith("`"):
            r = p.add_run(part[1:-1])
            r.font.name = "Consolas"
            r.font.size = Pt(max(9.5, base_size - 2.0))
            r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
        else:
            r = p.add_run(part)
            r.font.name = "Times New Roman"
            r.font.size = Pt(base_size)
            r.font.color.rgb = base_color


def add_heading(doc: Document, text: str, level: int = 1):
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    if level == 0:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(6)
        r = p.add_run(text)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(16)
        r.font.color.rgb = NAVY_RGB
    elif level == 1:
        p.paragraph_format.space_before = Pt(14)
        p.paragraph_format.space_after = Pt(5)
        r = p.add_run(text)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(14)
        r.font.color.rgb = NAVY_RGB
        # Đường gạch chân mảnh dưới tiêu đề mục lớn
        pBdr = parse_xml(
            f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="3" w:color="{NAVY_HEX}"/></w:pBdr>'
        )
        p._p.get_or_add_pPr().append(pBdr)
    else:
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(text)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(13)
        r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
    return p


def add_para(doc: Document, text: str, space_after: float = 5.5, align=WD_ALIGN_PARAGRAPH.JUSTIFY):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.25
    add_formatted_runs(p, text, base_size=13.0)
    return p


def add_bullet(doc: Document, text: str, ordered_prefix: Optional[str] = None):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Cm(0.75)
    p.paragraph_format.first_line_indent = Cm(-0.42)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3.5)
    p.paragraph_format.line_spacing = 1.22
    prefix = ordered_prefix if ordered_prefix else "•  "
    rp = p.add_run(prefix)
    rp.bold = bool(ordered_prefix)
    rp.font.name = "Times New Roman"
    rp.font.size = Pt(13.0)
    rp.font.color.rgb = NAVY_RGB if not ordered_prefix else DARK_RGB
    add_formatted_runs(p, text, base_size=13.0)
    return p


def add_callout_box(doc: Document, lines: List[str]):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    cell.width = Cm(16.0)
    _set_cell_shading(cell, LIGHT_BLUE_HEX)
    _set_cell_margins(cell, top=110, bottom=110, left=160, right=140)
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'  <w:left w:val="single" w:sz="18" w:space="0" w:color="{NAVY_HEX}"/>'
        f'  <w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)
    for idx, line in enumerate(lines):
        p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.line_spacing = 1.18
        add_formatted_runs(p, line, base_size=11.5)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def add_table_styled(
    doc: Document,
    caption: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    col_widths_cm: Optional[Sequence[float]] = None,
    alignments: Optional[Sequence[WD_ALIGN_PARAGRAPH]] = None,
    font_size: float = 10.2,
):
    p_cap = doc.add_paragraph()
    p_cap.paragraph_format.keep_with_next = True
    p_cap.paragraph_format.space_before = Pt(7)
    p_cap.paragraph_format.space_after = Pt(3.5)
    add_formatted_runs(p_cap, caption, base_size=11.5)

    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_borders(tbl)

    # Header row
    hdr_row = tbl.rows[0]
    _set_row_repeat_header(hdr_row)
    _set_row_cant_split(hdr_row)
    for j, h_text in enumerate(headers):
        cell = hdr_row.cells[j]
        if col_widths_cm:
            cell.width = Cm(col_widths_cm[j])
        _set_cell_shading(cell, NAVY_HEX)
        _set_cell_margins(cell, top=85, bottom=85, left=85, right=85)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h_text)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(font_size)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    # Data rows
    for i, row_vals in enumerate(rows):
        row = tbl.rows[i + 1]
        _set_row_cant_split(row)
        bg = ZEBRA_HEX if (i % 2 == 1) else "FFFFFF"
        for j, val in enumerate(row_vals):
            cell = row.cells[j]
            if col_widths_cm:
                cell.width = Cm(col_widths_cm[j])
            _set_cell_shading(cell, bg)
            _set_cell_margins(cell, top=65, bottom=65, left=80, right=80)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            if alignments and j < len(alignments):
                p.alignment = alignments[j]
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.12
            add_formatted_runs(p, str(val), base_size=font_size)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)
    return tbl


def add_figure(doc: Document, img_path: Path, caption: str, width_cm: float = 15.6):
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.keep_with_next = True
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.add_run().add_picture(str(img_path), width=Cm(width_cm))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(8)
    r = p_cap.add_run(caption)
    r.italic = True
    r.font.name = "Times New Roman"
    r.font.size = Pt(11.0)
    r.font.color.rgb = MUTED_RGB


def add_equation_image(doc: Document, eq_path: Path, width_cm: float = 11.5):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(5)
    p.add_run().add_picture(str(eq_path), width=Cm(width_cm))


# ---------------------------------------------------------------------------
# 3. Xây dựng tài liệu Word hoàn chỉnh (report/bao_cao_phan_4_nguoi_3.docx)
# ---------------------------------------------------------------------------

def build_docx() -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    arch_png = RESULTS_DIR / "fig_00_system_architecture.png"
    generate_architecture_diagram(arch_png)

    doc = Document()

    # Thiết lập khổ giấy A4 & lề chuẩn báo cáo tiếng Việt
    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(2.3)
        sec.bottom_margin = Cm(2.3)
        sec.left_margin = Cm(2.8)
        sec.right_margin = Cm(2.0)

        # Header & Footer
        hdr = sec.header.paragraphs[0]
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        rh = hdr.add_run("Đồ án Hệ CSDL Đa phương tiện — Phần IV: Tìm kiếm tiếng chim tương đồng (Người 3)")
        rh.italic = True
        rh.font.name = "Times New Roman"
        rh.font.size = Pt(9.5)
        rh.font.color.rgb = MUTED_RGB

        ftr = sec.footer.paragraphs[0]
        ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_page_number_field(ftr)

    # Thiết lập font mặc định Normal
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(13)

    # Tạo ảnh công thức toán học chất lượng 300 DPI trong thư mục tạm
    with tempfile.TemporaryDirectory(prefix="bird_eq_") as eq_dir:
        ed = Path(eq_dir)
        eq_norm = ed / "eq_norm.png"
        eq_dist = ed / "eq_dist.png"
        eq_sim = ed / "eq_sim.png"
        eq_ver = ed / "eq_ver.png"

        render_equation_png(
            r"$z_j = \mathrm{clip}\!\left(\frac{g(v_j) - \mathrm{median}_j}{\mathrm{IQR}_j},\; -5.0,\; +5.0\right)$",
            eq_norm, fontsize=13.5,
        )
        render_equation_png(
            r"$d_{G_g}(x,y) = \sqrt{\frac{1}{n_g}\sum_{j \in G_g}(x_j - y_j)^2}\quad(g \in \{1,2,3\}),\qquad d(x,y) = \sqrt{\frac{d_{G_1}^2 + d_{G_2}^2 + d_{G_3}^2}{3}}$",
            eq_dist, fontsize=12.5,
        )
        render_equation_png(
            r"$S(x,y) = \frac{1}{1 + d(x,y)} \in (0,\, 1]$",
            eq_sim, fontsize=13.5,
        )
        render_equation_png(
            r"$d = \sqrt{\frac{0.1377^2 + 0.4509^2 + 0.6965^2}{3}} = \sqrt{0.23579} \approx 0.48558,\qquad S = \frac{1}{1 + 0.48557} \approx 67.31\%$",
            eq_ver, fontsize=11.8,
        )

        # ================== TIÊU ĐỀ CHÍNH ==================
        add_heading(doc, "PHẦN IV. XÂY DỰNG HỆ THỐNG TÌM KIẾM TƯƠNG ĐỒNG VÀ ĐÁNH GIÁ", level=0)
        add_callout_box(
            doc,
            [
                "**Đề tài:** Xây dựng hệ cơ sở dữ liệu lưu trữ và tìm kiếm tiếng chim (Nhóm 3 người)",
                "**Phạm vi phụ trách (Người 3):** Đầu việc `IV-01` → `IV-07`, phối hợp `IV-08`, `IV-09` và Giao diện Demo Phần V",
                "**Cơ sở dữ liệu đầu vào:** `bird_sound_db_v2` (500 bản ghi duy nhất từ `BirdDataset600`, 500 vector lưu trữ 66D + 500 vector tìm kiếm 62D)",
                "**Bộ đặc trưng dùng chung:** `birdfeat-1.1` (NumPy/SciPy, chuẩn hóa `log10` + Median/IQR, chặn ±5,0)",
            ],
        )

        # ================== 4.1 ==================
        add_heading(doc, "4.1. Mục tiêu và quy trình tìm kiếm", level=1)
        add_heading(doc, "4.1.1. Mục tiêu bài toán", level=2)
        add_para(doc, "Hệ thống giải quyết bài toán **Tìm kiếm âm thanh tương đồng (Audio Similarity Search)**:")
        add_bullet(doc, "**Đầu vào:** Một tệp âm thanh tiếng chim bất kỳ (định dạng `.wav` hoặc `.mp3`), có thể thuộc **loài đã có** hoặc **loài chưa từng xuất hiện** trong cơ sở dữ liệu.")
        add_bullet(doc, "**Đầu ra:** Danh sách **5 tệp âm thanh tương đồng nhất (Top-5)** trong CSDL, xếp thứ tự giảm dần theo độ tương đồng (tăng dần theo khoảng cách đặc trưng), kèm thông tin loài (tên tiếng Việt, tên khoa học), đường dẫn tệp để nghe đối chiếu và kết quả trung gian minh họa quá trình tính toán.")
        add_bullet(doc, "**Yêu cầu tích hợp:** Tái sử dụng **nguyên vẹn** quy trình tiền xử lý, trích xuất đặc trưng 66 chiều và tham số chuẩn hóa 62 chiều (`feature_norm_params`) mà Người 1 và Người 2 đã chốt ở Phần III; lưu vết mỗi phiên tìm kiếm vào hai bảng `search_sessions` và `search_results` trong CSDL `bird_sound_db_v2`.")

        add_heading(doc, "4.1.2. Sơ đồ khối và luồng xử lý hệ thống", level=2)
        add_para(
            doc,
            "Quy trình xử lý đầu-cuối từ tệp âm thanh truy vấn tới kết quả Top-5 và lưu vết CSDL được thể hiện trên **Hình 4.1**:",
        )
        add_figure(
            doc, arch_png,
            "Hình 4.1 — Sơ đồ khối kiến trúc và luồng xử lý của hệ thống tìm kiếm tiếng chim tương đồng Top-5.",
            width_cm=15.8,
        )

        add_heading(doc, "4.1.3. Chức năng và dữ liệu vào/ra của từng module", level=2)
        add_table_styled(
            doc,
            "**Bảng 4.1 — Mô tả chức năng, dữ liệu vào/ra của các module trong hệ thống tìm kiếm**",
            headers=["Module / Tệp nguồn", "Chức năng chính", "Đầu vào (Input)", "Đầu ra (Output)"],
            rows=[
                [
                    "`code/birdfeat.py`\n*(từ Người 2)*",
                    "Nhận diện định dạng thực tế (`sniff_format`), giải mã WAV/MP3, tiền xử lý (Mono, 48 kHz, bỏ DC), trích vector 66D, chuẩn hóa 62D và hàm khoảng cách tham chiếu.",
                    "Đường dẫn tệp `.wav`/`.mp3`, từ điển `norm_params`.",
                    "Tín hiệu `x48`, vector thô `v66`, vector tìm kiếm `v62`, khoảng cách `d`.",
                ],
                [
                    "`code/db.py`",
                    "Kết nối CSDL `bird_sound_db_v2` (MySQL 8.x chính thức + SQLite mirror từ `bird_sound_db_v2.sql`); tải 500 vector 62D, tải `feature_norm_params`, ghi/đọc `search_sessions` & `search_results`, ánh xạ đường dẫn tệp về `BirdDataset600`.",
                    "Cấu hình DB (`DBConfig`/`.env`), câu SQL trong `truy_van_vector_62_cho_nguoi_3.sql`.",
                    "Danh sách 500 bản ghi kèm vector 62D & đường dẫn cục bộ; `session_id`; lịch sử phiên.",
                ],
                [
                    "`code/search_engine.py`",
                    "Điều phối tìm kiếm đầu-cuối: kiểm tra lỗi tệp đầu vào, trích 66D → 62D, tính khoảng cách vector hóa (Euclid cân bằng 3 nhóm, Euclid thuần 62D, Cosine), phân rã 3 nhóm G1/G2/G3, lập bảng trung gian 4b, xếp hạng Top-K và đo thời gian (ms).",
                    "Tệp truy vấn, `top_k` (mặc định 5), `metric`, tùy chọn `save_to_db`.",
                    "Đối tượng `SearchResponse` gồm metadata, bảng trung gian, Top-K `SearchHit`, `extract_ms`, `search_ms`, `session_id`.",
                ],
                [
                    "`code/search_cli.py`",
                    "Giao diện dòng lệnh phục vụ tìm kiếm nhanh, in bảng kết quả trung gian 14 chiều, kiểm tra trạng thái CSDL và tra cứu lịch sử theo `session_id`.",
                    "Tham số CLI (`audio`, `--top-k`, `--metric`, `--show-intermediate`, `--history`).",
                    "Bảng Top-5, bảng trung gian 66D→62D, lịch sử phiên trên console.",
                ],
                [
                    "`code/web_app.py`\n+ `templates/`, `static/`",
                    "Ứng dụng Web Demo chính (Flask + HTML/CSS/JS thiết kế riêng): REST API (`/api/birds`, `/api/search`, `/api/audio`, `/api/spectrogram`, `/api/history`, `/api/stats`) và giao diện tối giản thuần tiếng Việt (kéo thả tệp, lọc nhanh 500 loài mẫu, trình phát audio tùy biến, vòng tròn tương đồng, modal Spectrogram).",
                    "Tệp tải lên hoặc lựa chọn loài mẫu, tùy chọn `Độ đo` / `Top-K` / `Lưu lịch sử` trên trình duyệt.",
                    "Ứng dụng web tương tác mượt không tải lại trang tại `http://127.0.0.1:5000`.",
                ],
                [
                    "`code/app_streamlit.py`\n*(dự phòng)*",
                    "Giao diện Streamlit tối giản thuần tên chim tiếng Việt (4 tab, ẩn thiết lập CSDL tự động phía sau).",
                    "Tương tác người dùng trên trình duyệt.",
                    "Ứng dụng Streamlit tại `http://localhost:8501`.",
                ],
            ],
            col_widths_cm=[3.2, 5.4, 3.6, 3.8],
            font_size=9.8,
        )

        # ================== 4.2 ==================
        add_heading(doc, "4.2. Phương pháp tính độ tương đồng và minh họa kết quả trung gian", level=1)
        add_heading(doc, "4.2.1. Biến đổi và chuẩn hóa vector truy vấn (66D → 62D)", level=2)
        add_para(
            doc,
            "Để đảm bảo vector truy vấn nằm trên **cùng một không gian đặc trưng** với 500 vector đã lưu trong bảng `feature_vectors`, tệp truy vấn trải qua đúng 3 bước biến đổi cố định:",
        )
        add_bullet(doc, "**Biến đổi logarit (`log10`):** Áp dụng g(vⱼ) = log₁₀(max(vⱼ, 10⁻¹⁰)) cho 4 chiều có phân bố lệch phải mạnh là `RMS_mean`, `RMS_std`, `ZCR_std`, `Centroid_std`; 62 chiều còn lại giữ nguyên g(vⱼ) = vⱼ.", ordered_prefix="1. ")
        add_bullet(doc, "**Chuẩn hóa mạnh theo Trung vị / Khoảng tứ phân vị (Median/IQR) và chặn ngưỡng ±5,0:** sử dụng đúng bộ tham số trung vị và IQR = Q₇₅ − Q₂₅ được học cố định trên n_ref = 500 bản ghi tham chiếu (lưu trong bảng `feature_norm_params`):", ordered_prefix="2. ")
        add_equation_image(doc, eq_norm, width_cm=8.5)
        add_bullet(doc, "**Loại bỏ 4 chiều phụ thuộc năng lượng ghi âm:** Bỏ `RMS_mean`, `RMS_std`, `MFCC_C0_mean`, `MFCC_C0_std` để vector tìm kiếm **62 chiều** bất biến với âm lượng micro hay khoảng cách thu âm.", ordered_prefix="3. ")

        add_heading(doc, "4.2.2. Công thức khoảng cách và quy đổi độ tương đồng", level=2)
        add_para(
            doc,
            "Các chiều trong vector 62D được chia thành **3 nhóm đặc trưng** có ý nghĩa âm học khác nhau nhưng số chiều chênh lệch rất lớn:",
        )
        add_bullet(doc, "**Nhóm G₁ — Miền thời gian (ZCR):** n₁ = 2 chiều (`ZCR_mean`, `ZCR_std`).")
        add_bullet(doc, "**Nhóm G₂ — Đặc trưng phổ:** n₂ = 22 chiều (`Centroid`, `Bandwidth`, `Rolloff`, `Flatness`, `Contrast_B0..B6`, mỗi loại gồm `mean` và `std`).")
        add_bullet(doc, "**Nhóm G₃ — Âm sắc Cepstral (MFCC C1–C19):** n₃ = 38 chiều (`MFCC_C1..C19`, mỗi hệ số gồm `mean` và `std`).")
        add_para(
            doc,
            "Nếu dùng khoảng cách Euclid thuần trên 62 chiều, nhóm MFCC sẽ chiếm tới 38/62 ≈ 61,3% trọng số trong khi ZCR chỉ chiếm 2/62 ≈ 3,2%. Do đó, hệ thống sử dụng mặc định **Khoảng cách Euclid cân bằng 3 nhóm** (`balanced_euclidean`, khớp tuyệt đối với hàm `birdfeat.distance()`):",
        )
        add_equation_image(doc, eq_dist, width_cm=14.6)
        add_para(
            doc,
            "Để hiển thị trực quan tỷ lệ tương đồng xếp **giảm dần** cho người dùng và lưu cột `similarity_score` trong bảng `search_results`, khoảng cách d ≥ 0 được quy đổi bằng hàm đơn điệu giảm:",
        )
        add_equation_image(doc, eq_sim, width_cm=5.2)
        add_para(
            doc,
            "Khi hai vector trùng khớp hoàn toàn (d = 0) thì S = 1,0 (100%). Quy tắc xếp hạng: sắp xếp theo `distance_value` tăng dần (`similarity_score` giảm dần); nếu bằng nhau thì ưu tiên `recording_id` nhỏ hơn. Ngoài độ đo mặc định, hệ thống cũng cài đặt thêm **Euclid thuần 62D** và **Khoảng cách Cosine** (d_cos = 1 − cos(x, y)) để đối chứng thực nghiệm ở Mục 4.5.",
        )

        add_heading(doc, "4.2.3. Minh họa kết quả trung gian trên dữ liệu thực tế (Yêu cầu 4b)", level=2)
        add_para(
            doc,
            "Xét tệp truy vấn mẫu **`002_Dẽ mỏ rộng (Calidris_falcinellus).wav`** (`recording_id = 2`, định dạng WAV, 44.100 Hz, 2 kênh, thời lượng 36,987 giây). Thời gian trích xuất 66D → 62D thực tế là **302,35 ms** và thời gian so khớp trên tập ứng viên là **0,501 ms**.",
        )
        add_table_styled(
            doc,
            "**Bảng 4.2 — Minh họa biến đổi 14 chiều tiêu biểu từ vector thô 66D sang vector tìm kiếm 62D** *(từ `results/intermediate_walkthrough_4b.csv`)*",
            headers=["STT", "Tên đặc trưng", "Nhóm", "Thô (66D)", "Sau log10", "Median", "IQR", "Z (62D)", "Trạng thái"],
            rows=[
                ["1", "`RMS_mean`", "Năng lượng", "0,01569", "−1,8045", "−1,7602", "0,5320", "(−0,0833)", "Loại khỏi 62D"],
                ["2", "`RMS_std`", "Năng lượng", "0,01931", "−1,7142", "−1,6880", "0,5732", "(−0,0457)", "Loại khỏi 62D"],
                ["3", "`ZCR_mean`", "G1: ZCR", "0,16049", "0,1605", "0,1356", "0,0982", "**+0,2539**", "Dùng (62D)"],
                ["4", "`ZCR_std`", "G1: ZCR", "0,02782", "−1,5556", "−1,4582", "0,2773", "**−0,3515**", "Dùng (62D)"],
                ["5", "`Centroid_mean`", "G2: Phổ", "3800,05 Hz", "3800,05", "3258,34", "1434,68", "**+0,3776**", "Dùng (62D)"],
                ["6", "`Centroid_std`", "G2: Phổ", "397,91 Hz", "2,5998", "2,6804", "0,2644", "**−0,3050**", "Dùng (62D)"],
                ["7", "`Bandwidth_mean`", "G2: Phổ", "1687,72 Hz", "1687,72", "2183,25", "514,98", "**−0,9622**", "Dùng (62D)"],
                ["9", "`Rolloff_mean`", "G2: Phổ", "4365,50 Hz", "4365,50", "3759,70", "2939,86", "**+0,2061**", "Dùng (62D)"],
                ["11", "`Flatness_mean`", "G2: Phổ", "0,06563", "0,0656", "0,0711", "0,0938", "**−0,0588**", "Dùng (62D)"],
                ["21", "`Contrast_B4_mean`", "G2: Phổ", "22,8349 dB", "22,8349", "18,2214", "4,0226", "**+1,1469**", "Dùng (62D)"],
                ["27", "`MFCC_C0_mean`", "Năng lượng", "−414,02", "−414,02", "−346,02", "155,84", "(−0,4363)", "Loại khỏi 62D"],
                ["29", "`MFCC_C1_mean`", "G3: MFCC", "−21,1846", "−21,1846", "+34,9983", "68,6745", "**−0,8181**", "Dùng (62D)"],
                ["31", "`MFCC_C2_mean`", "G3: MFCC", "−21,9543", "−21,9543", "−21,0945", "47,3761", "**−0,0181**", "Dùng (62D)"],
                ["33", "`MFCC_C3_mean`", "G3: MFCC", "+75,9292", "+75,9292", "+13,2432", "30,8665", "**+2,0309**", "Dùng (62D)"],
            ],
            col_widths_cm=[0.95, 2.75, 1.85, 1.85, 1.65, 1.65, 1.45, 1.75, 2.1],
            alignments=[
                WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT,
                WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
                WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.CENTER,
            ],
            font_size=9.2,
        )

        add_para(
            doc,
            "Khi truy vấn tệp này trên đủ 500 vector, chính nó xếp hạng #1 với d = 0,00000 (S = 100%). Khi loại trừ bản ghi gốc để quan sát 5 loài lân cận gần nhất trong không gian đặc trưng 62D, kết quả phân rã khoảng cách theo từng nhóm đặc trưng được trình bày ở **Bảng 4.3** và **Hình 4.2**:",
        )
        add_table_styled(
            doc,
            "**Bảng 4.3 — Phân rã khoảng cách 3 nhóm cho Top-5 lân cận của *Dẽ mỏ rộng* (`RecID = 2`)** *(từ `results/intermediate_top5_breakdown_4b.csv`)*",
            headers=["Hạng", "RecID", "Tên tiếng Việt", "Tên khoa học", "d_G1", "d_G2", "d_G3", "d tổng", "Tương đồng", "G1 / G2 / G3"],
            rows=[
                ["#1", "128", "Chích đầm lầy nhỏ", "*Acrocephalus schoenobaenus*", "0,1377", "0,4509", "0,6965", "**0,48557**", "**67,31%**", "2,7 / 28,7 / 68,6%"],
                ["#2", "544", "Khướu mào cổ hung", "*Garrulax ruficollis*", "0,2068", "0,5106", "0,7543", "**0,53927**", "**64,97%**", "4,9 / 29,9 / 65,2%"],
                ["#3", "176", "Vịt khoang", "*Tadorna tadorna*", "0,2999", "0,6103", "0,7178", "**0,57088**", "**63,66%**", "9,2 / 38,1 / 52,7%"],
                ["#4", "86", "Chích đuôi cụt bụng vàng", "*Abroscopus superciliaris*", "0,1582", "0,6393", "0,7904", "**0,59398**", "**62,74%**", "2,4 / 38,6 / 59,0%"],
                ["#5", "34", "Nhàn hồng", "*Sterna dougallii*", "0,1277", "0,5783", "0,8541", "**0,60007**", "**62,50%**", "1,5 / 31,0 / 67,5%"],
            ],
            col_widths_cm=[0.9, 1.05, 2.8, 3.1, 1.1, 1.1, 1.1, 1.35, 1.4, 2.1],
            alignments=[
                WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT,
                WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
                WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
                WD_ALIGN_PARAGRAPH.CENTER,
            ],
            font_size=9.0,
        )
        add_para(doc, "*Kiểm chứng phép tính trực tiếp cho kết quả hạng #1:*", space_after=2)
        add_equation_image(doc, eq_ver, width_cm=13.8)
        add_figure(
            doc, RESULTS_DIR / "fig_01_intermediate_66_to_62.png",
            "Hình 4.2 — Vector đặc trưng 62 chiều sau chuẩn hóa của Dẽ mỏ rộng (trái) và tỷ lệ đóng góp của 3 nhóm G1/G2/G3 vào bình phương khoảng cách của Top-5 (phải).",
            width_cm=15.8,
        )

        # ================== 4.3 ==================
        add_heading(doc, "4.3. Cài đặt chức năng tìm kiếm Top-5 và giao diện hiển thị", level=1)
        add_heading(doc, "4.3.1. Kết nối cơ sở dữ liệu và xử lý truy vấn", level=2)
        add_bullet(doc, "**Đọc vector từ CSDL:** `code/db.py` thực thi đúng câu truy vấn SQL trong `sql/truy_van_vector_62_cho_nguoi_3.sql` (`JOIN` 5 bảng `feature_vectors`, `feature_extraction_runs`, `audio_assets`, `audio_recordings`, `species` với điều kiện `vector_kind = 'search'`, `dimension_count = 62`, `run_status = 'success'`, `is_primary = 1`), nạp toàn bộ 500 vector thành ma trận NumPy liên tục kích thước `(500, 62)` để tính khoảng cách vector hóa trong **< 1 ms**.")
        add_bullet(doc, "**Ánh xạ đường dẫn tệp âm thanh:** Cột `audio_assets.file_path` trong bản dump lưu đường dẫn gốc `C:\\BirdDataset\\BirdDataset600\\...`. Hàm `resolve_audio_path()` tự động ánh xạ sang thư mục `BirdDataset600/` cục bộ trên máy triển khai, đảm bảo hiển thị đầy đủ đường dẫn hợp lệ và phát âm thanh không bị thiếu tệp (**500/500 tệp** được ánh xạ thành công).")
        add_bullet(doc, "**Hỗ trợ 2 chế độ CSDL:** Kết nối trực tiếp **MySQL 8.x (`bird_sound_db_v2`)** qua `.env` hoặc thanh bên giao diện; đồng thời cung cấp bản sao **SQLite mirror** dựng tự động từ `sql/bird_sound_db_v2.sql` (đã kiểm tra toàn vẹn khóa ngoại `PRAGMA foreign_key_check`) giúp hệ thống chạy ngay cả khi máy trình diễn chưa cấu hình mật khẩu MySQL.")
        add_bullet(doc, "**Lưu vết phiên tìm kiếm:** Mỗi lượt truy vấn ghi 1 dòng vào `search_sessions` (`query_asset_id` nếu khớp SHA-256, `schema_id = 1`, `query_file_path`, `query_vector_data`, `distance_metric`, `top_k`, `search_status = 'completed'`, `duration_ms`) và 5 dòng xếp hạng vào `search_results`, tương thích hoàn toàn với câu SQL số 3 của gói bàn giao.")

        add_heading(doc, "4.3.2. Giao diện Web Demo hiện đại và Công cụ dòng lệnh (CLI)", level=2)
        add_bullet(doc, "**Ứng dụng Web Demo chính (`code/web_app.py`, `templates/index.html`, `static/style.css`, `static/app.js`):** Xây dựng bằng **Flask** (cung cấp các REST API `/api/birds`, `/api/search`, `/api/audio/<id>`, `/api/spectrogram/...`, `/api/history`, `/api/stats`) kết hợp giao diện **HTML5/CSS3/JS thiết kế riêng** chạy tại `http://127.0.0.1:5000`. Giao diện theo hướng tối giản, **thuần tiếng Việt 100%** (loại bỏ tên khoa học Latinh và phần cấu hình CSDL kỹ thuật thừa; kết nối CSDL tự động phía sau), gồm thanh điều hướng 4 mục (*Tìm kiếm*, *Đặc trưng*, *Lịch sử*, *Thống kê*) cùng nút bánh răng *Thiết lập* (`Độ đo`, `Top-K`, `Lưu lịch sử`). Hỗ trợ kéo thả tệp `.wav`/`.mp3` hoặc lọc nhanh 500 loài mẫu theo tên tiếng Việt (có dấu/không dấu), khung phát âm thanh truy vấn có sóng âm chuyển động, thẻ Top-5 với vòng tròn phần trăm tương đồng, trình phát audio tùy biến ngay trong từng thẻ và cửa sổ modal so sánh Spectrogram song song (0–10 kHz).", ordered_prefix="1. ")
        add_bullet(doc, "**Công cụ CLI (`code/search_cli.py`) và phiên bản Streamlit dự phòng (`code/app_streamlit.py`):** `search_cli.py` hỗ trợ tìm kiếm nhanh qua terminal, in bảng trung gian 14 chiều (`--show-intermediate`), kiểm tra trạng thái CSDL (`--status`) và tra cứu lịch sử (`--history`, `--session-id`); `app_streamlit.py` được giữ làm phiên bản dự phòng gọn nhẹ, đồng bộ hiển thị thuần tiếng Việt.", ordered_prefix="2. ")

        # ================== 4.4 ==================
        add_heading(doc, "4.4. Thiết kế kịch bản kiểm thử (IV-05)", level=1)
        add_para(
            doc,
            "Khảo sát thực tế 500 bản ghi trong `bird_sound_db_v2` cho thấy đặc điểm quan trọng: **500 bản ghi tương ứng 500 loài hoàn toàn khác nhau** (đúng **1 bản ghi/loài**), phân bố vào **228 chi (genus)**, trong đó **106 chi có từ 2 loài trở lên** bao phủ **378/500 bản ghi (75,6%)** (các chi lớn nhất gồm *Calidris*: 12, *Turdus*: 10, *Ficedula*: 10, *Garrulax*: 10, *Prinia*: 9, *Phylloscopus*: 9, *Treron*: 9). Thời lượng bản ghi dao động từ **3,48s đến 145,03s** (trung vị **28,18s**, trung bình **33,42s**).",
        )
        add_para(
            doc,
            "Do mỗi loài chỉ có 1 bản ghi duy nhất trong CSDL, nhóm thiết kế **5 kịch bản kiểm thử thực nghiệm** (`code/run_experiments.py`) để đánh giá toàn diện độ chính xác, độ bền, khả năng tổng quát hóa với loài mới, lựa chọn độ đo và xử lý lỗi biên:",
        )
        add_table_styled(
            doc,
            "**Bảng 4.4 — Danh sách 5 kịch bản kiểm thử thực nghiệm hệ thống tìm kiếm Top-5**",
            headers=["Mã KB", "Tên kịch bản", "Dữ liệu truy vấn & điều kiện thử nghiệm", "Tiêu chí đánh giá"],
            rows=[
                [
                    "**KB-1**",
                    "Tự khớp trên tệp gốc (Khớp cấu hình WAV/MP3)",
                    "10 tệp lấy từ CSDL (5 tệp WAV + 5 tệp MP3 thực tế).",
                    "`Top-1 Accuracy`, khoảng cách d tới vector lưu trong DB, `extract_ms`, `search_ms`.",
                ],
                [
                    "**KB-2**",
                    "Độ bền trước biến đổi âm thanh thực tế",
                    "15 loài thuộc 15 chi đa dạng × 5 phép biến đổi = **75 truy vấn**: giảm âm −12 dB, cắt 10s năng lượng cao, cắt 5s giữa tệp, thêm nhiễu trắng SNR 20 dB và SNR 10 dB.",
                    "`Top-1`, `Top-5`, `MRR` (Mean Reciprocal Rank), khoảng cách TB tới bản ghi gốc.",
                ],
                [
                    "**KB-3**",
                    "Tương đồng cùng chi & So sánh 3 độ đo (Leave-One-Out)",
                    "Toàn bộ **378 bản ghi** thuộc 106 chi có ≥ 2 loài; loại chính bản ghi truy vấn khỏi 500 ứng viên, so sánh `balanced_euclidean`, `euclidean`, `cosine` với Baseline ngẫu nhiên.",
                    "`Genus Hit@1`, `Genus Hit@5`, `Genus P@5`, `Genus MRR`, thời gian so khớp (ms).",
                ],
                [
                    "**KB-4**",
                    "Loài chưa có trong CSDL (Held-Out 10 loài)",
                    "Tách hẳn **10 loài đa dạng** (*Turdus*, *Prinia*, *Treron*, *Pycnonotus*, *Calidris*, *Psilopogon*, *Aethopyga*, *Phylloscopus*, *Garrulax*, *Larus*) khỏi tập tìm kiếm (còn 490 loài ứng viên).",
                    "Phân tích Top-5 trả về, tỷ lệ loài cùng chi trong Top-5 và đối chiếu Spectrogram (0–10 kHz).",
                ],
                [
                    "**KB-5**",
                    "Trường hợp biên & xử lý lỗi",
                    "5 ca biên: tệp không tồn tại, tệp rỗng 0 byte, văn bản giả đuôi `.wav`, tệp siêu ngắn 0,1s (sin 3 kHz), tệp im lặng 3s.",
                    "Không crash; từ chối an toàn ca lỗi định dạng/rỗng và phát cảnh báo ở ca ngắn/im lặng.",
                ],
            ],
            col_widths_cm=[1.5, 3.6, 6.2, 4.7],
            alignments=[WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT],
            font_size=9.7,
        )

        # ================== 4.5 ==================
        add_heading(doc, "4.5. Kết quả thực nghiệm (IV-06)", level=1)
        add_para(
            doc,
            "Toàn bộ kết quả dưới đây được chạy thực tế bằng `code/run_experiments.py` và lưu chứng cứ đối chiếu tại thư mục `results/`.",
        )

        add_heading(doc, "4.5.1. Kịch bản 1 — Tự khớp trên tệp gốc và xác minh không lệch cấu hình", level=2)
        add_table_styled(
            doc,
            "**Bảng 4.5 — Kết quả tự khớp trên 10 tệp gốc (5 WAV + 5 MP3)** *(từ `results/scenario1_self_retrieval.csv`)*",
            headers=["RecID", "Tên tiếng Việt", "Định dạng", "Thời lượng (s)", "Top-1 khớp", "d (Top-1)", "Top-2 gần nhất (d)", "Trích (ms)", "Tìm (ms)"],
            rows=[
                ["2", "Dẽ mỏ rộng", "WAV", "36,987", "Có", "0,0000000", "Chích đầm lầy nhỏ (0,486)", "318,81", "0,477"],
                ["4", "Le hôi cổ đen", "WAV", "27,989", "Có", "0,0000000", "Chim nhiệt đới (0,669)", "210,23", "0,459"],
                ["5", "Dẽ lớn", "WAV", "28,271", "Có", "0,0000000", "Vịt trời (0,398)", "224,63", "0,402"],
                ["8", "Dẽ cổ đỏ", "WAV", "19,719", "Có", "0,0000000", "Cò nhạn (0,367)", "179,79", "0,529"],
                ["11", "Mòng biển đầu trắng", "WAV", "68,969", "Có", "0,0000000", "Kền kền Ấn Độ (0,387)", "572,63", "0,715"],
                ["1", "Le hôi", "MP3", "23,890", "Có", "0,0000043", "Khướu mào cổ hung (0,502)", "227,86", "0,397"],
                ["3", "Hoét Sibêri", "MP3", "27,770", "Có", "0,0000438", "Oanh đuôi nhọn lưng vàng (0,433)", "249,44", "0,501"],
                ["6", "Mi đuôi dài", "MP3", "67,499", "Có", "0,0000104", "Chích châu Á (0,453)", "533,83", "0,886"],
                ["7", "Hải yến đuôi chẻ đen", "MP3", "74,188", "Có", "0,0000002", "Nhàn Caxpia (0,485)", "749,60", "0,774"],
                ["9", "Sáo đất Dixon", "MP3", "50,472", "Có", "0,0000112", "Vịt cổ xanh (0,419)", "467,89", "0,829"],
            ],
            col_widths_cm=[1.05, 2.8, 1.35, 1.6, 1.25, 1.65, 3.65, 1.4, 1.25],
            alignments=[
                WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER,
                WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT,
                WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
            ],
            font_size=8.9,
        )
        add_para(
            doc,
            "**Nhận xét KB-1:** Đạt **Top-1 = 10/10 (100%)**. Với WAV, sai số bằng 0 ở mức dấu phẩy động (d ≤ 3,27 × 10⁻¹⁶). Với MP3 (giải mã bằng `soundfile/libmpg123` thay cho `ffmpeg`), khoảng cách tối đa chỉ là 4,38 × 10⁻⁵, nhỏ hơn ~10.000 lần so với khoảng cách tới Top-2 (~0,43), khẳng định không lệch cấu hình giữa Người 2 và Người 3.",
        )

        add_heading(doc, "4.5.2. Kịch bản 2 — Độ bền trước biến đổi âm thanh thực tế", level=2)
        add_table_styled(
            doc,
            "**Bảng 4.6 — Độ chính xác tìm lại bản ghi gốc dưới 5 phép biến đổi (n = 15 loài/kịch bản)** *(từ `results/scenario2_robustness_summary.csv`)*",
            headers=["Phép biến đổi truy vấn", "Số truy vấn", "Top-1 (%)", "Top-5 (%)", "MRR", "Khoảng cách TB tới gốc", "Trung vị hạng"],
            rows=[
                ["Giảm âm lượng −12 dB", "15", "**100,00%**", "**100,00%**", "**1,0000**", "0,0003", "1,0"],
                ["Cắt 10s năng lượng cao nhất", "15", "**93,33%**", "**100,00%**", "**0,9667**", "0,1960", "1,0"],
                ["Cắt 5s giữa bản ghi", "15", "**86,67%**", "**100,00%**", "**0,9222**", "0,2432", "1,0"],
                ["Thêm nhiễu trắng (SNR 20 dB)", "15", "**53,33%**", "**60,00%**", "**0,5820**", "0,5367", "1,0"],
                ["Thêm nhiễu trắng (SNR 10 dB)", "15", "**6,67%**", "**20,00%**", "**0,1256**", "1,0088", "60,0"],
            ],
            col_widths_cm=[4.8, 1.8, 1.85, 1.85, 1.65, 2.25, 1.8],
            alignments=[
                WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT,
                WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
            ],
            font_size=9.8,
        )
        add_figure(
            doc, RESULTS_DIR / "fig_02_robustness_scenarios.png",
            "Hình 4.3 — Tỷ lệ tìm đúng bản ghi gốc ở Top-1 và Top-5 dưới 5 phép biến đổi âm thanh thực tế (n = 15 loài/kịch bản).",
            width_cm=15.0,
        )

        add_heading(doc, "4.5.3. Kịch bản 3 — Tương đồng cùng chi & So sánh 3 độ đo (Leave-One-Out, n = 378)", level=2)
        add_table_styled(
            doc,
            "**Bảng 4.7 — So sánh hiệu quả 3 độ đo trên 378 loài thuộc 106 chi có ≥ 2 loài** *(từ `results/scenario3_metric_comparison.csv`)*",
            headers=["Độ đo khoảng cách", "n", "Genus Hit@1", "Genus Hit@5", "Genus P@5", "Genus MRR", "So khớp TB (ms)"],
            rows=[
                ["**Euclid cân bằng 3 nhóm (`birdfeat`, mặc định)**", "378", "**3,17%** *(×4,0)*", "11,11% *(×2,86)*", "2,49%", "0,0864", "0,1221"],
                ["Euclid thuần 62D (`euclidean`)", "378", "2,65% *(×3,3)*", "13,76% *(×3,54)*", "2,91%", "0,0891", "0,0999"],
                ["Khoảng cách Cosine (`cosine`)", "378", "2,91% *(×3,6)*", "**14,55%** *(×3,74)*", "**3,12%**", "**0,0963**", "0,0772"],
                ["*Mức ngẫu nhiên (Baseline lý thuyết)*", "378", "*0,80%*", "*3,89%*", "*0,80%*", "—", "—"],
            ],
            col_widths_cm=[5.2, 1.0, 2.2, 2.3, 1.7, 1.7, 1.9],
            alignments=[
                WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT,
                WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
            ],
            font_size=9.6,
        )
        add_figure(
            doc, RESULTS_DIR / "fig_03_metric_comparison_genus.png",
            "Hình 4.4 — So sánh hiệu quả truy hồi loài cùng chi (Leave-One-Out, n = 378 loài thuộc 106 chi) giữa 3 độ đo và mức ngẫu nhiên.",
            width_cm=15.0,
        )

        add_heading(doc, "4.5.4. Kịch bản 4 — Truy vấn loài chưa có trong CSDL (Held-Out 10 loài trên 490 ứng viên)", level=2)
        add_table_styled(
            doc,
            "**Bảng 4.8 — Kết quả truy vấn 10 loài bị tách hẳn khỏi CSDL (trên 490 ứng viên còn lại)** *(từ `results/scenario4_unseen_species_top5.csv`)*",
            headers=["STT", "Loài truy vấn (ẩn khỏi DB)", "Top-1 trả về (d; S)", "Cùng chi Top-5?", "Ghi chú kết quả Top-5"],
            rows=[
                ["1", "Hoét Sibêri (*Turdus eunomus*)", "Oanh đuôi nhọn lưng vàng (0,433; 69,8%)", "Không", "Nhóm chim hót dải trung-cao (*Tarsiger*, *Picus*, *Sternula*)."],
                ["2", "Chiền chiện lưng xám (*Prinia hodgsonii*)", "Vịt mắt trắng (0,426; 70,1%)", "**Có (#2)**", "**#2 Chiền chiện núi (*Prinia atrogularis*, d=0,435)**; #4, #5 họ Chích."],
                ["3", "Cu xanh chân vàng (*Treron phoenicopterus*)", "Diệc xám (0,271; 78,7%)", "Không", "#3 Cu ngói (*Streptopelia*, cùng họ Bồ câu Columbidae, d=0,380)."],
                ["4", "Bông lau Trung Quốc (*Pycnonotus sinensis*)", "Hút mật bụng vạch (0,834; 54,5%)", "Không", "Khoảng cách lớn (d > 0,83), phổ đặc thù khác biệt rõ rệt."],
                ["5", "Dẽ lớn (*Calidris pugnax*)", "Vịt trời (0,398; 71,6%)", "Không", "Các loài chim nước/bờ biển (*Anas*, *Larus*) có âm kêu trầm-khàn."],
                ["6", "Cu rốc đầu xám (*Psilopogon faiostrictus*)", "Ngỗng trời (0,713; 58,4%)", "Không", "Âm lặp nhịp chậm, phổ tập trung tần thấp (d > 0,71)."],
                ["7", "Hút mật bụng hung (*Aethopyga ignicauda*)", "Rẻ quạt bụng vàng (0,377; 72,6%)", "Không", "Nhóm chim nhỏ hót tần cao (*Rhipidura*, *Prinia*, *Phylloscopus*)."],
                ["8", "Chích châu Á (*Phylloscopus inornatus*)", "Mi đuôi dài (0,453; 68,8%)", "**Có (#2, #3)**", "**#2 Chích mày vàng (*P. humei*)** & **#3 Chích ngực vàng (*P. cantator*)**."],
                ["9", "Khướu xám (*Garrulax maesi*)", "Yến hàng (0,644; 60,8%)", "Không", "#3 Chuối tiêu họng đốm (*Gampsorhynchus*, cùng nhóm Khướu)."],
                ["10", "Mòng biển đầu nâu (*Larus brunnicephalus*)", "Chích đầm lầy lớn (0,528; 65,4%)", "**Có (#3)**", "**#3 Mòng biển đầu trắng (*Larus ridibundus*, d=0,552)**."],
            ],
            col_widths_cm=[0.85, 3.65, 3.6, 1.8, 6.1],
            alignments=[
                WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT,
                WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT,
            ],
            font_size=9.1,
        )
        add_para(
            doc,
            "Tổng cộng **3/10 loài chưa từng có trong CSDL** tìm ra ngay loài **cùng chi** trong Top-5 (và 2 loài khác tìm ra loài cùng họ/nhóm âm học như *Cu ngói* cho *Cu xanh*, *Chuối tiêu* cho *Khướu xám*). **Hình 4.5** đối chiếu trực tiếp phổ Spectrogram (0–10 kHz) giữa hai loài held-out và kết quả Top-1 tương ứng.",
        )
        add_figure(
            doc, RESULTS_DIR / "fig_04_unseen_spectrogram_compare.png",
            "Hình 4.5 — Đối chiếu Spectrogram (0–10 kHz) giữa hai loài bị ẩn khỏi CSDL và Top-1 tương đồng nhất hệ thống trả về.",
            width_cm=15.8,
        )

        add_heading(doc, "4.5.5. Kịch bản 5 — Xử lý trường hợp biên và đo hiệu năng", level=2)
        add_table_styled(
            doc,
            "**Bảng 4.9 — Kết quả kiểm thử 5 trường hợp biên và lỗi đầu vào** *(từ `results/scenario5_edge_cases.csv`)*",
            headers=["Mã ca", "Mô tả đầu vào", "Trạng thái", "Phản hồi của hệ thống"],
            rows=[
                ["`E1`", "Tệp không tồn tại", "`REJECTED_SAFELY`", "`FileNotFoundError`: Không tìm thấy tệp âm thanh truy vấn."],
                ["`E2`", "Tệp rỗng (0 byte)", "`REJECTED_SAFELY`", "`ValueError`: Tệp âm thanh rỗng (0 byte)."],
                ["`E3`", "Văn bản đặt đuôi `.wav`", "`REJECTED_SAFELY`", "`ValueError`: Không nhận diện được định dạng (không phải WAV/MP3)."],
                ["`E4`", "Tệp rất ngắn (0,1s, sóng sin 3 kHz)", "`HANDLED_WITH_WARNING`", "Chạy an toàn, cảnh báo thời lượng `< 0.5s` làm `mean`/`std` kém ổn định (d_Top1 = 2,132)."],
                ["`E5`", "Tệp im lặng hoàn toàn (3 giây)", "`HANDLED_WITH_WARNING`", "Chạy an toàn, cảnh báo `RMS < 1e-6`, kết quả tìm kiếm không có ý nghĩa (d_Top1 = 2,152)."],
            ],
            col_widths_cm=[1.3, 4.1, 3.3, 7.3],
            alignments=[WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT],
            font_size=9.5,
        )
        add_para(
            doc,
            "**Thống kê hiệu năng qua 90 lượt chạy thực tế** (`results/experiment_summary.json`): thời gian trích xuất đặc trưng (66D → 62D) đạt trung bình **151,10 ms** (trung vị **180,42 ms**, tối đa **294,67 ms**, tỷ lệ tuyến tính **~7,1 ms/giây âm thanh**); thời gian so khớp và xếp hạng Top-5 trên 500 vector chỉ mất trung bình **0,47 ms** (trung vị **0,42 ms**, tối đa **1,25 ms**) — nhanh hơn khoảng **320 lần** so với khâu trích xuất đặc trưng.",
        )
        add_figure(
            doc, RESULTS_DIR / "fig_05_latency_profile.png",
            "Hình 4.6 — Quan hệ tuyến tính giữa thời lượng tệp và thời gian trích xuất đặc trưng (trái) và so sánh độ trễ trích xuất vs so khớp 500 vector (phải).",
            width_cm=15.4,
        )

        # ================== 4.6 ==================
        add_heading(doc, "4.6. Đánh giá kết quả, hạn chế và hướng cải tiến (IV-07)", level=1)
        add_heading(doc, "4.6.1. Đánh giá ưu điểm đạt được", level=2)
        add_bullet(doc, "**Nhất quán tuyệt đối với Phần III:** Tái sử dụng trọn vẹn `birdfeat-1.1` và `feature_norm_params` giúp sai số trên WAV đạt d ≤ 3,27 × 10⁻¹⁶ và tự khớp Top-1 đạt 100% ở cả WAV và MP3.", ordered_prefix="1. ")
        add_bullet(doc, "**Bất biến hoàn toàn với mức âm lượng ghi âm:** Thử nghiệm giảm âm lượng −12 dB (giảm biên độ 4 lần) vẫn đạt **100% Top-1** với d_TB = 0,0003, chứng minh thực nghiệm quyết định loại 4 chiều năng lượng (`RMS_*`, `MFCC_C0_*`) là chính xác.", ordered_prefix="2. ")
        add_bullet(doc, "**Ổn định rất tốt trước cắt đoạn ngắn:** Khi truy vấn bằng đoạn 10s hoặc 5s trích từ bản ghi dài 25–45s, hệ thống vẫn đạt **100% Top-5** (Top-1 đạt 93,3% với 10s và 86,7% với 5s).", ordered_prefix="3. ")
        add_bullet(doc, "**Phân biệt có ý nghĩa âm học với loài chưa có trong CSDL:** Trên 378 loài Leave-One-Out, cả 3 độ đo đều vượt mức ngẫu nhiên **2,86–4,0 lần**. Quan sát hàng dưới của **Hình 4.5** cho thấy với nền sạch (*Chích châu Á*), hệ thống bắt chuẩn vùng tiếng hót hẹp băng 5–6,5 kHz (*Mi đuôi dài* ở #1, kéo tiếp hai loài cùng chi *Chích mày vàng*, *Chích ngực vàng* vào #2 và #3).", ordered_prefix="4. ")
        add_bullet(doc, "**Tốc độ phản hồi nhanh và an toàn lỗi:** Tổng thời gian xử lý dưới 0,4 giây/truy vấn (so khớp < 1 ms), toàn bộ ca lỗi biên đều được chặn hoặc cảnh báo rõ ràng.", ordered_prefix="5. ")

        add_heading(doc, "4.6.2. Các hạn chế thực tế và nguyên nhân", level=2)
        add_bullet(doc, "**Nhạy cảm rõ rệt với nhiễu nền băng rộng:** Khi thêm nhiễu trắng SNR 20 dB, Top-5 giảm còn 60,0%; ở SNR 10 dB tụt mạnh xuống 20,0% (d_TB = 1,009). Minh chứng trực tiếp nằm ngay ở hàng trên **Hình 4.5**: tệp *Chiền chiện lưng xám* (`Prinia hodgsonii`) có nền nhiễu tần thấp dày đặc (0–2 kHz) khiến vector trung bình toàn tệp khớp lên #1 với *Vịt mắt trắng* (`Aythya nyroca`, có nền nhiễu 0–2 kHz tương tự, d = 0,426), đẩy loài cùng chi thực sự là *Chiền chiện núi* (`Prinia atrogularis`, d = 0,435) xuống #2.", ordered_prefix="1. ")
        add_bullet(doc, "**Mất cấu trúc thời gian và bị pha loãng bởi khoảng lặng:** Tổng hợp toàn tệp bằng `mean`/`std` không nắm bắt được nhịp lặp âm tiết hay hướng biến thiên cao độ (lên giọng/xuống giọng); đồng thời ở các bản ghi dài (60–145s), các khung im lặng hoặc nhiễu môi trường kéo lệch trung bình của tiếng chim.", ordered_prefix="2. ")
        add_bullet(doc, "**Đánh đổi giữa các độ đo khoảng cách:** Ở KB-3, `balanced_euclidean` đạt **Genus Hit@1 cao nhất (3,17%)** nhờ cân bằng trọng số 3 nhóm, còn `cosine` đạt **Genus Hit@5 (14,55%)** và **MRR (0,0963)** cao nhất nhờ bất biến theo độ lớn vector trên 62 chiều.", ordered_prefix="3. ")
        add_bullet(doc, "**Hạn chế của dữ liệu kiểm thử (1 bản ghi/loài):** Vì 500 bản ghi trong CSDL là 500 loài độc lập (không có bản ghi thứ hai cùng loài), chưa thể đo trực tiếp `Same-Species Precision@5` trên bản ghi ngoài tự nhiên mà phải đánh giá qua biến đổi tín hiệu, mức cùng chi và held-out. Ngoài ra, sai khác nhỏ giữa bộ giải mã MP3 (`ffmpeg` vs `soundfile/libmpg123`, d ≤ 4,38 × 10⁻⁵) tuy không đổi xếp hạng nhưng cần lưu ý khi triển khai đa môi trường.", ordered_prefix="4. ")

        add_heading(doc, "4.6.3. Hướng cải tiến đề xuất", level=2)
        add_bullet(doc, "**Tiền xử lý lọc nhiễu & phát hiện tiếng chim (VAD / Energy Gating):** Chỉ trích xuất đặc trưng trên các khung có năng lượng tiếng chim vượt ngưỡng nền, kết hợp lọc thông dải 500 Hz – 10 kHz / *spectral gating* để xử lý trực tiếp hiện tượng nhiễu nền như ở Hình 4.5.")
        add_bullet(doc, "**Bổ sung đặc trưng động & mô hình học sâu sinh âm học:** Kết hợp `Delta MFCC`, tốc độ lặp âm tiết hoặc vector nhúng chuyên dụng cho tiếng chim (BirdNET / Perch) song song với đặc trưng cổ điển `birdfeat`.")
        add_bullet(doc, "**Hỗ trợ linh hoạt độ đo & chỉ mục ANN:** Giữ tùy chọn chuyển đổi `balanced_euclidean` / `cosine` trên giao diện demo và áp dụng chỉ mục tìm kiếm gần đúng (FAISS / HNSW) khi mở rộng CSDL lên hàng chục nghìn bản ghi.")
        add_bullet(doc, "**Mở rộng tập kiểm thử đa bản ghi/loài:** Bổ sung thêm 2–3 bản ghi độc lập khác điều kiện thu âm cho mỗi loài đại diện để đánh giá trực tiếp `Same-Species Recall@5` và `mAP`.")

        # ================== PHỤ LỤC A & B ==================
        add_heading(doc, "Phụ lục A. Checklist kiểm thử tích hợp đầu-cuối (IV-08)", level=1)
        add_para(
            doc,
            "Kiểm thử tự động bằng `code/verify_integration.py` (lưu bằng chứng tại `results/integration_check_iv08.json`):",
        )
        add_table_styled(
            doc,
            "**Bảng 4.10 — Kết quả kiểm thử tích hợp đầu-cuối 9 hạng mục (IV-08)**",
            headers=["STT", "Hạng mục kiểm thử tích hợp", "Kết quả đo thực tế", "Trạng thái"],
            rows=[
                ["1", "Số lượng vector tìm kiếm 62 chiều hợp lệ trong CSDL", "`500 / 500` vector", "**ĐẠT**"],
                ["2", "Số lượng vector lưu trữ 66 chiều hợp lệ trong CSDL", "`500 / 500` vector", "**ĐẠT**"],
                ["3", "Kiểm tra giá trị `NaN`/`Inf` trên toàn bộ vector 62D & 66D", "0 giá trị lỗi (`shape62=(500,62)`, `shape66=(500,66)`)", "**ĐẠT**"],
                ["4", "Đối chiếu `feature_norm_params` trong DB với `norm_params.json`", "max|Δmedian| = 0, max|ΔIQR| = 0, n_ref = 500", "**ĐẠT**"],
                ["5", "Ánh xạ đường dẫn tệp âm thanh vào thư mục `BirdDataset600`", "Tìm thấy `500 / 500` tệp âm thanh cục bộ", "**ĐẠT**"],
                ["6", "Khớp hàm khoảng cách vector hóa với `birdfeat.distance()`", "max|Δd| = 4,44 × 10⁻¹⁶", "**ĐẠT**"],
                ["7", "Trích xuất lại 5 tệp WAV và đối chiếu vector trong DB", "Top-1 khớp 100%, max d = 3,27 × 10⁻¹⁶", "**ĐẠT**"],
                ["8", "Trích xuất lại 5 tệp MP3 và đối chiếu vector trong DB", "Top-1 khớp 100%, max d = 4,38 × 10⁻⁵", "**ĐẠT**"],
                ["9", "Ghi phiên mới vào `search_sessions`/`search_results` và đọc lại bằng SQL #3", "Ghi thành công `session_id = 1`, đọc lại đủ 5 hạng", "**ĐẠT**"],
            ],
            col_widths_cm=[1.0, 6.8, 6.2, 2.0],
            alignments=[WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER],
            font_size=9.6,
        )

        add_heading(doc, "Phụ lục B. Kịch bản trình diễn Demo hệ thống (IV-09 & Phần V)", level=1)
        add_bullet(doc, r"**Khởi động giao diện Web Demo:** Chạy lệnh `.\.venv\Scripts\python.exe code\web_app.py`, mở trình duyệt `http://127.0.0.1:5000` và kiểm tra nhãn góc phải hiển thị **`500 loài`**.", ordered_prefix="1. ")
        add_bullet(doc, "**Demo 1 — Truy vấn bản ghi đã có trong CSDL & Kết quả trung gian (4b):** Chuyển sang **`Mẫu có sẵn`**, gõ tìm **`Dẽ mỏ rộng`** → nghe thử âm thanh truy vấn → bấm **`Tìm kiếm`** → chỉ ra Top-1 khớp 100% (d = 0,0000) và mở tab **`Đặc trưng`** để trình bày biểu đồ đóng góp `ZCR / Phổ / MFCC` cùng bảng biến đổi `66D → 62D`.", ordered_prefix="2. ")
        add_bullet(doc, "**Demo 2 — Truy vấn loài chưa có trong CSDL & Đối chiếu Spectrogram:** Gõ tìm **`Chích châu Á`**, bật công tắc **`Loại bản ghi gốc`** (hoặc chuyển sang **`Tải tệp`** kéo thả một tệp tiếng chim mới từ máy) → bấm **`Tìm kiếm`** → phát trực tiếp âm thanh truy vấn và Top-1 (*Mi đuôi dài*), Top-2 (*Chích mày vàng*), Top-3 (*Chích ngực vàng*) → bấm nút **`Phổ`** để mở cửa sổ so sánh Spectrogram song song tại dải 5–6,5 kHz.", ordered_prefix="3. ")
        add_bullet(doc, "**Demo 3 — So sánh độ đo & Kiểm chứng lưu vết CSDL:** Bấm biểu tượng bánh răng **`Thiết lập`** để đổi thử giữa `Euclid 3 nhóm` và `Cosine` nếu giảng viên muốn đối chứng; cuối cùng mở tab **`Lịch sử`** để chứng minh các phiên tìm kiếm đều đã được lưu vào `search_sessions` và `search_results` và phát lại được ngay trên giao diện.", ordered_prefix="4. ")

        out_docx = REPORT_DIR / "bao_cao_phan_4_nguoi_3.docx"
        doc.save(str(out_docx))
        return out_docx


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass
    out = build_docx()
    print(f"ĐÃ XUẤT FILE WORD THÀNH CÔNG: {out} ({out.stat().st_size:,} bytes)")
