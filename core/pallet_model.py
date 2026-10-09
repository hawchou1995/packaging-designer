# -*- coding: utf-8 -*-
"""pallet_model —— 托盘 1:1 DXF + STEP/STL（v1.0.17 新增）。

DXF 分区（自上而下，互不重叠）：
  A 区 下料件：顶/底铺板板条、纵梁、横撑、垫块（纸护角托盘另出护角条）
  B 区 装配俯视（ASSY 层，**示意，非下料件·勿下料**）：与图纸俯视图同源（bands_x / bands_y）
  C 区 说明（NOTES 层）+ 真尺寸标注（DIM 层）

编码/字体/尺寸全部走 core/dxfutil（R2000 + GBK + 宋体样式 + DIMENSION 实体）。
塑料托盘的顶板是一次成型整体 → 只出**外形参考**并注明「非下料件」。

数模（STEP/STL）：板条 + 纵梁 + 横撑 + 垫块实体装配（钉接不建模），
复用 grid_model 的 export_step / write_stl / stl_check，避免两套口径。
"""
import os

GAP = 60.0          # 下料件之间的绘图间隔（数据 mm）
NOTE_DY = 13.0


def items(p, d):
    """装配实体清单（世界坐标，z 自 0 起，顶铺板上表面 z = H）。"""
    out = []
    h, t_top, t_bot = d["h_leg"], d["t_top"], d["t_bot"]
    L, W = d["L"], d["W"]
    if p.deck == "solid":
        out.append(dict(name="top_deck", size=(L, W, t_top),
                        center=(L / 2.0, W / 2.0, h + t_top / 2.0), group="top"))
    else:
        n = max(int(d["deck_n_top"]), 1)
        pitch = d["deck_pitch"]
        for i in range(n):
            xc = i * pitch + p.b / 2.0
            out.append(dict(name=f"top_board_{i+1}", size=(p.b, W, t_top),
                            center=(xc, W / 2.0, h + t_top / 2.0), group="top"))
    if t_bot > 0:
        n = max(int(d.get("deck_n_bot", 1)), 1)
        pitch = d["deck_pitch"]
        for i in range(n):
            xc = i * pitch + p.b / 2.0
            out.append(dict(name=f"bot_board_{i+1}", size=(p.b, W, t_bot),
                            center=(xc, W / 2.0, t_bot / 2.0), group="bot"))
    for i, yc in enumerate(d["y_runners"], start=1):
        out.append(dict(name=f"runner_{i}", size=(L, p.bearer_w, h),
                        center=(L / 2.0, yc, h / 2.0), group="static"))
    for i, xc in enumerate(d["x_crosses"], start=1):
        out.append(dict(name=f"cross_{i}", size=(p.cross_w, W, h),
                        center=(xc, W / 2.0, h / 2.0), group="static"))
    for i, (lx, ly) in enumerate(d["legs"], start=1):
        out.append(dict(name=f"leg_{i}", size=(p.bearer_w, p.bearer_w, h),
                        center=(lx, ly, h / 2.0), group="static"))
    return out


def export_step(path, items_list):
    from grid_model import export_step as _es
    return _es(path, items_list)


def write_stl(path, items_list):
    from grid_model import write_stl as _ws
    return _ws(path, items_list)


def stl_check(path):
    from grid_model import stl_check as _sc
    return _sc(path)


# ---------------------------------------------------------------- DXF
def write_dxf(p, d, path):
    import dxfutil as du
    import pallet_core as pc

    doc = du.new_doc()
    msp = doc.modelspace()
    L, W, H = d["L"], d["W"], d["H"]
    h, t_top, t_bot = d["h_leg"], d["t_top"], d["t_bot"]
    plastic = (p.family == "plastic")

    # ---------------- A 区：下料件 ----------------
    y = 0.0
    # 顶铺板
    if plastic:
        du.poly(msp, [(0, y), (L, y), (L, y + W), (0, y + W)], layer="MARK")
        du.note(msp, f"顶板（一次成型整体 · 外形参考 · 非下料件）  {L:g} × {W:g} × {t_top:g}（名义）",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + GAP + 20.0)
    elif p.deck == "solid":
        du.poly(msp, [(0, y), (L, y), (L, y + W), (0, y + W)], layer="CUT")
        du.note(msp, f"顶铺板（满铺）1 张  {L:g} × {W:g} × {t_top:g}",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + GAP + 20.0)
    else:
        n = max(int(d["deck_n_top"]), 1)
        pitch = d["deck_pitch"]
        for i in range(n):
            yy = y - i * (p.b + 20.0)
            x0 = i * pitch
            du.poly(msp, [(x0, yy), (x0 + p.b, yy), (x0 + p.b, yy + W), (x0, yy + W)],
                    layer="CUT")
        du.note(msp, f"顶铺板板条 x{n}（宽 {p.b:g} ／ 实际间距 {d['deck_gap_actual']:g} ／ 两端齐边）"
                     f"  单条 {W:g} × {p.b:g} × {t_top:g}",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + (n - 1) * (p.b + 20.0) + GAP + 20.0)
    # 底铺板
    if t_bot > 0:
        du.poly(msp, [(0, y), (L, y), (L, y + W), (0, y + W)], layer="CUT")
        du.note(msp, f"底铺板 1 张  {L:g} × {W:g} × {t_bot:g}",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + GAP + 20.0)
    # 纵梁
    kr = len(d["y_runners"])
    if kr:
        for i in range(kr):
            yy = y - i * (p.bearer_w + 20.0)
            du.poly(msp, [(0, yy), (L, yy), (L, yy + p.bearer_w), (0, yy + p.bearer_w)],
                    layer="CUT")
        du.note(msp, f"纵梁 x{kr}（沿长向，中心 y = "
                     f"{', '.join(f'{v:g}' for v in d['y_runners'])}）  单条 {L:g} × {p.bearer_w:g} × {h:g}",
                (0.0, y + 14.0), h=12.0)
        y -= (kr * p.bearer_w + (kr - 1) * 20.0 + GAP + 20.0)
    # 横撑（右移，与纵梁同一行带）
    mkc = len(d["x_crosses"])
    if mkc:
        ox = L + 120.0
        for i in range(mkc):
            xx = ox + i * (W + 60.0)
            du.poly(msp, [(xx, y + GAP), (xx + p.cross_w, y + GAP),
                          (xx + p.cross_w, y + GAP + W), (xx, y + GAP + W)], layer="CUT")
        du.note(msp, f"横撑 x{mkc}（沿宽向，中心 x = "
                     f"{', '.join(f'{v:g}' for v in d['x_crosses'])}）  单条 {W:g} × {p.cross_w:g} × {h:g}",
                (ox, y + GAP + W + 14.0), h=12.0)
    # 垫块
    if d["legs"]:
        nx = int(round(len(d["legs"]) ** 0.5))
        ox = L + 120.0
        for i, (lx, ly) in enumerate(d["legs"]):
            r, c = divmod(i, nx)
            xx = ox + c * (p.bearer_w + 60.0)
            yy = y - r * (p.bearer_w + 60.0)
            du.poly(msp, [(xx, yy), (xx + p.bearer_w, yy),
                          (xx + p.bearer_w, yy + p.bearer_w), (xx, yy + p.bearer_w)], layer="CUT")
        du.note(msp, f"垫块 x{len(d['legs'])}（{nx}×{nx} 阵列）  单个 {p.bearer_w:g} × {p.bearer_w:g} × {h:g}",
                (ox, y + 14.0), h=12.0)
        y -= (nx * p.bearer_w + (nx - 1) * 60.0 + GAP + 20.0)
    # 纸护角条（纸护角托盘）
    if p.family == "papercorner":
        for i in range(4):
            yy = y - i * (40.0 + 16.0)
            du.poly(msp, [(0, yy), (L, yy), (L, yy + 40.0), (0, yy + 40.0)], layer="CUT")
        du.note(msp, f"纸护角条 x4（包边/墩脚，L 向）  单条 {L:g} × 40 × {max(t_top, 3.0):g}"
                     f"；按 BB/T 0023-2004 选纵向抗压/抗弯等级",
                (0.0, y + 14.0), h=12.0)
        y -= (4 * 40.0 + 3 * 16.0 + GAP + 20.0)

    # ---------------- B 区：装配俯视（示意，非下料件） ----------------
    y_assy_top = y - GAP
    y_assy_bot = y_assy_top - W
    du.poly(msp, [(0, y_assy_bot), (L, y_assy_bot), (L, y_assy_top), (0, y_assy_top)],
            layer="ASSY", close=True)
    if p.deck != "solid":
        n = max(int(d["deck_n_top"]), 1)
        pitch = d["deck_pitch"]
        for i in range(n):
            x0 = i * pitch
            du.poly(msp, [(x0, y_assy_bot), (x0 + p.b, y_assy_bot),
                          (x0 + p.b, y_assy_top), (x0, y_assy_top)], layer="CUT")
    elif plastic:
        du.note(msp, "（顶板整体一次成型）", (4.0, y_assy_top - 12.0), h=10.0, layer="ASSY")
    for (b0, b1) in d["bands_x"]:
        for e in (b0, b1):
            du.seg(msp, (0.0, y_assy_bot + e), (L, y_assy_bot + e), layer="ASSY")
    for (b0, b1) in d["bands_y"]:
        for e in (b0, b1):
            du.seg(msp, (e, y_assy_bot), (e, y_assy_top), layer="ASSY")
    du.note(msp, f"装配俯视（示意 · 非下料件 · 勿下料）  {pc.PL.STRUCTS[p.struct]['name']}"
                 f" · {pc.PL.ENTRY[p.entry]['name']} · {L:g}×{W:g}×{H:g}",
            (0.0, y_assy_top + 14.0), h=12.0)
    # 尺寸
    du.dim_lin(msp, (0, y_assy_bot), (L, y_assy_bot), (0.0, y_assy_bot - 18.0),
               text=f"外长 {L:g}")
    du.dim_lin(msp, (0, y_assy_bot), (0, y_assy_top), (-18.0, y_assy_bot), angle=90.0,
               text=f"外宽 {W:g}")
    if d["bands_x"]:
        du.dim_lin(msp, (0, y_assy_top), (d["bands_x"][0][0], y_assy_top),
                   (0.0, y_assy_top + 34.0),
                   text=f"边距 {d['bands_x'][0][0]:g}")
        if len(d["bands_x"]) >= 2:
            du.dim_lin(msp, (d["bands_x"][0][1], y_assy_top), (d["bands_x"][-1][0], y_assy_top),
                       (d["bands_x"][0][1], y_assy_top + 52.0),
                       text=f"叉孔净宽 {d['open_x']:g}")
        if d["gaps_x"]:
            du.dim_lin(msp, (d["bands_x"][0][1], y_assy_top),
                       (d["bands_x"][0][1] + d["gaps_x"][0], y_assy_top),
                       (d["bands_x"][0][1], y_assy_top + 70.0),
                       text=f"间距 {d['gaps_x'][0]:g}")
    du.dim_lin(msp, (0, y_assy_bot), (0, y_assy_bot + h), (-52.0, y_assy_bot), angle=90.0,
               text=f"墩高 {h:g}")

    # ---------------- C 区：说明 ----------------
    y_notes = y_assy_bot - 40.0
    notes = [
        "CUT 层 = 裁切轮廓（下料件）；ASSY 层 = 装配俯视示意（非下料件，勿下料）；"
        "DIM 层 = 尺寸标注；NOTES 层 = 本说明；MARK 层 = 一次成型件外形参考。",
        f"材料：{pc.PL.FAMILIES[p.family]['name']}（{pc.PL.FAMILIES[p.family]['cls']}）"
        f"；{pc.PL.treat_text(p.family, p.treat_code, p.ipcc_no)}。",
        f"结构：{pc.PL.STRUCTS[p.struct]['name']}（{pc.PL.STRUCTS[p.struct]['desc']}）；"
        f"进叉形式：{pc.PL.ENTRY[p.entry]['name']}；墩/梁高（顶铺板下净高）{h:g}。",
        f"平面尺寸：GB/T 2934-2007（联运通用平托盘 主要尺寸及公差）；国际口径 ISO 6780:2003。",
        f"进叉接口判据：叉孔净宽 ≥620（优选）/≥530（仅手动液压）、正交构件间距 ≥190、"
        f"叉内墩最大宽度 ≤160、进叉高度 90~156 —— 华为 DKBA 14512-2022.10 表6 与段270/段271。",
        f"性能与试验：GB/T 4995-2025（选择试验）+ GB/T 4996-2025（试验方法）；"
        f"试验载荷按 GB/T 4995-2025 表 1 取值。出口对应 ISO 8611-1:2025 / ISO 8611-2。",
        f"本图仅表达外形与构件排布，未含厂方工艺修正系数与材料强度计算。"
        f"文字样式 HZ（宋体 TTF）· 中文按 GBK/ANSI_936 落盘 · DXF R2000 (AC1015)。",
    ]
    notes += [f"※ 校核：{t}（依据 {s_}）" for t, s_ in d["checks"][:6]]
    du.note_block(msp, notes, (0.0, y_notes), h=11.0, dy=NOTE_DY)
    du.save(doc, path)
    return path


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pallet_core as pc
    _p = pc.Params()
    _e, _r, _d = pc.design(_p)
    _out = os.path.join(os.environ.get("TEMP", "."), "_pallet_preview.dxf")
    write_dxf(_p, _d, _out)
    print("dxf:", _out, os.path.getsize(_out), "bytes; errs:", _e)
