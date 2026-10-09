# -*- coding: utf-8 -*-
"""FEFCO 0310 - 2D outputs: DXF (2 blanks in one file) + combined A3 sheet."""
import os

from box0310_core import Params, dieline_sleeve, dieline_cap, layout_cap
from box0210_2d import dim_h, dim_v, g, _font_family, _today, save_sheet_png_svg


def _shift(pts, dx, dy):
    return [(x + dx, y + dy) for (x, y) in pts]


def write_dxf(p: Params, dxf_path: str):
    """1:1 展开图 DXF（围框 + 两盖三张料，v1.0.17：走 core.dxfutil + 真尺寸标注）。"""
    import dxfutil as du
    so, sc, si_s = dieline_sleeve(p)
    co_t, cc_t, cuts_t, ci_t = dieline_cap(p, "top")
    co_b, cc_b, cuts_b, ci_b = dieline_cap(p, "bot")
    dy = -(si_s["blank_h"] + 80.0)          # cap blanks placed below the sleeve
    doc = du.new_doc(layers={"CUT": dict(color=1, lineweight=35),
                             "CREASE": dict(color=5, linetype="DASHED", lineweight=18)})
    msp = doc.modelspace()
    du.poly(msp, so, layer="CUT", close=True)
    cap_set = [(co_b, cc_b, cuts_b, 0.0), (co_t, cc_t, cuts_t, ci_b["blank_w"] + 60.0)]
    for (co, cc, cuts, cdx) in cap_set:
        du.poly(msp, _shift(co, cdx, dy), layer="CUT", close=True)
        for a, b in cc:
            du.seg(msp, (a[0] + cdx, a[1] + dy), (b[0] + cdx, b[1] + dy), layer="CREASE")
        for a, b in cuts:
            du.seg(msp, (a[0] + cdx, a[1] + dy), (b[0] + cdx, b[1] + dy), layer="CUT")
    for a, b in sc:
        du.seg(msp, a, b, layer="CREASE")
    same_caps = abs(p.tc - p.tc2) < 1e-9
    notes = [
        "FEFCO 0310 - Sleeve with Slotted Tray and End-to-End Lid / board t_sleeve=%.1f t_cap_top=%.1f t_cap_bot=%.1f / mm / 1:1"
        % (p.ts, p.tc, p.tc2),
        f"装配外尺寸 {p.L:g}×{p.W:g}×{p.H:g}  盖外 {p.L:g}×{p.W:g} 盖内 {p.L-2*p.tcmax:g}×{p.W-2*p.tcmax:g}",
        f"围框外 {p.sleeve_L:g}×{p.sleeve_W:g}×{p.sleeve_H:g}  制造 {p.sleeve_Lm:g}×{p.sleeve_Wm:g}"
        + ("  两盖相同（只画一份尺寸）" if same_caps else "  两盖不同（见下两行）"),
        f"下盖：中板 {p.cap_Lm_bot:g}×{p.cap_Wm_bot:g} 墙条展开 {p.wall_blank_bot:g}",
        f"上盖：中板 {p.cap_Lm:g}×{p.cap_Wm:g} 墙条展开 {p.wall_blank:g}",
        f"围框展开 {si_s['blank_w']:g}×{si_s['blank_h']:g}；盖展开 {ci_b['blank_w']:g}×{ci_b['blank_h']:g}（下）"
        f" + {ci_t['blank_w']:g}×{ci_t['blank_h']:g}（上）",
        "CUT 层=裁切  CREASE 层=压线（虚线）。原点 = 围框展开料左下。",
    ]
    y_notes = dy - max(ci_t["blank_h"], ci_b["blank_h"]) - 20.0
    du.note_block(msp, notes, (0.0, y_notes), h=6.0, dy=10.0)
    # ---- 真尺寸标注：围框展开长/高 + 两盖展开长/高 + 盖墙条 ----
    du.dim_lin(msp, (0, 0), (si_s["blank_w"], 0), (0, -16.0), text=f"围框展开长 {si_s['blank_w']:g}")
    du.dim_lin(msp, (0, 0), (0, si_s["blank_h"]), (-16.0, 0), angle=90.0,
               text=f"围框展开高 {si_s['blank_h']:g}")
    for (co, cc, cuts, cdx), tag, ci in ((cap_set[0], "下盖", ci_b), (cap_set[1], "上盖", ci_t)):
        du.dim_lin(msp, (cdx, dy), (cdx + ci["blank_w"], dy), (cdx, dy - 16.0),
                   text=f"{tag}展开长 {ci['blank_w']:g}")
        du.dim_lin(msp, (cdx, dy), (cdx, dy + ci["blank_h"]), (cdx - 16.0, dy), angle=90.0,
                   text=f"{tag}展开高 {ci['blank_h']:g}")
    du.save(doc, dxf_path)
    return dxf_path


def param_lines_zh(p: Params, mat_sleeve: str = "BC 双瓦楞纸板",
                   mat_cap: str = "BC 双瓦楞纸板", mat_cap_bot: str = None):
    _, _, si_s = dieline_sleeve(p)
    _, _, _, ci_t = dieline_cap(p, "top")
    _, _, _, ci_b = dieline_cap(p, "bot")
    mat_cap_bot = mat_cap_bot or mat_cap
    same_caps = abs(p.tc - p.tc2) < 1e-9
    area = (si_s["blank_w"] * si_s["blank_h"]
            + ci_t["blank_w"] * ci_t["blank_h"] + ci_b["blank_w"] * ci_b["blank_h"]) / 1e6
    cap_line = (f"盖（×2 同款）：中心 {g(p.cap_Lm)}×{g(p.cap_Wm)} + 四墙；墙深 {g(p.wall_blank)}（BLD）；"
                f"左右墙条全高含四角角片，角片包过相邻墙粘合/打钉" if same_caps else
                f"下盖：中心 {g(p.cap_Lm_bot)}×{g(p.cap_Wm_bot)}，墙深 {g(p.wall_blank_bot)}；"
                f"上盖：中心 {g(p.cap_Lm)}×{g(p.cap_Wm)}，墙深 {g(p.wall_blank)}；四角角片包过相邻墙粘合/打钉")
    return [
        "箱型：FEFCO 0310 围框+两盖（官方名 Sleeve with Slotted Tray and End-to-End Lid）",
        (f"材料：围框 {mat_sleeve} t={g(p.ts)}；盖 {mat_cap} t={g(p.tc)}（参考 GB/T 6544）" if same_caps else
         f"材料：围框 {mat_sleeve} t={g(p.ts)}；下盖 {mat_cap_bot} t={g(p.tc2)}；上盖 {mat_cap} t={g(p.tc)}"),
        f"组装外尺寸：{g(p.L)} × {g(p.W)} × {g(p.H)}（= 盖外尺寸）",
        (f"尺寸链：盖内 = 盖外 − 2·t盖（两盖板厚不同时取较厚盖 {g(p.tcmax)}） = {g(p.L-2*p.tcmax)}×{g(p.W-2*p.tcmax)}；"
         f"围框外 = 盖内 − 2×{g(p.gap)} = {g(p.sleeve_L)}×{g(p.sleeve_W)}；围框制造 {g(p.sleeve_Lm)}×{g(p.sleeve_Wm)}"
         + (f"；较薄盖单边余量 {g(abs(p.tc - p.tc2))}（板厚差）" if abs(p.tc - p.tc2) > 1e-9 else "")),
        f"围框：展开 {g(si_s['blank_w'])} × {g(si_s['blank_h'])}（高 = 外高 − t下盖 − t上盖 = {g(p.sleeve_H)}）；侧缝粘合",
        cap_line,
        (f"两盖：每盖罩深 {g(p.d_cover)}（固定盖高；两盖间围框外露 "
         f"{g(max(0.0, p.sleeve_H - 2 * p.d_cover))}）" if p.cap_h_mode == "fixed" else
         f"两盖端对端：每盖罩深 {g(p.d_cover)}（= 围框高/2"
         f"{'' if p.cover_extra == 0 else ' + ' + g(p.cover_extra)}，两盖在腰线正好对接）"),
        f"用纸：围框 {si_s['blank_w']*si_s['blank_h']/1e6:.4f} + 下盖 {ci_b['blank_w']*ci_b['blank_h']/1e6:.4f}"
        f" + 上盖 {ci_t['blank_w']*ci_t['blank_h']/1e6:.4f} = {area:.4f} m²",
        "楞向：平行组装高度（竖向）",
        "注：样式按 FEFCO 官方图；盖高可固定（默认 100）或取围框高一半；"
        "下盖/上盖可分别选楞（围框按较厚盖配间隙）。",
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
    so, sc, si_s = dieline_sleeve(p)
    gsb = layout_cap(p, "bot")
    gst = layout_cap(p, "top")
    same_caps = abs(p.tc - p.tc2) < 1e-9
    from drawutil import pick_scale, scale_str, scale_tag, wrap_mm
    # ---------------- 版面分区（纸面绝对值 mm，v1.0.15 重做） ----------------
    # 旧写法把 60/80mm 这类**纸面预留**加进数据尺寸再一起除以比例 → 预留被缩小成
    # 预留/比例（1:8 时 80mm 只剩 10mm），视图实际比预算多下探几十毫米，压进说明块/标题栏。
    # 现在：数据尺寸归数据，纸面预留从**可用区**里扣。
    X0, X1 = 40.0, 290.0        # 绘图区左右界（右 290：轴测列 294 之前）
    Y_TOP = 262.0               # 图面顶（图名/副标题之下）
    Y_BOT = 96.0                # 图面底（说明块顶 84 + 12 余量）
    DIM_L = 17.0                # 图形左侧的竖向尺寸列
    GAP_V = 40.0                # 围框与两盖之间的间隔
    DIM_B = 17.0                # 两盖下方的尺寸行
    GAP_C = 10.0                # 两盖并排的间隔
    MRG = 6.0                   # 右侧余量
    if not manual:
        data_w = max(si_s["blank_w"], gsb["W1"] + gst["W1"])
        data_h = si_s["blank_h"] + max(gsb["H1"], gst["H1"])
        scale = pick_scale(data_w, data_h,
                           (X1 - X0) - (DIM_L + GAP_C + MRG),
                           (Y_TOP - Y_BOT) - (GAP_V + DIM_B))

    pw, ph = page
    fig = plt.figure(figsize=(pw / 25.4, ph / 25.4))
    fig._scale_used, fig._scale_auto = scale, not manual
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, pw)
    ax.set_ylim(0, ph)
    ax.set_aspect("equal")
    ax.axis("off")

    # --- sleeve blank (top) ---
    _span = (X1 - X0) - DIM_L - MRG          # 去掉左边尺寸列后的居中净宽
    ox = X0 + DIM_L + max(0.0, (_span - si_s["blank_w"] / scale) / 2.0)
    oy = Y_TOP - si_s["blank_h"] / scale
    T1 = lambda x, y: (ox + x / scale, oy + y / scale)
    sp = [T1(*q) for q in so] + [T1(*so[0])]
    ax.plot([q[0] for q in sp], [q[1] for q in sp], color="k", lw=0.7)
    for (a, b) in sc:
        (xa, ya), (xb, yb) = T1(*a), T1(*b)
        ax.plot([xa, xb], [ya, yb], color="k", lw=0.45, ls=(0, (4, 2.4)))
    xm = lambda a, b: (a + b) / 2.0
    from box0310_core import layout_sleeve
    ls = layout_sleeve(p)
    lab_s = [(xm(0, ls["X1"]), si_s["blank_h"] / 2, "粘舌"),
             (xm(ls["X1"], ls["X2"]), si_s["blank_h"] / 2, "墙 W"),
             (xm(ls["X2"], ls["X3"]), si_s["blank_h"] / 2, "墙 L"),
             (xm(ls["X3"], ls["X4"]), si_s["blank_h"] / 2, "墙 W"),
             (xm(ls["X4"], ls["X5"]), si_s["blank_h"] / 2, "墙 L")]
    for (lx, ly, s) in lab_s:
        sx, sy = T1(lx, ly)
        _strip = (ls["X1"] if s == "粘舌" else
                  (ls["X2"] - ls["X1"] if s == "墙 W" else ls["X3"] - ls["X2"]))
        _put(ax, sx, sy, s, _strip / scale, 6.2)
    for (a, b) in ((0, ls["X1"]), (ls["X1"], ls["X2"]), (ls["X2"], ls["X3"]), (ls["X3"], ls["X4"]), (ls["X4"], ls["X5"])):
        dim_h(ax, T1(a, 0)[0], T1(b, 0)[0], oy - 8.0, g(b - a))
    dim_h(ax, T1(0, 0)[0], T1(ls["X5"], 0)[0], oy - 17.0, "展开长 " + g(ls["X5"]))
    dim_v(ax, T1(0, 0)[1], T1(0, si_s["blank_h"])[1], ox - 8.0, g(si_s["blank_h"]))
    # 视图名放在本体**上方**：写在左侧中部会与竖向尺寸线相交（用户 2026-09-18 反馈）
    ax.text(T1(0, 0)[0] - 14, oy + si_s["blank_h"] / scale + 3.0, "围框（×1）",
            fontsize=7.5, ha="left", color="0.1")

    # --- cap blanks (bottom row: 下盖 / 上盖，板厚不同则尺寸不同) ---
    caps_w = (gsb["W1"] + gst["W1"]) / scale + GAP_C
    cap0 = X0 + DIM_L + max(0.0, (_span - caps_w) / 2.0)
    cap_ox = [cap0, cap0 + gsb["W1"] / scale + GAP_C]
    cap_top_y = oy - GAP_V
    for (k, ox2) in enumerate(cap_ox):
        oy2 = cap_top_y - gsb["H1" if k == 0 else "H1"] / scale if False else cap_top_y - (gsb["H1"] if k == 0 else gst["H1"]) / scale
        which = "bot" if k == 0 else "top"
        co, cc, cuts, ci = dieline_cap(p, which)
        gs = gsb if k == 0 else gst
        wb = gs["wb"]
        T2 = lambda x, y, ox2=ox2: (ox2 + x / scale, oy2 + y / scale)
        cp = [T2(*q) for q in co] + [T2(*co[0])]
        ax.plot([q[0] for q in cp], [q[1] for q in cp], color="k", lw=0.7)
        for (a, b) in cc:
            (xa, ya), (xb, yb) = T2(*a), T2(*b)
            ax.plot([xa, xb], [ya, yb], color="k", lw=0.45, ls=(0, (4, 2.4)))
        for (a, b) in cuts:
            (xa, ya), (xb, yb) = T2(*a), T2(*b)
            ax.plot([xa, xb], [ya, yb], color="k", lw=0.7)
        lab_c = [(gs["cx0"] + p.cap_Lm / 2, gs["cy0"] + p.cap_Wm / 2, "盖顶板"),
                 (wb / 2, gs["H1"] / 2, "盖墙+角片"),
                 (gs["W1"] - wb / 2, gs["H1"] / 2, "盖墙+角片"),
                 (wb / 2, gs["H1"] - wb / 2, "角片"), (wb / 2, wb / 2, "角片")]
        # 右盖的竖向尺寸列画在 cap_ox[1] − 17；左盖右侧的内部标签若会压到它，就省掉这两个标签
        if k == 0 and (GAP_C - 17.0) < (wb / (2.0 * scale) + 3.0):
            lab_c = [it for it in lab_c if it[0] <= gs["W1"] / 2.0]
        for (lx, ly, s) in lab_c:
            sx, sy = T2(lx, ly)
            _strip = wb if s != "盖顶板" else min(p.cap_Lm, p.cap_Wm)
            _put(ax, sx, sy, s, _strip / scale, 5.6)
        cap_name = ("下盖" if k == 0 else "上盖（与下盖同款）") if same_caps else ("下盖" if k == 0 else "上盖")
        ax.text(ox2, oy2 + gs["H1"] / scale + 5, cap_name, fontsize=7.0, ha="left", color="0.1")
        if k == 0 or not same_caps:
            for (a, b) in ((gs["W0"], gs["cx0"]), (gs["cx0"], gs["cx1"]), (gs["cx1"], gs["W1"])):
                dim_h(ax, T2(a, 0)[0], T2(b, 0)[0], oy2 - 8.0, g(b - a))
            dim_h(ax, T2(gs["W0"], 0)[0], T2(gs["W1"], 0)[0], oy2 - 17.0, "展开长 " + g(gs["W1"]))
            for (a, b) in ((gs["H0"], gs["cy0"]), (gs["cy0"], gs["cy1"]), (gs["cy1"], gs["H1"])):
                dim_v(ax, T2(0, a)[1], T2(0, b)[1], ox2 - 7.0, g(b - a))
            dim_v(ax, T2(0, gs["H0"])[1], T2(0, gs["H1"])[1], ox2 - 17.0, "展开高 " + g(gs["H1"]))

    # --- title / legend / notes ---
    ax.text(pw / 2, ph - 20, meta.get("title", "FEFCO 0310 围框+两盖 · 展开图 + 轴测图"),
            ha="center", va="center", fontsize=13, fontweight="bold")
    _cap_t = (f"盖 t={g(p.tc)}" if abs(p.tc - p.tc2) < 1e-9
              else f"上盖 t={g(p.tc)} / 下盖 t={g(p.tc2)}")
    ax.text(pw / 2, ph - 27,
            meta.get("caption",
                     f"围框 t={g(p.ts)} · {_cap_t} · 组装外尺寸 {g(p.L)}×{g(p.W)}×{g(p.H)}"
                     f" · {scale_tag(scale, not manual)} · 单位 mm · {_today()} · 生成：{author}"),
            ha="center", va="center", fontsize=8)
    ax.text(38.0, 89.0, f"图例：实线 = 裁切切口；虚线 = 压线（折痕）；尺寸单位 mm；图样比例 = 纸上 1:{scale:g}",
            ha="left", va="top", fontsize=6.8, color="0.0", fontweight="bold")
    lines = meta.get("param_lines") or param_lines_zh(
        p, meta.get("mat_sleeve", "BC 双瓦楞纸板"), meta.get("mat_cap", "BC 双瓦楞纸板"),
        meta.get("mat_cap_bot"))
    # 说明块：**一律折到标题栏左侧**（标题栏占 x ≥ 228；38 + 185 = 223 < 228），
    # 换行后行数变多也不会横向越界（v1.0.15）。纵向从 84 往下排，底线 16。
    note_lines = []
    for s in lines:
        note_lines.extend(wrap_mm(s, 185.0, 6.2))
    _lh = 4.0
    if 84.0 - len(note_lines) * _lh < 16.0:      # 极端长文时压行距，保证不越下框
        _lh = max(3.2, (84.0 - 16.0) / max(1, len(note_lines)))
    for i, s in enumerate(note_lines):
        ax.text(38.0, 84.0 - i * _lh, s, ha="left", va="top", fontsize=6.2, color="0.1")
    ax.text(38.0, 14.0, f"字体：{fam}（{fpath or 'fallback'}）", fontsize=5.2, color="0.45")

    from box0310_core import panels, lift_items
    from box0210_3d import add_iso_panels, build_items_from
    ic = items_closed if items_closed is not None else build_items_from(panels(p), False)
    io = items_open if items_open is not None else lift_items(lift_items(ic, "cap_bot", -70.0), "cap_top", 110.0)
    add_iso_panels(fig, ic, io, cap1="组装状态（等轴测）",
                   cap2="爆炸图（上盖 · 围框 · 下盖分离）")
    from dwgframe import draw_frame
    draw_frame(fig, page=page,
               name=meta.get("dwg_name") or meta.get("name") or f"FEFCO 0310 围框+两盖 {p.L:g}×{p.W:g}×{p.H:g}",
               material=meta.get("dwg_material") or meta.get("material") or f"BC 双瓦楞 t={p.tc:g}（可折叠）",
               dwgno=meta.get("dwg_no") or meta.get("dwgno") or "0310-BC-400x300x200",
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
    outdir = sys.argv[1] if len(sys.argv) > 1 else r"D:/Tools/tmp/fefco0210_build/out0310"
    os.makedirs(outdir, exist_ok=True)
    dxf = write_dxf(p, os.path.join(outdir, "01_展开图_dieline_1-1.dxf"))
    print("DXF:", dxf, os.path.getsize(dxf), "bytes")
    fig = build_sheet(p)
    for f in save_sheet_png_svg(fig, os.path.join(outdir, "01_图纸-展开图+轴测图_A3")):
        print("SHEET:", f, os.path.getsize(f), "bytes")
