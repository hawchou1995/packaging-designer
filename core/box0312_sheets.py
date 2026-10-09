# -*- coding: utf-8 -*-
"""FEFCO 0312 - 2D outputs: DXF (base + lid blanks) + combined A3 sheet.

Lid = flat-top telescoping cap (centre panel + 4 walls, wrap corners, glue/staple).
Base = HSC (tube + bottom flaps, outer flaps meet).
"""
import os

from box0312_core import Params, dieline_base, dieline_lid, layout_lid, _layout_strip
from box0210_2d import dim_h, dim_v, g, _font_family, _today, save_sheet_png_svg


def _shift(pts, dx, dy):
    return [(x + dx, y + dy) for (x, y) in pts]


def write_dxf(p: Params, dxf_path: str):
    """1:1 展开图 DXF（底箱 + 天盖两张料，v1.0.17：走 core.dxfutil + 真尺寸标注）。"""
    import dxfutil as du
    bo, bc, bi = dieline_base(p)
    lo, lc, lcuts, li = dieline_lid(p)
    dx = bi["blank_w"] + 80.0               # lid blank placed right of the base blank
    doc = du.new_doc(layers={"CUT": dict(color=1, lineweight=35),
                             "CREASE": dict(color=5, linetype="DASHED", lineweight=18)})
    msp = doc.modelspace()
    du.poly(msp, _shift(bo, 0, -li["blank_h"]), layer="CUT", close=True)
    du.poly(msp, _shift(lo, dx, -li["blank_h"]), layer="CUT", close=True)
    for a, b in bc:
        du.seg(msp, (a[0], a[1] - li["blank_h"]), (b[0], b[1] - li["blank_h"]), layer="CREASE")
    for a, b in lc:
        du.seg(msp, (a[0] + dx, a[1] - li["blank_h"]), (b[0] + dx, b[1] - li["blank_h"]),
               layer="CREASE")
    for a, b in lcuts:
        du.seg(msp, (a[0] + dx, a[1] - li["blank_h"]), (b[0] + dx, b[1] - li["blank_h"]),
               layer="CUT")
    notes = [
        "FEFCO 0312 - HSC base + flat-top telescoping lid / board t_base=%.1f t_lid=%.1f / mm / 1:1"
        % (p.tb, p.tl),
        f"装配外尺寸 {p.L:g}×{p.W:g}×{p.H:g}  天盖外 {p.L:g}×{p.W:g} 天盖内 {p.L-2*p.tl:g}×{p.W-2*p.tl:g}",
        f"底箱外 {p.base_L:g}×{p.base_W:g}  制造 {p.base_Lm:g}×{p.base_Wm:g}  摇盖 {p.base_fo:g}/{p.base_fi:g}",
        f"天盖：中板 {p.lid_Lm:g}×{p.lid_Wm:g} 墙条展开 {p.lid_wall_blank:g}（罩深 {p.cover_depth:g}）四角包角粘/钉",
        f"左料 = 底箱 {bi['blank_w']:g}×{bi['blank_h']:g}；右料 = 天盖 {li['blank_w']:g}×{li['blank_h']:g}",
        "CUT 层=裁切  CREASE 层=压线（虚线）。天盖料在右，底箱料在左（同一基线）。",
    ]
    y_notes = -li["blank_h"] - 25.0
    du.note_block(msp, notes, (0.0, y_notes), h=6.0, dy=10.0)
    # ---- 真尺寸标注：底箱 / 天盖 展开长/高 ----
    y0 = -li["blank_h"]
    du.dim_lin(msp, (0, y0), (bi["blank_w"], y0), (0, y0 - 16.0), text=f"底箱展开长 {bi['blank_w']:g}")
    du.dim_lin(msp, (0, y0), (0, y0 + bi["blank_h"]), (-16.0, y0), angle=90.0,
               text=f"底箱展开高 {bi['blank_h']:g}")
    du.dim_lin(msp, (dx, y0), (dx + li["blank_w"], y0), (dx, y0 - 16.0),
               text=f"天盖展开长 {li['blank_w']:g}")
    du.dim_lin(msp, (dx, y0), (dx, y0 + li["blank_h"]), (dx + li["blank_w"] + 16.0, y0),
               angle=90.0, text=f"天盖展开高 {li['blank_h']:g}")
    du.save(doc, dxf_path)
    return dxf_path


def param_lines_zh(p: Params, mat_base: str = "BC 双瓦楞纸板", mat_lid: str = "BC 双瓦楞纸板"):
    _, _, bi = dieline_base(p)
    _, _, _, li = dieline_lid(p)
    area = (bi["blank_w"] * bi["blank_h"] + li["blank_w"] * li["blank_h"]) / 1e6
    return [
        "箱型：FEFCO 0312 有底无盖+盖（官方名 Half Slotted Container with Lid）",
        f"材料：底箱 {mat_base} t={g(p.tb)}；天盖 {mat_lid} t={g(p.tl)}（参考 GB/T 6544）",
        f"组装外尺寸：{g(p.L)} × {g(p.W)} × {g(p.H)}（= 天盖外尺寸）",
        f"尺寸链：盖内 = 盖外 − 2·t盖 = {g(p.L-2*p.tl)}×{g(p.W-2*p.tl)}；底箱外 = 盖内 − 2×{g(p.gap)} = {g(p.base_L)}×{g(p.base_W)}；底箱制造 {g(p.base_Lm)}×{g(p.base_Wm)}",
        f"底箱（HSC，摇盖底）：围框高 {g(p.base_Hm)}（= 外高 − t底）+ 下摇盖（外 {g(p.base_fo)} = W制/2+{g(p.flap_gain)}；内 {g(p.base_fi)}）；开槽 {g(p.slot_w)}",
        f"天盖（平顶罩盖）：顶板 {g(p.lid_Lm)}×{g(p.lid_Wm)}，四墙墙深 {g(p.lid_wall_blank)}（罩深 {g(p.cover_depth)}）；左右墙条全高含四角角片，包角后粘合/打钉；上表面平整",
        f"展开：底箱 {g(bi['blank_w'])}×{g(bi['blank_h'])}；天盖 {g(li['blank_w'])}×{g(li['blank_h'])}",
        f"用纸：底箱 {bi['blank_w']*bi['blank_h']/1e6:.4f} + 天盖 {li['blank_w']*li['blank_h']/1e6:.4f} = {area:.4f} m²",
        "楞向：平行组装高度（竖向）",
        "注：底箱为摇盖对接底；天盖为平顶罩盖（顶面无缝）；样式按 FEFCO 官方口径 + 双瓦楞放大系数。",
    ]


def _fits(txt, strip_mm, fontsize, min_mm=1.0):
    """板面文字在图纸上是否放得下（纸面 mm）。"""
    est = 0.0
    for ch in str(txt):
        est += fontsize * 0.3528 * (1.0 if ord(ch) > 0x2E80 else 0.55)
    return est <= strip_mm - min_mm


def _put(ax, x, y, txt, strip_mm, fontsize, color="0.15", min_mm=1.0):
    """放得下才画：宁可少一个板面字，也不让它压折线。"""
    if _fits(txt, strip_mm, fontsize, min_mm):
        ax.text(x, y, txt, fontsize=fontsize, ha="center", va="center", color=color)
        return True
    return False


def build_sheet(p: Params, scale: float = None, page=(420.0, 297.0),
                items_closed=None, items_open=None, meta: dict = None):
    meta = meta or {}
    author = meta.get("author", "包装周哥")
    manual = scale is not None and float(scale) > 0
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fam, fpath = _font_family()
    bo, bc, bi = dieline_base(p)
    lo, lc, lcuts, li = dieline_lid(p)
    gl = layout_lid(p)
    from drawutil import pick_scale, scale_str, scale_tag
    # 版面横向预算（纸面绝对值）。右侧轴测图的实际左界约 x=305.8，
    # 天盖图的竖向尺寸列排进「底箱 / 天盖」之间的间隔里 —— 原来排在天盖图右侧，
    # 大箱（1:20）时尺寸线直接伸进轴测图（用户 2026-09-18 反馈的干涉）。
    XD0, XD1 = 42.0, 302.0
    GAP_BL = 17.0                       # 两图间隔：天盖尺寸列(约 12.6mm) + 余量
    if not manual:
        scale = pick_scale(bi["blank_w"] + li["blank_w"],
                           max(bi["blank_h"], li["blank_h"]),
                           XD1 - XD0 - GAP_BL, 166.0)

    pw, ph = page
    fig = plt.figure(figsize=(pw / 25.4, ph / 25.4))
    fig._scale_used, fig._scale_auto = scale, not manual
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, pw)
    ax.set_ylim(0, ph)
    ax.set_aspect("equal")
    ax.axis("off")
    xm = lambda a, b: (a + b) / 2.0

    # ---------------- base blank (left) ----------------
    _span = (bi["blank_w"] + li["blank_w"]) / scale + GAP_BL
    ox = XD0 + max(0.0, ((XD1 - XD0) - _span) / 2.0)
    oy = 262.0 - bi["blank_h"] / scale
    T1 = lambda x, y: (ox + x / scale, oy + y / scale)
    sp = [T1(*q) for q in bo] + [T1(*bo[0])]
    ax.plot([q[0] for q in sp], [q[1] for q in sp], color="k", lw=0.7)
    for (a, b) in bc:
        (xa, ya), (xb, yb) = T1(*a), T1(*b)
        ax.plot([xa, xb], [ya, yb], color="k", lw=0.45, ls=(0, (4, 2.4)))
    lb = _layout_strip(p, p.base_Wm, p.base_Lm, p.base_Hm, p.glue_inset)
    lab_b = [(xm(0, lb["X1"]), lb["Y1"] / 2, "粘舌"),
             (xm(lb["X1"], lb["X2"]), lb["Y1"] / 2, "端板 W"),
             (xm(lb["X2"], lb["X3"]), lb["Y1"] / 2, "侧板 L"),
             (xm(lb["X3"], lb["X4"]), lb["Y1"] / 2, "端板 W"),
             (xm(lb["X4"], lb["X5"]), lb["Y1"] / 2, "侧板 L"),
             (xm(lb["X1"], lb["X2"] - lb["s"]), lb["Y0"] - p.base_fi * 0.5, "内摇盖"),
             (xm(lb["X2"] + lb["s"], lb["X3"] - lb["s"]), lb["Y0"] - p.base_fo * 0.5, "外摇盖"),
             (xm(lb["X3"] + lb["s"], lb["X4"] - lb["s"]), lb["Y0"] - p.base_fi * 0.5, "内摇盖"),
             (xm(lb["X4"] + lb["s"], lb["X5"]), lb["Y0"] - p.base_fo * 0.5, "外摇盖")]
    _areas_b = {"粘舌": lb["X1"], "端板 W": lb["X2"] - lb["X1"], "侧板 L": lb["X3"] - lb["X2"],
                "内摇盖": p.base_fi, "外摇盖": p.base_fo}
    for (lx, ly, s) in lab_b:
        sx, sy = T1(lx, ly)
        _put(ax, sx, sy, s, _areas_b.get(s, 999.0) / scale, 5.8)
    yb1 = T1(0, lb["Y0"] - p.base_fo)[1] - 7.0
    yb2 = T1(0, lb["Y0"] - p.base_fo)[1] - 15.0
    for i in range(5):
        a = [lb["X0"], lb["X1"], lb["X2"], lb["X3"], lb["X4"], lb["X5"]][i]
        b = [lb["X0"], lb["X1"], lb["X2"], lb["X3"], lb["X4"], lb["X5"]][i + 1]
        dim_h(ax, T1(a, 0)[0], T1(b, 0)[0], yb1, g(b - a))
    dim_h(ax, T1(lb["X0"], 0)[0], T1(lb["X5"], 0)[0], yb2, "展开长 " + g(lb["X5"] - lb["X0"]))
    dim_v(ax, T1(0, lb["Y0"] - p.base_fo)[1], T1(0, lb["Y0"])[1], ox - 7.0, g(p.base_fo))
    dim_v(ax, T1(0, lb["Y0"])[1], T1(0, lb["Y1"])[1], ox - 7.0, g(lb["Y1"]))
    ax.text(max(36.0, ox - 12.0), oy + bi["blank_h"] / scale + 2.5, "底箱（HSC，×1）",
            fontsize=7.0, ha="left", color="0.1")

    # ---------------- lid blank (right) ----------------
    ox2 = ox + bi["blank_w"] / scale + GAP_BL
    oy2 = 262.0 - li["blank_h"] / scale
    T2 = lambda x, y: (ox2 + x / scale, oy2 + y / scale)
    lp = [T2(*q) for q in lo] + [T2(*lo[0])]
    ax.plot([q[0] for q in lp], [q[1] for q in lp], color="k", lw=0.7)
    for (a, b) in lc:
        (xa, ya), (xb, yb) = T2(*a), T2(*b)
        ax.plot([xa, xb], [ya, yb], color="k", lw=0.45, ls=(0, (4, 2.4)))
    for (a, b) in lcuts:
        (xa, ya), (xb, yb) = T2(*a), T2(*b)
        ax.plot([xa, xb], [ya, yb], color="k", lw=0.7)
    wb = gl["wb"]
    lab_l = [(gl["cx0"] + p.lid_Lm / 2, gl["cy0"] + p.lid_Wm / 2, "盖顶板"),
             (wb / 2, gl["H1"] / 2, "盖墙+角片"),
             (gl["W1"] - wb / 2, gl["H1"] / 2, "盖墙+角片"),
             (wb / 2, gl["H1"] - wb / 2, "角片"), (wb / 2, wb / 2, "角片")]
    for (lx, ly, s) in lab_l:
        sx, sy = T2(lx, ly)
        _strip = wb if s != "盖顶板" else min(p.lid_Lm, p.lid_Wm)
        _put(ax, sx, sy, s, _strip / scale, 5.8)
    for (a, b) in ((gl["W0"], gl["cx0"]), (gl["cx0"], gl["cx1"]), (gl["cx1"], gl["W1"])):
        dim_h(ax, T2(a, 0)[0], T2(b, 0)[0], oy2 - 7.0, g(b - a))
    dim_h(ax, T2(gl["W0"], 0)[0], T2(gl["W1"], 0)[0], oy2 - 15.0, "展开长 " + g(gl["W1"] - gl["W0"]))
    # 天盖竖向尺寸列：排在**两图之间的间隔**里（靠天盖左端），数字放在尺寸线左侧。
    # 排到天盖右侧时，大箱比例下会伸进右侧轴测图。
    xr = T2(gl["W0"], 0)[0] - 5.0
    for (a, b) in ((gl["H0"], gl["cy0"]), (gl["cy0"], gl["cy1"]), (gl["cy1"], gl["H1"])):
        dim_v(ax, T2(0, a)[1], T2(0, b)[1], xr, g(b - a), off=-2.6)
    dim_v(ax, T2(0, gl["H0"])[1], T2(0, gl["H1"])[1], xr - 5.0, "展开高 " + g(gl["H1"]),
          off=-2.6)
    ax.text(T2(gl["W1"], 0)[0] + 6.0, oy2 + gl["H1"] / scale + 2.5, "天盖·平顶罩盖（×1）",
            fontsize=7.0, ha="right", color="0.1")

    # ---------------- title / legend / notes ----------------
    ax.text(pw / 2, ph - 20, meta.get("title", "FEFCO 0312 有底无盖+盖 · 展开图 + 轴测图"),
            ha="center", va="center", fontsize=13, fontweight="bold")
    ax.text(pw / 2, ph - 27,
            meta.get("caption",
                     f"底箱 t={g(p.tb)} / 天盖 t={g(p.tl)} · 组装外尺寸 {g(p.L)}×{g(p.W)}×{g(p.H)}"
                     f" · {scale_tag(scale, not manual)} · 单位 mm · {_today()} · 生成：{author}"),
            ha="center", va="center", fontsize=8)
    ax.text(38.0, 89.0, f"图例：实线 = 裁切切口；虚线 = 压线（折痕）；尺寸单位 mm；图样比例 = 纸上 1:{scale:g}",
            ha="left", va="top", fontsize=6.8, color="0.0", fontweight="bold")
    lines = meta.get("param_lines") or param_lines_zh(
        p, meta.get("mat_base", "BC 双瓦楞纸板"), meta.get("mat_lid", "BC 双瓦楞纸板"))
    for i, s in enumerate(lines):
        ax.text(38.0, 84.0 - i * 4.0, s, ha="left", va="top", fontsize=6.2, color="0.1")
    ax.text(38.0, 14.0, f"字体：{fam}（{fpath or 'fallback'}）", fontsize=5.2, color="0.45")

    from box0312_core import panels, lift_items
    from box0210_3d import add_iso_panels, build_items_from
    ic = items_closed if items_closed is not None else build_items_from(panels(p), False)
    io = items_open if items_open is not None else lift_items(ic, "lid", 120.0)
    add_iso_panels(fig, ic, io, cap1="组装状态（等轴测）", cap2="爆炸图（天盖提起）")
    from dwgframe import draw_frame
    draw_frame(fig, page=page,
               name=meta.get("dwg_name") or meta.get("name") or f"FEFCO 0312 有底无盖+平顶罩盖 {p.L:g}×{p.W:g}×{p.H:g}",
               material=meta.get("dwg_material") or meta.get("material") or f"BC 双瓦楞 t={p.tl:g}（可折叠）",
               dwgno=meta.get("dwg_no") or meta.get("dwgno") or "0312-BC-400x300x200",
               version=meta.get("dwg_version") or "A",
               scale_str=scale_str(scale), sheet="A3",
               company=meta.get("company", "上海银轮热交换系统有限公司"),
               designed=meta.get("designed", ""), drawn=meta.get("drawn", ""),
               proofed=meta.get("proofed", ""), checked=meta.get("checked", ""),
               process=meta.get("process", ""), standard=meta.get("standard", ""),
               approved=meta.get("approved", ""), date=meta.get("date", ""))
    return fig


if __name__ == "__main__":
    import sys
    p = Params()
    outdir = sys.argv[1] if len(sys.argv) > 1 else r"D:/Tools/tmp/fefco0210_build/out0312"
    os.makedirs(outdir, exist_ok=True)
    dxf = write_dxf(p, os.path.join(outdir, "01_展开图_dieline_1-1.dxf"))
    print("DXF:", dxf, os.path.getsize(dxf), "bytes")
    fig = build_sheet(p)
    for f in save_sheet_png_svg(fig, os.path.join(outdir, "01_图纸-展开图+轴测图_A3")):
        print("SHEET:", f, os.path.getsize(f), "bytes")
