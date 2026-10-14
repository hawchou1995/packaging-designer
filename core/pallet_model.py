# -*- coding: utf-8 -*-
"""托盘 1:1 DXF 与 STEP/STL 装配体。

DXF：CUT 只放可下料板件/结构毛坯，ASSY 为装配俯视示意，MARK 为整体成型外廓。
塑料托盘只列一个 BOM 件；简化支撑盒体表示承载特征，不代表注塑筋位/真实模腔。
九脚板条：三条纵向承载条对位三排脚块，横向顶铺板垂直铺在承载条上；底部拉结板仍按三列脚块对位。
高度链：底板 z=[0,t_bot]，脚块 z=[t_bot,t_bot+h_leg]，顶承载条厚 `top_support_t`，横铺顶板从 `deck_top_base_z` 起，上表面严格为 H。
田/日字纵横支撑按 h_leg/2 半搭接拆成无体积交叠盒体。
STEP、STL 与轴测共享 items()；连接钉不建模。纸护角计入 BOM/CUT，但因截面和安装位置未定义，不伪造为 ASSY/STEP/STL 实体。
"""
import os

GAP = 60.0          # 下料件之间的绘图间隔（数据 mm）
NOTE_DY = 13.0


def _subtract_intervals(span, cuts):
    """从 [0, span] 中扣除合并后的区间，保留端点相接、不重叠的实体段。"""
    merged = []
    for a, b in sorted((max(0.0, a), min(span, b)) for a, b in cuts if b > 0 and a < span):
        if b <= a:
            continue
        if merged and a <= merged[-1][1] + 1e-9:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    out, pos = [], 0.0
    for a, b in merged:
        if a > pos + 1e-9:
            out.append((pos, a))
        pos = max(pos, b)
    if pos < span - 1e-9:
        out.append((pos, span))
    return out


def items(p, d):
    """装配实体清单；底板 z=0，顶面上表面严格等于 H。"""
    out = []
    h, t_top, t_bot = d["h_leg"], d["t_top"], d["t_bot"]
    L, W = d["L"], d["W"]
    z_base = d.get("support_base_z", t_bot)

    def add(name, size, origin, group):
        dx, dy, dz = size
        x0, y0, z0 = origin
        out.append(dict(name=name, size=size,
                        center=(x0 + dx / 2.0, y0 + dy / 2.0, z0 + dz / 2.0),
                        group=group))

    if t_bot > 0:
        for i, (x0, y0, dx, dy) in enumerate(d["deck_bottom_rects"], start=1):
            name = "bottom_deck" if d["deck_bottom_solid"] else f"bot_board_{i}"
            add(name, (dx, dy, t_bot), (x0, y0, 0.0), "bot")

    top_support_t = d["top_support_t"]
    for i, (x0, y0, dx, dy) in enumerate(d["top_support_rects"], start=1):
        add(f"top_runner_{i}", (dx, dy, top_support_t),
            (x0, y0, d["top_support_z"]), "static")

    for i, (x0, y0, dx, dy) in enumerate(d["deck_top_rects"], start=1):
        name = "top_deck" if d["deck_top_solid"] else f"top_board_{i}"
        add(name, (dx, dy, t_top), (x0, y0, d["deck_top_base_z"]), "top")
    runners = list(d["y_runners"])
    crosses = list(d["x_crosses"])
    bw, cw = p.bearer_w, p.cross_w
    base_name = "half_lap" if runners and crosses else "full_height"
    if base_name == "half_lap":
        half = h / 2.0
        cross_bands = [(xc - cw / 2.0, xc + cw / 2.0) for xc in crosses]
        runner_bands = [(yc - bw / 2.0, yc + bw / 2.0) for yc in runners]
        for i, yc in enumerate(runners, start=1):
            add(f"runner_{i}_lower", (L, bw, half), (0.0, yc - bw / 2.0, z_base), "static")
            for j, (a, b) in enumerate(_subtract_intervals(L, cross_bands), start=1):
                add(f"runner_{i}_upper_{j}", (b - a, bw, half),
                    (a, yc - bw / 2.0, z_base + half), "static")
        for i, xc in enumerate(crosses, start=1):
            add(f"cross_{i}_upper", (cw, W, half),
                (xc - cw / 2.0, 0.0, z_base + half), "static")
            for j, (a, b) in enumerate(_subtract_intervals(W, runner_bands), start=1):
                add(f"cross_{i}_lower_{j}", (cw, b - a, half),
                    (xc - cw / 2.0, a, z_base), "static")
    else:
        for i, yc in enumerate(runners, start=1):
            add(f"runner_{i}", (L, bw, h), (0.0, yc - bw / 2.0, z_base), "static")
        for i, xc in enumerate(crosses, start=1):
            add(f"cross_{i}", (cw, W, h), (xc - cw / 2.0, 0.0, z_base), "static")
    for i, (lx, ly) in enumerate(d["legs"], start=1):
        add(f"leg_{i}", (bw, bw, h), (lx - bw / 2.0, ly - bw / 2.0, z_base), "static")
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
    # 顶铺板下料 / 外形参考：位置与 3D 共用 deck_top_rects。
    if plastic:
        du.poly(msp, [(0, y), (L, y), (L, y + W), (0, y + W)], layer="MARK")
        du.note(msp, f"塑料托盘一次成型外廓参考（非下料件）  {L:g} × {W:g} × {H:g}",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + GAP + 20.0)
    elif d["deck_top_solid"]:
        du.poly(msp, [(0, y), (L, y), (L, y + W), (0, y + W)], layer="CUT")
        du.note(msp, f"顶铺板（满铺）1 张  {L:g} × {W:g} × {t_top:g}",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + GAP + 20.0)
    elif d["deck_axis"] == "x":
        for x0, _y0, dx, dy in d["deck_top_rects"]:
            du.poly(msp, [(x0, y), (x0 + dx, y), (x0 + dx, y + dy), (x0, y + dy)],
                    layer="CUT")
        n = len(d["deck_top_rects"])
        du.note(msp, f"顶铺板横向条板 x{n}（宽 {p.b:g}／实际间距 {d['deck_gap_actual']:g}）"
                     f"  单条 {W:g} × {p.b:g} × {t_top:g}",
                (0.0, y + W + 14.0), h=12.0)
        y -= (W + GAP + 20.0)
    else:
        n = len(d["deck_top_rects"])
        for i, (_x0, _y0, dx, dy) in enumerate(d["deck_top_rects"]):
            yy = y - i * (dy + 20.0)
            du.poly(msp, [(0, yy), (dx, yy), (dx, yy + dy), (0, yy + dy)], layer="CUT")
        du.note(msp, f"顶铺板纵向条板 x{n}（按垫块三排对位；板宽 {p.b:g}）"
                     f"  单条 {L:g} × {p.b:g} × {t_top:g}",
                (0.0, y + p.b + 14.0), h=12.0)
        y -= (n * (p.b + 20.0) + GAP + 20.0)

    # 九脚板条的三条上部纵向承载条与横向铺板分开下料。
    if d["top_support_rects"] and not plastic:
        n = len(d["top_support_rects"])
        for i, (_x0, _y0, dx, dy) in enumerate(d["top_support_rects"]):
            yy = y - i * (dy + 20.0)
            du.poly(msp, [(0, yy), (dx, yy), (dx, yy + dy), (0, yy + dy)], layer="CUT")
        du.note(msp, f"上部纵向承载条 x{n}（对位三排脚块）  单条 {L:g} × {p.b:g} × {d['top_support_t']:g}",
                (0.0, y + p.b + 14.0), h=12.0)
        y -= (n * p.b + (n - 1) * 20.0 + GAP + 20.0)
    # 底铺板：必须按与装配、BOM 相同的满铺/条板矩形下料。
    if t_bot > 0 and not plastic:
        if d["deck_bottom_solid"]:
            du.poly(msp, [(0, y), (L, y), (L, y + W), (0, y + W)], layer="CUT")
            du.note(msp, f"底铺板（满铺）1 张  {L:g} × {W:g} × {t_bot:g}",
                    (0.0, y + W + 14.0), h=12.0)
            y -= (W + GAP + 20.0)
        elif d["deck_bottom_axis"] == "x":
            for x0, _y0, dx, dy in d["deck_bottom_rects"]:
                du.poly(msp, [(x0, y), (x0 + dx, y), (x0 + dx, y + dy), (x0, y + dy)],
                        layer="CUT")
            n = len(d["deck_bottom_rects"])
            du.note(msp, f"底铺板横向条板 x{n}  单条 {W:g} × {p.b:g} × {t_bot:g}",
                    (0.0, y + W + 14.0), h=12.0)
            y -= (W + GAP + 20.0)
        else:
            n = len(d["deck_bottom_rects"])
            for i, (_x0, _y0, dx, dy) in enumerate(d["deck_bottom_rects"]):
                yy = y - i * (dy + 20.0)
                du.poly(msp, [(0, yy), (dx, yy), (dx, yy + dy), (0, yy + dy)], layer="CUT")
            du.note(msp, f"底铺板纵向条板 x{n}  单条 {L:g} × {p.b:g} × {t_bot:g}",
                    (0.0, y + p.b + 14.0), h=12.0)
            y -= (n * (p.b + 20.0) + GAP + 20.0)
    # 纵梁
    kr = len(d["y_runners"])
    if kr and not plastic:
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
    if mkc and not plastic:
        ox = L + 120.0
        for i in range(mkc):
            xx = ox + i * (W + 60.0)
            du.poly(msp, [(xx, y + GAP), (xx + p.cross_w, y + GAP),
                          (xx + p.cross_w, y + GAP + W), (xx, y + GAP + W)], layer="CUT")
        du.note(msp, f"横撑 x{mkc}（沿宽向，中心 x = "
                     f"{', '.join(f'{v:g}' for v in d['x_crosses'])}）  单条 {W:g} × {p.cross_w:g} × {h:g}",
                (ox, y + GAP + W + 14.0), h=12.0)
    # 垫块
    if d["legs"] and not plastic:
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
        du.note(msp, f"纸护角辅料条 x4（安装位置及 L 型截面由工艺确认，未计入托盘装配）"
                     f"  单条 {L:g} × 40 × {max(t_top, 3.0):g}；按 BB/T 0023-2004 选纵向抗压/抗弯等级",
                (0.0, y + 14.0), h=12.0)
        y -= (4 * 40.0 + 3 * 16.0 + GAP + 20.0)

    # ---------------- B 区：装配俯视（示意，非下料件） ----------------
    y_assy_top = y - GAP
    y_assy_bot = y_assy_top - W
    du.poly(msp, [(0, y_assy_bot), (L, y_assy_bot), (L, y_assy_top), (0, y_assy_top)],
            layer="ASSY", close=True)
    if not d["deck_top_solid"]:
        for x0, y0, dx, dy in d["deck_top_rects"]:
            du.poly(msp, [(x0, y_assy_bot + y0), (x0 + dx, y_assy_bot + y0),
                          (x0 + dx, y_assy_bot + y0 + dy), (x0, y_assy_bot + y0 + dy)],
                    layer="ASSY")
    elif plastic:
        du.note(msp, "（一次成型整体面板；仅示意外廓）",
                (4.0, y_assy_top - 12.0), h=10.0, layer="ASSY")
    # 上层横板之下的纵向承载条：遮挡区隐藏，板缝可见区实画。
    if d["top_support_rects"] and not plastic:
        for x0, y0, dx, dy in d["top_support_rects"]:
            for edge_y in (y0, y0 + dy):
                if edge_y <= 1e-7 or edge_y >= W - 1e-7:
                    continue
                cursor = x0
                for tx, ty, tdx, tdy in d["deck_top_rects"]:
                    if not (ty + 1e-7 < edge_y < ty + tdy - 1e-7):
                        continue
                    a, b = max(x0, tx), min(x0 + dx, tx + tdx)
                    if b <= a + 1e-7:
                        continue
                    if a > cursor + 1e-7:
                        msp.add_line((cursor, y_assy_bot + edge_y), (a, y_assy_bot + edge_y),
                                     dxfattribs={"layer": "ASSY"})
                    msp.add_line((a, y_assy_bot + edge_y), (b, y_assy_bot + edge_y),
                                 dxfattribs={"layer": "ASSY", "linetype": "HIDDEN"})
                    cursor = max(cursor, b)
                if cursor < x0 + dx - 1e-7:
                    msp.add_line((cursor, y_assy_bot + edge_y),
                                 (x0 + dx, y_assy_bot + edge_y),
                                 dxfattribs={"layer": "ASSY"})
    # 底部横向拉结板被顶铺板/纵承载条遮住的边段画隐藏线。
    if (not plastic and p.struct == "jiujiao" and p.deck == "boards"
            and d["deck_bottom_rects"]):
        covers = d["top_support_rects"] + d["deck_top_rects"]
        for x0, y0, dx, dy in d["deck_bottom_rects"]:
            y1 = y0 + dy
            for x in (x0, x0 + dx):
                hidden = []
                for tx, ty, tdx, tdy in covers:
                    if tx + 1e-7 < x < tx + tdx - 1e-7:
                        a, b = max(y0, ty), min(y1, ty + tdy)
                        if b > a + 1e-7:
                            hidden.append((a, b))
                merged = []
                for a, b in sorted(hidden):
                    if merged and a <= merged[-1][1] + 1e-7:
                        merged[-1] = (merged[-1][0], max(merged[-1][1], b))
                    else:
                        merged.append((a, b))
                cursor = y0
                for a, b in merged:
                    if a > cursor + 1e-7:
                        msp.add_line((x, y_assy_bot + cursor), (x, y_assy_bot + a),
                                     dxfattribs={"layer": "ASSY"})
                    msp.add_line((x, y_assy_bot + a), (x, y_assy_bot + b),
                                 dxfattribs={"layer": "ASSY", "linetype": "HIDDEN"})
                    cursor = max(cursor, b)
                if cursor < y1 - 1e-7:
                    msp.add_line((x, y_assy_bot + cursor), (x, y_assy_bot + y1),
                                 dxfattribs={"layer": "ASSY"})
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
        "CUT 层 = 实际下料轮廓；ASSY 层 = 装配俯视示意（非下料件，勿下料）；"
        "DIM 层 = 尺寸标注；NOTES 层 = 本说明；MARK 层 = 一次成型件外形参考。",
        f"材料：{pc.PL.FAMILIES[p.family]['name']}（{pc.PL.FAMILIES[p.family]['cls']}）"
        f"；{pc.PL.treat_text(p.family, p.treat_code, p.ipcc_no)}。",
        f"结构：{pc.PL.STRUCTS[p.struct]['name']}（{pc.PL.STRUCTS[p.struct]['desc']}）；"
        f"进叉形式：{pc.PL.ENTRY[p.entry]['name']}；墩/梁净高 {h:g}；双面铺板间距按净高尺寸链计算。",
        f"平面尺寸：GB/T 2934-2007（联运通用平托盘 主要尺寸及公差）；国际口径 ISO 6780:2003。",
        f"进叉接口判据：叉孔净宽 ≥620（优选）/≥530（仅手动液压）、正交构件间距 ≥190、"
        f"叉内墩最大宽度 ≤160、进叉高度 90~156 —— 华为 DKBA 14512-2022.10 表6 与段270/段271。",
        f"性能与试验：GB/T 4995-2025（选择试验）+ GB/T 4996-2025（试验方法）；"
        f"试验载荷按 GB/T 4995-2025 表 1 取值。出口对应 ISO 8611-1:2025 / ISO 8611-2。",
        f"本图仅表达外形与构件排布，未含厂方工艺修正系数与材料强度计算。"
        f"文字样式 HZ（宋体 TTF）· 中文按 GBK/ANSI_936 落盘 · DXF R2000 (AC1015)。",
    ]
    if d["top_support_n"]:
        notes.append(f"九脚顶面：纵向承载条×{d['top_support_n']}，横向顶铺板×{d['deck_n_top']}；"
                     f"总高 H={H:g} mm，承载条下净高={h:g} mm。")
        notes.append(d["deck_layout_basis"])
    if plastic:
        notes.append("塑料托盘为一次成型件：MARK 仅示外廓，CUT 不含独立板条/梁/垫块下料；3D 支撑为几何示意。")
    if d["joint_type"] == "half_lap":
        notes.append(f"田/日字纵横梁按半搭接实体表达，缺口深 {d['joint_depth']:g}；DXF 矩形为毛坯外形，缺口加工另按此尺寸执行。")
    notes.append("进叉能力仅按 ADR-002 横截面净宽/间距指标判定；货叉全路径扫掠与梁缺口未建模，需按客户叉具/开口详图确认。")
    if p.family == "papercorner":
        notes.append("纸护角 4 条作为辅料下料计入 BOM；安装位置与 L 型折弯截面未定义，故不计入 ASSY/STEP/STL。")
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
