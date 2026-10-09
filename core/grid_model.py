# -*- coding: utf-8 -*-
"""刀卡网格 3D 模型（按层格架 + 隔板堆叠）+ 导出：STEP / STL / DXF(1:1)。

几何约定：整叠居中于原点，Z 从 0 起。
  每层格架：长卡（沿 X，全长=容器内长，槽自顶向下，槽段保留下半幅）
            短卡（沿 Y，全长=容器内宽，槽自底向上，槽段保留上半幅）
  堆叠：底隔板? + 层1 + 隔板 + 层2 + …… + 顶隔板?（层间隔板恒有）
"""
import struct

import numpy as np


def _card_segments(full_len, slot_centers, t):
    """沿长度方向：端余量/槽/格… 段表 [(xa, xb, is_slot)]。"""
    out = []
    prev = 0.0
    for s in slot_centers:
        out.append((prev, s - t / 2, False))     # 端余量或格
        out.append((s - t / 2, s + t / 2, True))
        prev = s + t / 2
    out.append((prev, full_len, False))
    return [(a, b, k) for (a, b, k) in out if b - a > 1e-9]


def _slot_centers(margin, n_slots, pitch, t):
    return [margin + t / 2 + i * pitch for i in range(n_slots)]


def _fold_tabs(p, d):
    """折叠后折边的俯视投影：[(x0, x1, y0, y1, is_long, fold_edge)]

    用户口径（2026-09-18）：
      · 折边 = 卡端折 90° 的竖板，**与刀卡本体垂直**（长卡两端的沿 Y 伸出，短卡两端的沿 X 伸出）；
      · 沿卡长方向只占一个板厚 t（自卡端向内，不越出卡端）→ 俯视为卡端的直角“L”；
      · 折向取容器中心侧，折边始终落在容器内，不会捅出箱壁。

    fold_edge 指出矩形四条边里哪一条**贴在本体料面上**（= 折弯线，制图要点划线），
    其余三边是折边自身的裁切边（实线）。取值 "x0"/"x1"/"y0"/"y1"。
    """
    t = d["t"]
    fl = d.get("fold_len", 0.0)
    L, W = p.L, p.W
    xs = _slot_centers(d["margin_l"], d["slots_long"], d["pitch_l"], t)   # 短卡中心 X
    ys = _slot_centers(d["margin_w"], d["slots_short"], d["pitch_w"], t)  # 长卡中心 Y
    out = []
    if d.get("fold_l"):
        for yc in ys:
            sgn = 1.0 if yc < W / 2.0 else -1.0
            ya = yc + sgn * t / 2.0
            yb = ya + sgn * fl
            for (xa, xb) in ((0.0, t), (L - t, L)):
                edge = "y0" if sgn > 0 else "y1"      # 贴本体料面的那条长边 = 折弯线
                out.append((xa, xb, min(ya, yb), max(ya, yb), True, edge))
    if d.get("fold_w"):
        for xc in xs:
            sgn = 1.0 if xc < L / 2.0 else -1.0
            xa = xc + sgn * t / 2.0
            xb = xa + sgn * fl
            for (ya, yb) in ((0.0, t), (W - t, W)):
                edge = "x0" if sgn > 0 else "x1"
                out.append((min(xa, xb), max(xa, xb), ya, yb, False, edge))
    return out


def top_view_segments(p, d):
    """装配俯视图（一层格架）的线段清单 —— **唯一真值源**（数据坐标，mm）。

    返回 [(kind, (x0, y0), (x1, y1))]，kind ∈ {"cut", "fold"}：
      cut  = 刀卡棱线 / 卡端面 / 隔板轮廓（实线）
      fold = 折边根部的折弯线（点划线）

    为什么放在这里：图纸（grid_draw 的 A 视图）与 1:1 DXF（ASSY 层）必须**同源**，
    否则又是「两套口径」——v1.0.15 的教训（检查器复用坐标变换才根治）。
    """
    t = d["t"]
    xs = _slot_centers(d["margin_l"], d["slots_long"], d["pitch_l"], t)    # 短卡中心 X
    ys = _slot_centers(d["margin_w"], d["slots_short"], d["pitch_w"], t)   # 长卡中心 Y
    tabs = _fold_tabs(p, d)
    # 折弯线（折边根部）在本体棱线上的占位：该区间实线必须断开，否则压住点划线
    span_l, span_s = {}, {}
    for tx0, tx1, ty0, ty1, is_long, fe in tabs:
        if is_long:
            span_l.setdefault(round(ty0 if fe == "y0" else ty1, 6), []).append((tx0, tx1))
        else:
            span_s.setdefault(round(tx0 if fe == "x0" else tx1, 6), []).append((ty0, ty1))

    segs = []

    def _seg(a, b, horiz, fx, gaps):
        """沿 a→b 画线，遇 gaps（同方向区间）断开。"""
        prev = a
        for (g0, g1) in sorted(gaps):
            if g1 <= prev + 1e-9:
                continue
            if g0 >= b - 1e-9:
                break
            if g0 > prev + 1e-9:
                segs.append(("cut", (prev, fx) if horiz else (fx, prev),
                             (g0, fx) if horiz else (fx, g0)))
            prev = max(prev, g1)
        if prev < b - 1e-9:
            segs.append(("cut", (prev, fx) if horiz else (fx, prev),
                         (b, fx) if horiz else (fx, b)))

    for yc in ys:                                   # 长卡（上开槽）沿 X 全长
        y_near, y_far = yc - t / 2.0, yc + t / 2.0
        for e in (y_near, y_far):
            gaps = [(xc - t / 2.0, xc + t / 2.0) for xc in xs]
            gaps += span_l.get(round(e, 6), [])
            _seg(0.0, p.L, True, e, gaps)
        segs.append(("cut", (0.0, y_near), (0.0, y_far)))          # 卡端面
        segs.append(("cut", (p.L, y_near), (p.L, y_far)))
    for xc in xs:                                   # 短卡（下开槽）沿 Y 全长
        x_near, x_far = xc - t / 2.0, xc + t / 2.0
        for e in (x_near, x_far):
            _seg(0.0, p.W, False, e, span_s.get(round(e, 6), []))
        segs.append(("cut", (x_near, 0.0), (x_far, 0.0)))
        segs.append(("cut", (x_near, p.W), (x_far, p.W)))
    for tx0, tx1, ty0, ty1, is_long, fold_edge in tabs:
        edges = {"x0": ((tx0, ty0), (tx0, ty1)), "x1": ((tx1, ty0), (tx1, ty1)),
                 "y0": ((tx0, ty0), (tx1, ty0)), "y1": ((tx0, ty1), (tx1, ty1))}
        for key, (a, b) in edges.items():
            segs.append(("fold" if key == fold_edge else "cut", a, b))
    return segs


def items_layer(p, d):
    """单层格架（轴测图用；z 自 0 起）。"""
    t, Hc = d["t"], d["cell_h"]
    L, W = p.L, p.W
    n_l, n_w = d["n_l"], d["n_w"]
    x0, y0 = -L / 2.0, -W / 2.0
    out = []

    def add(name, size, center):
        out.append(dict(name=name, size=size, center=center))

    xs = _slot_centers(d["margin_l"], d["slots_long"], d["pitch_l"], t)   # 短卡 X 位置
    ys = _slot_centers(d["margin_w"], d["slots_short"], d["pitch_w"], t)  # 长卡 Y 位置
    # 长卡（沿 X），槽自顶向下；两端折边是**垂直竖板**（见 _fold_tabs），本体仍全长伸至箱壁
    for j, yc in enumerate(ys):
        for (a, b, is_slot) in _card_segments(L, xs, t):
            cx = x0 + (a + b) / 2
            if not is_slot:
                add(f"L{j:02d}_f{a:07.1f}", (b - a, t, Hc), (cx, y0 + yc, Hc / 2))
            else:
                add(f"L{j:02d}_s{a:07.1f}", (b - a, t, Hc / 2), (cx, y0 + yc, Hc / 4))
    # 短卡（沿 Y），槽自底向上（槽段保留上半幅）
    for i, xc in enumerate(xs):
        for (a, b, is_slot) in _card_segments(W, ys, t):
            cy = y0 + (a + b) / 2
            if not is_slot:
                add(f"S{i:02d}_f{a:07.1f}", (t, b - a, Hc), (x0 + xc, cy, Hc / 2))
            else:
                add(f"S{i:02d}_s{a:07.1f}", (t, b - a, Hc / 2), (x0 + xc, cy, 3 * Hc / 4))
    # 折边竖板（与本体垂直，高 = 刀卡高）：矩形表直接来自 _fold_tabs，与俯视/侧视同源
    for k, tb in enumerate(_fold_tabs(p, d)):
        tx0, tx1, ty0, ty1, is_long = tb[:5]
        pre = "LF" if is_long else "SF"
        add(f"{pre}{k:02d}", (tx1 - tx0, ty1 - ty0, Hc),
            (x0 + (tx0 + tx1) / 2, y0 + (ty0 + ty1) / 2, Hc / 2))
    return out


def items(p, d, axo=False):
    """整叠（底/顶 + 各层 + 层间隔板）；axo=True 时仅单层格架。"""
    if axo:
        return items_layer(p, d)
    t, Hc = d["t"], d["cell_h"]
    st = d.get("st", t)
    L, W = p.L, p.W
    out = []
    z = 0.0
    if d["pads"] in ("both", "bottom"):
        out.append(dict(name="pad_bottom", size=(L, W, st), center=(0, 0, z + st / 2)))
        z += st
    for layer in range(d["layers"]):
        for q in items_layer(p, d):
            out.append(dict(name=f"g{layer}_{q['name']}", size=q["size"],
                            center=(q["center"][0], q["center"][1], q["center"][2] + z)))
        z += Hc
        if layer < d["layers"] - 1:
            out.append(dict(name=f"sep_mid_{layer}", size=(L, W, st), center=(0, 0, z + st / 2)))
            z += st
    if d["pads"] in ("both", "top"):
        out.append(dict(name="pad_top", size=(L, W, st), center=(0, 0, z + st / 2)))
        z += st
    return out


# ---------------------------------------------------------------- STL
def _tri_normal(a, b, c):
    n = np.cross(np.subtract(b, a), np.subtract(c, a))
    ln = np.linalg.norm(n)
    return n / ln if ln > 1e-12 else n


def write_stl(path, items_list):
    quads_per_box = [
        ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
        ((0, 1, 0), (1, 1, 0), (1, 0, 0), (0, 0, 0)),
        ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
        ((1, 1, 0), (0, 1, 0), (0, 1, 1), (1, 1, 1)),
        ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
        ((0, 1, 0), (0, 0, 0), (0, 0, 1), (0, 1, 1)),
    ]
    tris = []
    for it in items_list:
        dx, dy, dz = it["size"]
        cx, cy, cz = it["center"]
        for quad in quads_per_box:
            vs = [(cx - dx / 2 + u * dx, cy - dy / 2 + v * dy, cz - dz / 2 + w * dz)
                  for (u, v, w) in quad]
            n = _tri_normal(np.array(vs[0]), np.array(vs[1]), np.array(vs[2]))
            tris.append((n, vs[0], vs[1], vs[2]))
            tris.append((n, vs[0], vs[2], vs[3]))
    with open(path, "wb") as fh:
        fh.write(b"\0" * 80)
        fh.write(struct.pack("<I", len(tris)))
        for n, a, b, c in tris:
            fh.write(struct.pack("<3f", float(n[0]), float(n[1]), float(n[2])))
            for v in (a, b, c):
                fh.write(struct.pack("<3f", float(v[0]), float(v[1]), float(v[2])))
            fh.write(struct.pack("<H", 0))
    return len(tris)


def stl_check(path):
    with open(path, "rb") as fh:
        fh.read(80)
        (n,) = struct.unpack("<I", fh.read(4))
        pmin = [1e18] * 3
        pmax = [-1e18] * 3
        for _ in range(n):
            fh.read(12)
            for _v in range(3):
                x, y, z = struct.unpack("<3f", fh.read(12))
                pmin = [min(pmin[0], x), min(pmin[1], y), min(pmin[2], z)]
                pmax = [max(pmax[0], x), max(pmax[1], y), max(pmax[2], z)]
            fh.read(2)
    return n, (pmin[0], pmin[1], pmin[2], pmax[0], pmax[1], pmax[2])


# ---------------------------------------------------------------- STEP
def export_step(path, items_list):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    from OCP.gp import gp_Pnt
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    comp = TopoDS_Compound()
    BRep_Builder().MakeCompound(comp)
    builder = BRep_Builder()
    for it in items_list:
        dx, dy, dz = it["size"]
        cx, cy, cz = it["center"]
        shp = BRepPrimAPI_MakeBox(gp_Pnt(cx - dx / 2, cy - dy / 2, cz - dz / 2), dx, dy, dz).Shape()
        builder.Add(comp, shp)
    w = STEPControl_Writer()
    w.Transfer(comp, STEPControl_AsIs)
    w.Write(path)
    box = Bnd_Box()
    BRepBndLib.Add_s(comp, box)
    mn, mx = box.CornerMin(), box.CornerMax()
    return (mn.X(), mn.Y(), mn.Z(), mx.X(), mx.Y(), mx.Z())


# ---------------------------------------------------------------- DXF（1:1 展开）
def _dedupe(pts):
    out = [pts[0]]
    for q in pts[1:]:
        if abs(q[0] - out[-1][0]) > 1e-9 or abs(q[1] - out[-1][1]) > 1e-9:
            out.append(q)
    return out


def card_outline_long(p, d):
    """长刀卡展开：展开长 = L + 2×折边（折边在同一块板上，折弯线在距端 fold_len_out 处）。"""
    t, Hc = d["t"], d["cell_h"]
    fl = d.get("fold_len_out", d.get("fold_len", 0.0)) if d.get("fold_l") else 0.0
    x0 = fl                                    # 卡体起点（含左折边）
    x1 = x0 + p.L + fl                         # 展开料右端（含右折边）
    pts = [(0.0, 0.0), (x1, 0.0), (x1, Hc)]
    for s in reversed(_slot_centers(d["margin_l"], d["slots_long"], d["pitch_l"], t)):
        pts += [(x0 + s + t / 2, Hc), (x0 + s + t / 2, Hc / 2),
                (x0 + s - t / 2, Hc / 2), (x0 + s - t / 2, Hc)]
    pts += [(0.0, Hc)]
    return _dedupe(pts)


def card_outline_short(p, d):
    """短刀卡展开：展开长 = W + 2×折边。"""
    t, Hc = d["t"], d["cell_h"]
    fl = d.get("fold_len_out", d.get("fold_len", 0.0)) if d.get("fold_w") else 0.0
    y0 = fl
    y1 = y0 + p.W + fl                         # 展开料上端（含上折边）
    pts = [(0.0, 0.0)]
    for s in _slot_centers(d["margin_w"], d["slots_short"], d["pitch_w"], t):
        pts += [(y0 + s - t / 2, 0.0), (y0 + s - t / 2, Hc / 2),
                (y0 + s + t / 2, Hc / 2), (y0 + s + t / 2, 0.0)]
    pts += [(y1, 0.0), (y1, Hc), (0.0, Hc)]
    return _dedupe(pts)


def write_dxf(p, d, path):
    """1:1 刀卡展开图 DXF（v1.0.17 重写）。

    内容（自上而下三大区，互不重叠）：
      A 区 下料件 —— 长刀卡展开（x0..blank_L）/ 短刀卡展开（右移 ox）/ 隔板（下方）
      B 区 装配俯视（ASSY 层，**示意，非下料件**）—— 与图纸 A 视图**同源**（top_view_segments）
      C 区 说明文字（NOTES 层）

    修掉现场反馈的两个病：
      ① 中文乱码 → 全部走 core.dxfutil（R2000 + GBK + 宋体样式）
      ② 「俯视图不可能是个矩形」→ 以前只有三张展开料、标签又是乱码，
         隔板那块 580×380 的纯矩形被当成俯视图；现在标签点明零件名，
         并**真的**给出装配俯视图（刀卡交错成格），且注明「勿下料」。
    """
    import dxfutil as du
    t, Hc = d["t"], d["cell_h"]
    doc = du.new_doc()
    msp = doc.modelspace()

    # ---------------- A 区：下料件 ----------------
    du.poly(msp, card_outline_long(p, d), layer="CUT", close=True)
    du.note(msp, f"长刀卡展开（每层 {d['cards_long']} 张 / 共 {d['cards_long_total']} 张）"
                 f"  卡体 {p.L:g}×{Hc:g}  槽 {d['slots_long']} 个（上开槽 深 {Hc/2:g} 距端 {d['margin_l']:g}）",
            (0.0, Hc + 22.0), h=12.0)
    ox = p.L + 90.0
    du.poly(msp, [(x + ox, y) for x, y in card_outline_short(p, d)], layer="CUT", close=True)
    du.note(msp, f"短刀卡展开（每层 {d['cards_short']} 张 / 共 {d['cards_short_total']} 张）"
                 f"  卡体 {p.W:g}×{Hc:g}  槽 {d['slots_short']} 个（下开槽 深 {Hc/2:g} 距端 {d['margin_w']:g}）",
            (ox, Hc + 22.0), h=12.0)
    y_pad = -p.W - 90.0
    du.poly(msp, [(0, y_pad), (p.L, y_pad), (p.L, y_pad + p.W), (0, y_pad + p.W)],
            layer="CUT", close=True)
    du.note(msp, f"隔板（矩形下料件，非俯视图）  x{d['seps_total']} 张"
                 f"（层间 {d['seps_mid']} 必有 + 底/顶 {d['seps_tb']}）  {p.L:g}×{p.W:g}  t={t:g}",
            (0.0, y_pad + p.W + 14.0), h=12.0)

    # 折弯线（点划线）：长卡在展开图上距两端 fold_len；短卡同理（偏移 ox）
    if d.get("fold_l"):
        for xx in d["fold_lines_L"]:
            du.seg(msp, (xx, 0.0), (xx, Hc), layer="FOLD")
    if d.get("fold_w"):
        for yy in d["fold_lines_W"]:
            du.seg(msp, (ox + yy, 0.0), (ox + yy, Hc), layer="FOLD")

    # ---- A 区真尺寸标注 ----
    fl = d["fold_len_out"] if d.get("fold_l") else 0.0
    x0 = fl                                   # 卡体起点（含左折边之后）
    du.dim_lin(msp, (0.0, 0.0), (d["blank_L"], 0.0), (0.0, -16.0),
               text=f"长卡展开长 {d['blank_L']:g}")
    du.dim_lin(msp, (0.0, 0.0), (0.0, Hc), (-16.0, 0.0), angle=90.0, text=f"高 {Hc:g}")
    du.dim_lin(msp, (x0, 0.0), (x0 + d["margin_l"], 0.0), (x0, -32.0),
               text=f"边距 {d['margin_l']:g}")
    s_long = _slot_centers(d["margin_l"], d["slots_long"], d["pitch_l"], t)
    if s_long:
        s0 = x0 + s_long[0]
        du.dim_lin(msp, (s0 - t / 2, Hc), (s0 + t / 2, Hc), (s0 - t / 2, Hc + 12.0),
                   text=f"槽宽 {d['slot_w']:g}")
        du.dim_lin(msp, (s0 + t / 2, Hc / 2), (s0 + t / 2, Hc), (s0 + t / 2 + 12.0, Hc / 2),
                   angle=90.0, text=f"槽深 {Hc/2:g}")
        if len(s_long) > 1:
            du.dim_lin(msp, (s0, 0.0), (x0 + s_long[1], 0.0), (s0, -48.0),
                       text=f"槽距 {d['pitch_l']:g}")
    flw = d["fold_len_out"] if d.get("fold_w") else 0.0
    y0w = flw
    du.dim_lin(msp, (ox, 0.0), (ox + d["blank_W"], 0.0), (ox, -16.0),
               text=f"短卡展开长 {d['blank_W']:g}")
    du.dim_lin(msp, (ox + d["blank_W"], 0.0), (ox + d["blank_W"], Hc),
               (ox + d["blank_W"] + 16.0, 0.0), angle=90.0, text=f"高 {Hc:g}")
    s_short = _slot_centers(d["margin_w"], d["slots_short"], d["pitch_w"], t)
    if s_short:
        sw0 = y0w + s_short[0]
        du.dim_lin(msp, (ox + sw0 - t / 2, 0.0), (ox + sw0 + t / 2, 0.0),
                   (ox + sw0, -32.0), text=f"槽宽 {d['slot_w']:g}")
        if len(s_short) > 1:
            du.dim_lin(msp, (ox + sw0, 0.0), (ox + y0w + s_short[1], 0.0), (ox + sw0, -48.0),
                       text=f"槽距 {d['pitch_w']:g}")
    du.dim_lin(msp, (0.0, y_pad), (p.L, y_pad), (0.0, y_pad - 16.0), text=f"隔板长 {p.L:g}")
    du.dim_lin(msp, (0.0, y_pad), (0.0, y_pad + p.W), (-16.0, y_pad), angle=90.0,
               text=f"隔板宽 {p.W:g}")

    # ---------------- B 区：装配俯视（示意，非下料件） ----------------
    # 位置：隔板之下再留 60mm，整幅落在容器内尺寸范围内；与任何下料件不重叠。
    y_assy_top = y_pad - 60.0
    y_assy_bot = y_assy_top - p.W
    du.poly(msp, [(0, y_assy_bot), (p.L, y_assy_bot), (p.L, y_assy_top), (0, y_assy_top)],
            layer="ASSY", close=True)
    for kind, (ax0, ay0), (ax1, ay1) in top_view_segments(p, d):
        du.seg(msp, (ax0, y_assy_bot + ay0), (ax1, y_assy_bot + ay1),
               layer=("FOLD" if kind == "fold" else "ASSY"))
    du.note(msp, f"装配俯视（示意 · 非下料件 · 勿下料）  {d['n_l']}×{d['n_w']} 格 × {d['layers']} 层"
                 f"  容器内 {p.L:g}×{p.W:g}×{p.H:g}  收容 {d['capacity']}",
            (0.0, y_assy_top + 14.0), h=12.0)
    du.dim_lin(msp, (0.0, y_assy_bot), (p.L, y_assy_bot), (0.0, y_assy_bot - 16.0),
               text=f"容器内长 {p.L:g}")
    du.dim_lin(msp, (0.0, y_assy_bot), (0.0, y_assy_top), (-16.0, y_assy_bot), angle=90.0,
               text=f"容器内宽 {p.W:g}")
    du.dim_lin(msp, (0.0, y_assy_top), (d["margin_l"], y_assy_top),
               (0.0, y_assy_top + 34.0), text=f"边距 {d['margin_l']:g}")
    du.dim_lin(msp, (d["margin_l"], y_assy_top), (d["margin_l"] + t, y_assy_top),
               (d["margin_l"], y_assy_top + 50.0), text=f"厚 {t:g}")
    du.dim_lin(msp, (d["margin_l"] + t, y_assy_top), (d["margin_l"] + t + d["cell_l"], y_assy_top),
               (d["margin_l"] + t, y_assy_top + 68.0), text=f"格距 {d['cell_l']:g}")

    # ---------------- C 区：说明 ----------------
    y_notes = y_assy_bot - 30.0
    notes = [
        f"CUT 层 = 裁切轮廓（下料件：长刀卡 / 短刀卡 / 隔板）；FOLD 层 = 折弯线（点划线，折 90°）；",
        f"ASSY 层 = 装配俯视示意（非下料件，勿下料）；DIM 层 = 尺寸标注；NOTES 层 = 本说明。",
        f"容器内尺寸 {p.L:g}×{p.W:g}×{p.H:g}；每格 {d['cell_l']:g}×{d['cell_w']:g}×{d['cell_h']:g}；"
        f"格数 {d['n_l']}×{d['n_w']}；层数 {d['layers']}；收容 {d['capacity']}。",
        f"堆叠高 {d['H_stack']:g} ≤ 容器内高 {p.H:g}（余 {d['H_slack']:g}）；"
        f"隔板 {d['seps_total']} 张（层间 {d['seps_mid']} + 底/顶 {d['seps_tb']}）t={d['st']:g}。",
    ]
    if d.get("fold_l") or d.get("fold_w"):
        _fl = d["fold_len"]
        tips = []
        if d.get("fold_l"):
            tips.append(f"长卡两端各 {_fl:g}（展开 {d['blank_L']:g}）")
        if d.get("fold_w"):
            tips.append(f"短卡两端各 {_fl:g}（展开 {d['blank_W']:g}）")
        notes.append("折边：" + "；".join(tips) + f"；触发条件 边距 ≤ {d['fold_thr']:g}；"
                     f"折弯线距卡端 = 净长 + t = {d['fold_len_out']:g}")
    notes.append("文字样式 HZ（宋体 TTF）· 中文按 GBK/ANSI_936 落盘 · 文件为 DXF R2000 (AC1015)。")
    du.note_block(msp, notes, (0.0, y_notes), h=10.0, dy=13.0)
    du.save(doc, path)
    return path
