# -*- coding: utf-8 -*-
"""pallet_draw —— 托盘 A3 图纸（v1.0.17 新增）。

版式（第一角投影，A3 横向 420×297，GB 图框见 core/dwgframe.py）：
  A 俯视图（左上）：面板板条/满铺 + 纵梁/横撑/垫块（虚线=被面板遮住）+ 进叉方向标注
  B 主视图（左下，沿宽向看）：面板 + 长向构件（纵梁）—— 标注总长/板厚/墩高
  C 侧视图（中下，沿长向看）：面板 + 构件端面 —— **此处看得到叉孔净宽与相邻间距**
  D 轴测图（右上）+ IPPC 标识牌（仅实木）
  E 技术要求（左下角，折行到标题栏左侧）：pallet_core.compliance_lines + 逐条校核提示

硬边界（与 layout_check.py 的 FRAME / TITLE_BLOCK 保持一致，改一处必须改两处）：
  内容必须落在内框 x ∈ [32, 408]、y ∈ [12, 285] 内；标题栏占 x ≥ 228 且 y ≤ 68。
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle

from dwgframe import draw_frame
from box0210_2d import dim_h, dim_v, _font_family
from drawutil import pick_scale, scale_str, wrap_mm, SCALES
import pallet_core as pc
import pallet_model as pm

# ---- 版面分区（纸面 mm）：(x0, y0, 可用宽, 可用高) ----
REG_A = (58.0, 146.0, 196.0, 136.0)     # 俯视（左上）
REG_B = (58.0, 86.0, 196.0, 56.0)       # 主视（左下）
REG_C = (278.0, 86.0, 126.0, 56.0)      # 侧视（中下）
REG_D = (270.0, 150.0, 134.0, 132.0)    # 轴测（右上）
REG_NOTE = (36.0, 14.0, 186.0, 66.0)    # 技术要求（右端 222 < 标题栏 228）
FRAME_BOX = (32.0, 12.0, 408.0, 285.0)  # 内框（与 layout_check 同值）


def _wrap(s, width_mm, fs):
    return wrap_mm(s, width_mm, fs)


def _iso(x, y, z):
    """轴测投影；托盘采用 x/y 轴各 ±30°、z 轴竖直的等轴测平面基。"""
    return ((x - y) * 0.8660254, (x + y) * 0.5 + z)


def _iso_box(ax, x0, y0, z0, dx, dy, dz, s, ox, oy, top=True, front=True, left=True,
             fc_top="0.90", fc_front="0.78", fc_left="0.66", ec="k", lw=0.5):
    """画相机可见的顶面、y=y0 面和 x=x0 面。"""
    def P(x, y, z):
        u, v = _iso(x, y, z)
        return (ox + u * s, oy + v * s)

    if top:
        pts = [P(x0, y0, z0 + dz), P(x0 + dx, y0, z0 + dz),
               P(x0 + dx, y0 + dy, z0 + dz), P(x0, y0 + dy, z0 + dz)]
        ax.add_patch(Polygon(pts, closed=True, facecolor=fc_top, edgecolor=ec, lw=lw, zorder=21))
    if front:
        pts = [P(x0, y0, z0), P(x0 + dx, y0, z0), P(x0 + dx, y0, z0 + dz), P(x0, y0, z0 + dz)]
        ax.add_patch(Polygon(pts, closed=True, facecolor=fc_front, edgecolor=ec, lw=lw, zorder=21))
    if left:
        # 由投影基底可知相机从 x-min / y-min / z-max 一侧观察；x-max 是背面。
        pts = [P(x0, y0, z0), P(x0, y0 + dy, z0),
               P(x0, y0 + dy, z0 + dz), P(x0, y0, z0 + dz)]
        ax.add_patch(Polygon(pts, closed=True, facecolor=fc_left, edgecolor=ec, lw=lw, zorder=21))

def _st_tag(state):
    return {"四向可用（优选档）": "优选", "可用（仅适配手动液压叉车）": "勉强",
            "不可用": "不可"}.get(state, state)


def _merge_ranges(ranges):
    out = []
    for a, b in sorted(ranges):
        if b <= a:
            continue
        if out and a <= out[-1][1] + 1e-8:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _support_projection(model_items, axis):
    """正投影静态支撑实体到 x-z 或 y-z 面，合并同一高度的相接轮廓。"""
    levels = {}
    for item in model_items:
        if item["group"] != "static":
            continue
        dx, dy, dz = item["size"]
        cx, cy, cz = item["center"]
        lo, hi = ((cx - dx / 2.0, cx + dx / 2.0) if axis == "x"
                  else (cy - dy / 2.0, cy + dy / 2.0))
        z0, z1 = cz - dz / 2.0, cz + dz / 2.0
        key = (round(z0, 7), round(z1, 7))
        levels.setdefault(key, []).append((lo, hi))
    return [(a, b, z0, z1) for (z0, z1), ranges in sorted(levels.items())
            for a, b in _merge_ranges(ranges)]


def _draw_deck_elevation(ax, rects, axis, x0, y0, z0, thickness, scale,
                         facecolor, zorder):
    intervals = []
    for rx, ry, dx, dy in rects:
        intervals.append((rx, rx + dx) if axis == "x" else (ry, ry + dy))
    for a, b in _merge_ranges(intervals):
        ax.add_patch(Rectangle((x0 + a * scale, y0 + z0 * scale),
                               (b - a) * scale, thickness * scale,
                               facecolor=facecolor, edgecolor="k", lw=0.8, zorder=zorder))


def _draw_iso(ax, p, d, box, scale_to=None, want_title=True, bottom_res=0.0):
    """把同一份 STEP/STL 实体投影进 box，并为标识牌保留底栏。"""
    x0, y0, bw, bh = box
    diag_w = (p.L + p.W) * 0.8660254
    diag_h = (p.L + p.W) * 0.5 + p.H
    top_res = 8.0 if want_title else 2.0
    sc = min((bw - 18.0) / max(diag_w, 1e-6),
             (bh - top_res - bottom_res - 12.0) / max(diag_h, 1e-6))
    if scale_to:
        sc = min(sc, scale_to)
    # Projected x-min occurs at (0,W,0); y-min is (0,0,0).
    ox = x0 + 9.0 + 0.8660254 * p.W * sc
    oy = y0 + 8.0 + bottom_res
    if want_title:
        ax.text(x0 + bw / 2.0, y0 + bh - 3.0, "轴测图（装配态）",
                fontsize=8, ha="center", va="top")

    items = pm.items(p, d)
    for group in ("bot", "static", "top"):
        layer_items = [it for it in items if it["group"] == group]
        # Back-to-front within each physical layer; deck layers bracket the supports.
        layer_items.sort(key=lambda it: it["center"][0] - it["center"][1] + it["center"][2])
        for it in layer_items:
            dx, dy, dz = it["size"]
            cx, cy, cz = it["center"]
            is_support = group == "static"
            _iso_box(ax, cx - dx / 2.0, cy - dy / 2.0, cz - dz / 2.0,
                     dx, dy, dz, sc, ox, oy,
                     fc_top="0.80" if is_support else "0.90",
                     fc_front="0.70" if is_support else "0.78",
                     fc_left="0.60" if is_support else "0.66")
    return sc


def build_sheet(p, d, scale=None, page=(420.0, 297.0), meta=None):
    meta = meta or {}
    fam = pc.PL.FAMILIES[p.family]
    st = pc.PL.STRUCTS[p.struct]
    manual = scale is not None and float(scale) > 0

    # ---- 比例：三视图共用一个「三段都装得下」的最大档 ----
    if manual:
        scale = float(scale)
    else:
        sA = pick_scale(p.L, p.W, REG_A[2] - 16.0, REG_A[3] - 30.0, SCALES)
        sB = pick_scale(p.L, p.H, REG_B[2] - 16.0, REG_B[3] - 34.0, SCALES)
        sC = pick_scale(p.W, p.H, REG_C[2] - 16.0, REG_C[3] - 34.0, SCALES)
        scale = max(sA, sB, sC)
    s = 1.0 / scale

    _fname, _fpath = _font_family()
    fig = plt.figure(figsize=(page[0] / 25.4, page[1] / 25.4))
    draw_frame(fig, page=page,
               name=meta.get("dwg_name") or
               f"托盘 {p.L:g}×{p.W:g}×{p.H:g} · {st['name']} · {pc.PL.ENTRY[p.entry]['name']}",
               material=meta.get("dwg_material") or f"{fam['name']}（{fam['cls']}）",
               dwgno=meta.get("dwg_no") or f"PLT-{p.L:g}x{p.W:g}x{p.H:g}-{p.struct}",
               version=meta.get("dwg_version") or "A",
               scale_str=scale_str(scale), sheet="A3",
               company=meta.get("company", "上海银轮热交换系统有限公司"),
               designed=meta.get("designed", ""), drawn=meta.get("drawn", ""),
               proofed=meta.get("proofed", ""), checked=meta.get("checked", ""),
               process=meta.get("process", ""), standard=meta.get("standard", ""),
               approved=meta.get("approved", ""), date=meta.get("date", ""))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, page[0])
    ax.set_ylim(0, page[1])
    ax.axis("off")
    ax.set_zorder(10)
    ax.patch.set_alpha(0.0)
    fig._scale_used, fig._scale_auto = scale, not manual

    # ================================================================ A 俯视图
    # 纵向锚定：视图名在顶部，L 尺寸压在其下，图形再往下 —— 全部钳在内框里。
    ax0 = REG_A[0]
    ay_top = REG_A[1] + REG_A[3] - 24.0          # 图形上边（上留 24：视图名 + L 尺寸）
    ay0 = ay_top - p.W * s                       # 图形下边
    deck_label = ("塑料整体面板" if p.family == "plastic" else
                  "双层板条" if d["top_support_n"] else
                  "满铺" if d["deck_top_solid"] else "板条")
    ax.text(ax0, REG_A[1] + REG_A[3] - 1.0,
            f"俯视图（{st['name']}｜{deck_label}）"
            f"　进叉方向：短边 {_st_tag(d['state_x'])}｜长边 {_st_tag(d['state_y'])}",
            fontsize=8, ha="left", va="top", zorder=13)
    dim_h(ax, ax0, ax0 + p.L * s, ay_top + 13.0, f"{p.L:g}", off=1.6)
    for x0, y0, dx, dy in d["deck_top_rects"]:
        ax.add_patch(Rectangle((ax0 + x0 * s, ay0 + y0 * s), dx * s, dy * s,
                               facecolor="0.94", edgecolor="k", lw=0.7 if not d["deck_top_solid"] else 0.9,
                               zorder=11))
    # 九脚纵向承载条位于横铺板之下：遮挡段虚线、板缝可见段实线。
    for x0, y0, dx, dy in d["top_support_rects"]:
        for edge_y in (y0, y0 + dy):
            if edge_y <= 1e-7 or edge_y >= p.W - 1e-7:
                continue
            cursor = x0
            for tx, ty, tdx, tdy in d["deck_top_rects"]:
                if not (ty + 1e-7 < edge_y < ty + tdy - 1e-7):
                    continue
                a, b = max(x0, tx), min(x0 + dx, tx + tdx)
                if b <= a + 1e-7:
                    continue
                if a > cursor + 1e-7:
                    ax.plot([ax0 + cursor * s, ax0 + a * s], [ay0 + edge_y * s] * 2,
                            lw=0.6, color="0.20", zorder=12)
                ax.plot([ax0 + a * s, ax0 + b * s], [ay0 + edge_y * s] * 2,
                        ls=(0, (4, 2)), lw=0.6, color="0.20", zorder=12)
                cursor = max(cursor, b)
            if cursor < x0 + dx - 1e-7:
                ax.plot([ax0 + cursor * s, ax0 + (x0 + dx) * s],
                        [ay0 + edge_y * s] * 2, lw=0.6, color="0.20", zorder=12)
    if not d["deck_top_solid"] and d["deck_n_top"] > 1:
        if d["deck_axis"] == "x":
            _x0, _y0, dx, _dy = d["deck_top_rects"][0]
            _x1, _y1, _dx1, _dy1 = d["deck_top_rects"][1]
            dim_h(ax, ax0, ax0 + dx * s, ay0 - 9.0, f"{p.b:g}", off=1.4)
            dim_h(ax, ax0 + dx * s, ax0 + _x1 * s, ay0 - 9.0,
                  f"{d['deck_gap_actual']:g}", off=-4.4)
        else:
            _x0, yfirst, _dx, dy = d["deck_top_rects"][0]
            _x1, ysecond, _dx1, _dy1 = d["deck_top_rects"][1]
            dim_v(ax, ay0 + yfirst * s, ay0 + (yfirst + dy) * s,
                  ax0 + p.L * s + 9.0, f"{p.b:g}", off=0.0)
            dim_v(ax, ay0 + (yfirst + dy) * s, ay0 + ysecond * s,
                  ax0 + p.L * s + 9.0, f"{d['deck_gap_actual']:g}", off=0.0)
    # 支撑投影用虚线表示，实体位置与装配模型同源。
    for (b0, b1) in d["bands_x"]:
        for e in (b0, b1):
            ax.plot([ax0, ax0 + p.L * s], [ay0 + e * s] * 2,
                    ls=(0, (5, 2.5)), lw=0.6, color="0.25", zorder=12)
    for (b0, b1) in d["bands_y"]:
        for e in (b0, b1):
            ax.plot([ax0 + e * s] * 2, [ay0, ay0 + p.W * s],
                    ls=(0, (5, 2.5)), lw=0.6, color="0.25", zorder=12)
    for (lx, ly) in d["legs"]:
        ax.add_patch(Rectangle((ax0 + (lx - p.bearer_w / 2) * s, ay0 + (ly - p.bearer_w / 2) * s),
                               p.bearer_w * s, p.bearer_w * s, facecolor="none",
                               edgecolor="0.25", lw=0.6, ls=(0, (5, 2.5)), zorder=12))
    dim_v(ax, ay0, ay0 + p.W * s, ax0 - 20.0, f"{p.W:g}", off=1.6)
    if d["bands_x"]:
        dim_v(ax, ay0, ay0 + d["bands_x"][0][0] * s, ax0 - 10.0,
              f"{d['bands_x'][0][0]:g}", off=0.0)

    # ================================================================ B 主视图（沿宽向看）
    bx0, by0 = REG_B[0], REG_B[1] + 14.0
    ax.text(bx0 + p.L * s / 2.0, REG_B[1] + REG_B[3] - 1.0,
            "主视图（沿宽向看：见长向构件）", fontsize=8, ha="center", va="top")
    model_items = pm.items(p, d)
    _draw_deck_elevation(ax, d["deck_bottom_rects"], "x", bx0, by0, 0.0,
                         d["t_bot"], s, "0.82", 11)
    for a, b, z0, z1 in _support_projection(model_items, "x"):
        ax.add_patch(Rectangle((bx0 + a * s, by0 + z0 * s), (b - a) * s, (z1 - z0) * s,
                               facecolor="0.72", edgecolor="k", lw=0.7, zorder=12))
    _draw_deck_elevation(ax, d["deck_top_rects"], "x", bx0, by0,
                         d["deck_top_base_z"], d["t_top"], s, "0.90", 13)
    dim_h(ax, bx0, bx0 + p.L * s, by0 - 10.0, f"{p.L:g}", off=1.6)
    dim_v(ax, by0, by0 + p.H * s, bx0 - 20.0, f"{p.H:g}（总高）", off=0.0)

    # ================================================================ C 侧视图（沿长向看）
    cx0, cy0 = REG_C[0], REG_C[1] + 14.0
    ax.text(cx0 + p.W * s / 2.0, REG_C[1] + REG_C[3] - 1.0,
            "侧视图（沿长向看：见叉孔与净距）", fontsize=8, ha="center", va="top")
    _draw_deck_elevation(ax, d["deck_bottom_rects"], "y", cx0, cy0, 0.0,
                         d["t_bot"], s, "0.82", 11)
    for a, b, z0, z1 in _support_projection(model_items, "y"):
        ax.add_patch(Rectangle((cx0 + a * s, cy0 + z0 * s), (b - a) * s, (z1 - z0) * s,
                               facecolor="0.72", edgecolor="k", lw=0.7, zorder=12))
    _draw_deck_elevation(ax, d["deck_top_rects"], "y", cx0, cy0,
                         d["deck_top_base_z"], d["t_top"], s, "0.90", 13)
    if len(d["bands_x"]) >= 2:
        dim_h(ax, cx0 + d["bands_x"][0][1] * s, cx0 + d["bands_x"][-1][0] * s,
              cy0 + (d["support_base_z"] + d["h_leg"]) * s + 10.0,
              f"净宽 {d['open_x']:g}", off=1.4)
    if d["gaps_x"]:
        g0 = d["bands_x"][0][1]
        dim_h(ax, cx0 + g0 * s, cx0 + (g0 + d["gaps_x"][0]) * s,
              cy0 - 12.0, f"间距 {d['gaps_x'][0]:g}", off=1.4)
    dim_h(ax, cx0, cx0 + p.W * s, cy0 - 28.0, f"{p.W:g}", off=1.6)
    dim_v(ax, cy0 + d["support_base_z"] * s,
          cy0 + (d["support_base_z"] + d["h_leg"]) * s,
          cx0 - 18.0, f"净高 {d['h_leg']:g}", off=0.0)

    # ================================================================ D 轴测图
    _draw_iso(ax, p, d, REG_D,
              bottom_res=32.0 if not fam["ispm15_exempt"] else 0.0)

    # ---- IPPC 标识牌（仅实木；位于预留底栏，不盖轴测实体） ----
    if not fam["ispm15_exempt"]:
        px, py = REG_D[0] + 6.0, REG_D[1] + 2.0
        ax.add_patch(Rectangle((px, py), 106.0, 28.0, facecolor="none", edgecolor="k",
                               lw=0.7, zorder=22))
        ax.add_patch(Rectangle((px + 2.0, py + 2.0), 24.0, 24.0, facecolor="none",
                               edgecolor="k", lw=0.6, zorder=22))
        ax.text(px + 14.0, py + 14.0, "IPPC", fontsize=7, ha="center", va="center", zorder=23)
        ax.text(px + 30.0, py + 21.0,
                f"标识示意：CN-{p.ipcc_no or '????'}-{p.treat_code}", fontsize=6.4,
                va="center", zorder=23)
        ax.text(px + 30.0, py + 14.0,
                f"{pc.PL.treat_text(p.family, p.treat_code, p.ipcc_no)[:30]}", fontsize=5.4,
                va="center", zorder=23)
        ax.text(px + 30.0, py + 7.0, "（不得自行印制，由处理机构加施）", fontsize=5.4,
                va="center", zorder=23)

    # ================================================================ E 技术要求
    # 单一游标自上而下：标题 → 逐条校核 → 合规声明 → 试验选择。
    # 任何一段写不下就停笔 —— 保证「零叠字」（layout_check 的压字检查项）。
    nx0, ny0, nw, nh = REG_NOTE
    y = ny0 + nh - 4.0
    ax.text(nx0, y, "技术要求 / 合规声明", fontsize=8, va="top", zorder=30)
    y -= 8.4
    if d["checks"]:
        for t, s_ in d["checks"][:4]:
            for ln in _wrap(f"※ 校核：{t}（依据 {s_}）", nw, 6.0):
                if y < ny0 + 1.0:
                    break
                ax.text(nx0, y, ln, fontsize=6.0, va="top", color="0.1", zorder=30)
                y -= 6.2
        y -= 1.2
    for line in pc.compliance_lines(p, d):
        for ln in _wrap(line, nw, 6.0):
            if y < ny0 + 7.0:
                break
            ax.text(nx0, y, ln, fontsize=6.0, va="top", zorder=30)
            y -= 6.2
    if y >= ny0 + 1.0:
        for ln in _wrap(f"试验选择（GB/T 4995-2025；方法按 GB/T 4996-2025）："
                        f"{'、'.join(t[0] for t in pc.PL.TESTS)}", nw, 6.0):
            if y < ny0 + 1.0:
                break
            ax.text(nx0, y, ln, fontsize=6.0, va="top", color="0.25", zorder=30)
            y -= 6.2
    fig._pallet_ok = not d["checks"]
    return fig


def render_axo(p, d, basepath, dpi=300):
    """独立轴测图 PNG/SVG（与其它模块同口径）。"""
    fam = pc.PL.FAMILIES[p.family]
    _fname, _fpath = _font_family()
    fig = plt.figure(figsize=(200 / 25.4, 150 / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 200)
    ax.set_ylim(0, 150)
    ax.axis("off")
    _draw_iso(ax, p, d, (10.0, 16.0, 180.0, 118.0), want_title=False)
    ax.text(100.0, 143.0, f"托盘轴测图  {p.L:g}×{p.W:g}×{p.H:g} · "
                          f"{pc.PL.STRUCTS[p.struct]['name']} · {pc.PL.ENTRY[p.entry]['name']}",
            fontsize=9, ha="center", va="top")
    ax.text(100.0, 6.0, f"{fam['name']}　{pc.PL.treat_text(p.family, p.treat_code, p.ipcc_no)}",
            fontsize=6.5, ha="center", va="bottom", color="0.2")
    out = []
    for ext in ("png", "svg"):
        fp = f"{basepath}.{ext}"
        fig.savefig(fp, dpi=dpi, bbox_inches=None)
        out.append(fp)
    plt.close(fig)
    return out


if __name__ == "__main__":
    _p = pc.Params()
    _e, _r, _d = pc.design(_p)
    _fig = build_sheet(_p, _d)
    _out = os.path.join(os.environ.get("TEMP", "."), "_pallet_preview.png")
    _fig.savefig(_out, dpi=110)
    print("errs:", _e, "preview:", _out)
