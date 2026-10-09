# -*- coding: utf-8 -*-
"""pallet_core —— 托盘参数化设计核心（v1.0.17 新增）。

输入：外长 L × 外宽 W × **总高 H（含面板）** + 材料族 + 结构型式 + 进叉形式 + 载重输入。
输出：尺寸链、构件排布、BOM、逐向进叉校核、试验选择清单、合规声明、校验错误。

坐标系与术语（写清楚，避免图纸被误读）
--------------------------------------
  x 沿 L（长向），y 沿 W（宽向），z 沿 H（高向）；顶铺板上表面 z = H。
  「短边」= 长度 W 的那两条边（x = 0 / x = L）；自短边进叉 → 货叉**沿 x 行进**。
  「长边」= 长度 L 的那两条边（y = 0 / y = W）；自长边进叉 → 货叉**沿 y 行进**。

  阻挡关系（本程序的口径，图纸上同步印出定义）：
    · 沿 x 行进的货叉，被「y 向占位」的构件阻挡 → 纵梁（沿 x 全长）与垫块（3×3 网格）
    · 沿 y 行进的货叉，被「x 向占位」的构件阻挡 → 横撑（沿 y 全宽）与垫块
  于是每个方向都得到一串「阻挡带」，由此算出：
    · 叉孔净宽 = 最外两条阻挡带**内表面**之间的距离
    · 相邻间距 = 相邻两条阻挡带之间的净空
  判据（可改，改了就在参数表里标注来源）：
    · 叉孔净宽 ≥ 620（优选，适配电动托盘叉车+手动液压）/ ≥ 530（仅手动液压）  华为段271
    · 相邻间距 ≥ 190（液压叉车滚轮长约 170）                                华为段270
    · 叉内墩最大宽度 ≤ 160                                                   华为表6
    · 进叉高度（顶铺板下净高）90 ~ 156                                        华为表6

  说明：以上「净宽/间距」的**度量定义**见 ADR-002；若客户文件对 L1/W1、L2/W2 的定义与本程序
  不同，以客户文件为准 —— 本程序把定义印在图纸上，改参数即可对齐。
"""
import math
import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pallet_lib as PL          # noqa: E402

EDGE_MIN = 6.0                   # 构件端部最小边距（工艺：太靠边会劈裂/压塌）
BOM_UNIT = "mm"


@dataclass
class Params:
    family: str = "plywood"      # pallet_lib.FAMILIES
    struct: str = "chuanzi"      # pallet_lib.STRUCTS
    entry: str = "four"          # two / four
    L: float = 1200.0            # 外长
    W: float = 800.0             # 外宽
    H: float = 126.0             # 总高（含面板）
    deck: str = "boards"         # solid 满铺 / boards 板条
    b: float = 120.0             # 板条宽（deck=boards）
    g: float = 30.0              # 板条间距（deck=boards）
    t_top: float = 15.0          # 顶铺板厚
    t_bot: float = 0.0           # 底铺板厚（0 = 单面）
    bearer_w: float = 80.0       # 纵梁宽 / 垫块边长
    cross_w: float = 80.0        # 横撑宽
    edge_r: float = 0.0          # 纵梁端部边距（0 = 自动拟合进叉净宽）
    edge_c: float = 0.0          # 横撑端部边距（0 = 自动拟合）
    dyn: float = 1000.0          # 动载输入 kg
    static: float = 4000.0       # 静载输入 kg
    rack: float = 0.0            # 货架载输入 kg（0 = 未使用）
    treat_code: str = "HT"       # 实木：HT/MB/DH/SF
    ipcc_no: str = ""            # 处理机构编号
    oem: str = "huawei"          # 校核基准：huawei / geely / tesla / none
    # 判据可改（改了会在参数表里写「已修改，原值…」）
    lim_h: tuple = (90.0, 156.0)
    lim_leg_w: float = 160.0
    lim_entry_pref: float = 620.0
    lim_entry_manual: float = 530.0
    lim_gap: float = 190.0
    name: str = "托盘"


# ---------------------------------------------------------------- 构件排布
def _centers(span, k, w, edge):
    """k 条构件沿 span 排布：k=1 居中；k≥2 两端各留 edge，其余均分（中心距等距）。"""
    if k <= 0:
        return []
    if k == 1:
        return [span / 2.0]
    step = (span - 2.0 * edge - w) / (k - 1.0)
    return [edge + w / 2.0 + i * step for i in range(k)]


def _bands(centers, w):
    return [(c - w / 2.0, c + w / 2.0) for c in sorted(centers)]


def _merge(bands):
    out = []
    for (a, b) in sorted(bands):
        if out and a <= out[-1][1] + 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _open_width(bands, span):
    """叉孔净宽：最外两条阻挡带内表面之间的距离；只有 1 条带时取两侧较大的通道。"""
    m = _merge(bands)
    if not m:
        return span, []
    gaps = []
    for i in range(len(m) - 1):
        gaps.append(m[i + 1][0] - m[i][1])
    if len(m) == 1:
        left = m[0][0]
        right = span - m[0][1]
        return max(left, right), gaps
    return m[-1][0] - m[0][1], gaps


def _auto_edge(span, k, w, need, base):
    """自动边距：让叉孔净宽尽量 ≥ need（取满足条件的最小边距；不满足则退回 base）。

    净宽 = span − 2·edge − 2·w（k ≥ 2）。要净宽 ≥ need → edge ≤ (span − need − 2w)/2。
    取最小边距（= 净宽最大）会牺牲结构，故取「恰好达标」的边距；仍不足则取 base。
    """
    if base > 0:
        return base
    if k < 2:
        return EDGE_MIN
    e_fit = (span - need - 2.0 * w) / 2.0
    e_max = max((span - k * w) / (k + 1.0), EDGE_MIN)
    if e_fit < EDGE_MIN:
        return EDGE_MIN if e_fit < EDGE_MIN else e_fit
    return min(e_fit, e_max)


# ---------------------------------------------------------------- 设计
def design(p):
    d = {}
    fam, st, en = PL.FAMILIES[p.family], PL.STRUCTS[p.struct], PL.ENTRY[p.entry]
    L, W, H = float(p.L), float(p.W), float(p.H)
    t_top, t_bot = float(p.t_top), float(p.t_bot)
    h_leg = H - t_top - t_bot
    d.update(family=fam, struct=st, entry=en, L=L, W=W, H=H,
             t_top=t_top, t_bot=t_bot, h_leg=h_leg, deck=p.deck)

    def deck_rows(tag, t):
        """顶/底铺板下料行。

        板条排布按**两端齐边**（第一条起点 x=0、最后一条终点 x=L，与角墩齐平）——
        这是实做口径：面板不外伸也不内缩，STEP 包围盒才等于托盘外廓。
        用户填的「板条间距 g」是**目标间距**，实际间距由条数均分得出（参数表里给出实际值）。
        """
        if t <= 0:
            return [], dict(n=0, pitch=0.0, gap=0.0, edge=0.0)
        if p.deck == "solid":
            return [(tag, 1.0, L, W, t)], dict(n=1, pitch=0.0, gap=0.0, edge=0.0)
        n = max(int(round((L - p.b) / (p.b + p.g))) + 1, 2)
        n = int(min(n, max(int((L + 1e-9) // 10), 2)))
        pitch = (L - p.b) / (n - 1.0)
        gap = pitch - p.b
        while gap < 0 and n > 2:
            n -= 1
            pitch = (L - p.b) / (n - 1.0)
            gap = pitch - p.b
        # 料长 = W（板条横跨整宽）、料宽 = b —— BOM 里按「长×宽×厚」读才通顺
        return [(tag, float(n), W, p.b, t)], dict(n=n, pitch=pitch, gap=gap, edge=0.0)

    rows_t, info_t = deck_rows("顶铺板", t_top)
    d["deck_rows_top"] = rows_t
    d["deck_n_top"] = info_t["n"]
    d["deck_pitch"] = info_t["pitch"]
    d["deck_gap_actual"] = info_t["gap"]
    d["deck_edge"] = info_t["edge"]
    rows_b = []
    if t_bot > 0:
        rows_b, info_b = deck_rows("底铺板", t_bot)
        d["deck_rows_bot"] = rows_b
        d["deck_n_bot"] = info_b["n"]

    # ---- 纵梁 / 横撑 / 垫块 ----
    kr, mkc = int(st["runners_l"]), int(st["cross_l"])
    legs = st["legs"]
    e_r = _auto_edge(W, kr, p.bearer_w, p.lim_entry_pref, p.edge_r)
    e_c = _auto_edge(L, mkc, p.cross_w, p.lim_entry_pref, p.edge_c)
    if kr >= 2 and legs:
        # 九脚：垫块列/行的端部边距同样按净宽拟合
        e_r = _auto_edge(W, legs[0], p.bearer_w, p.lim_entry_pref, p.edge_r)
    d["edge_r"], d["edge_c"] = e_r, e_c

    y_runners = _centers(W, kr, p.bearer_w, e_r) if kr else []
    x_crosses = _centers(L, mkc, p.cross_w, e_c) if mkc else []
    d["y_runners"], d["x_crosses"] = y_runners, x_crosses
    d["bearer_w"], d["cross_w"] = p.bearer_w, p.cross_w

    leg_xy = []
    if legs:
        nx, ny = int(legs[0]), int(legs[1])
        ex = _auto_edge(L, nx, p.bearer_w, p.lim_entry_pref, p.edge_r)
        ey = _auto_edge(W, ny, p.bearer_w, p.lim_entry_pref, p.edge_r)
        d["leg_edge"] = (ex, ey)
        for x in _centers(L, nx, p.bearer_w, ex):
            for y in _centers(W, ny, p.bearer_w, ey):
                leg_xy.append((x, y))
    d["legs"] = leg_xy

    # ---- 逐向进叉校核 ----
    # 沿 x 行进：阻挡带取 y 向占位（纵梁 + 垫块）
    bands_x = _bands(y_runners, p.bearer_w) + _bands([y for (_, y) in leg_xy], p.bearer_w)
    # 沿 y 行进：阻挡带取 x 向占位（横撑 + 垫块）
    bands_y = _bands(x_crosses, p.cross_w) + _bands([x for (x, _) in leg_xy], p.bearer_w)
    ow_x, gaps_x = _open_width(bands_x, W)
    ow_y, gaps_y = _open_width(bands_y, L)
    d["open_x"], d["open_y"] = ow_x, ow_y
    d["gaps_x"], d["gaps_y"] = gaps_x, gaps_y
    d["gap_x_min"] = min(gaps_x) if gaps_x else None
    d["gap_y_min"] = min(gaps_y) if gaps_y else None

    def _entry_state(ow, gaps):
        gmin = min(gaps) if gaps else None
        ok_gap = (gmin is None) or (gmin >= p.lim_gap - 1e-9)
        if ow >= p.lim_entry_pref - 1e-9 and ok_gap:
            return "四向可用（优选档）"
        if ow >= p.lim_entry_manual - 1e-9 and ok_gap:
            return "可用（仅适配手动液压叉车）"
        return "不可用"

    sx = _entry_state(ow_x, gaps_x)
    sy = _entry_state(ow_y, gaps_y)
    d["state_x"], d["state_y"] = sx, sy
    n_ok = sum(1 for s in (sx, sy) if s != "不可用")
    d["entry_actual"] = "four" if n_ok == 2 else ("two" if n_ok == 1 else "none")

    # ---- 材料用量 ----
    def area(mm_l, mm_w):
        return mm_l * mm_w / 1e6

    a_deck = 0.0
    for (_tag, n, ln, wd, _t) in (rows_t + rows_b):
        a_deck += n * area(ln, wd)
    a_bearer = kr * area(L, p.bearer_w) if kr else 0.0
    a_cross = mkc * area(W, p.cross_w) if mkc else 0.0
    a_legs = len(leg_xy) * area(p.bearer_w, p.bearer_w)
    d.update(area_deck=a_deck, area_bearer=a_bearer, area_cross=a_cross, area_legs=a_legs,
             area_total=a_deck + a_bearer + a_cross + a_legs)

    # ---- BOM ----
    bom = []
    if rows_t:
        (_tag, n, ln, wd, t) = rows_t[0]
        nm = ("顶铺板（满铺）" if p.deck == "solid" else
              f"顶铺板板条（宽 {p.b:g}／实际间距 {d['deck_gap_actual']:g}）")
        bom.append((nm, n, f"{ln:g} × {wd:g} × {t:g}", "张/条"))
    if rows_b:
        (_tag, n, ln, wd, t) = rows_b[0]
        bom.append(("底铺板", n, f"{ln:g} × {wd:g} × {t:g}", "张/条"))
    if kr:
        bom.append((f"纵梁（沿长向 ×{kr}）", kr, f"{L:g} × {p.bearer_w:g} × {h_leg:g}", "条"))
    if mkc:
        bom.append((f"横撑（沿宽向 ×{mkc}）", mkc, f"{W:g} × {p.cross_w:g} × {h_leg:g}", "条"))
    if leg_xy:
        bom.append((f"垫块（{len(leg_xy)} 个）", len(leg_xy),
                    f"{p.bearer_w:g} × {p.bearer_w:g} × {h_leg:g}", "个"))
    d["bom"] = bom
    # 连接件参考用量（明确标注为参考，工艺按厂内标准调整）
    nails = 0
    d["open_x"], d["open_y"] = ow_x, ow_y
    d["bands_x"], d["bands_y"] = _merge(bands_x), _merge(bands_y)
    if rows_t:
        nails += int(rows_t[0][1]) * max(kr + mkc, 1) * 3
    nails += (kr + mkc + len(leg_xy)) * 4
    d["nails_ref"] = nails

    # ---- 校验 ----
    errs, notes = [], []
    if h_leg <= 0:
        errs.append(f"总高 {H:g} 减去顶铺板 {t_top:g} 与底铺板 {t_bot:g} 后，墩/梁高 "
                    f"{h_leg:g} ≤ 0：请加大总高，或减小板厚")
    if t_top <= 0:
        errs.append("顶铺板厚必须 > 0（塑料托盘请填「名义面板厚」，只影响出图不影响工艺）")
    if p.deck == "boards" and p.b >= L:
        errs.append(f"板条宽 {p.b:g} ≥ 外长 {L:g}：请减小板条宽或改「满铺」")
    hi, hh = p.lim_h
    if d["h_leg"] < hi - 1e-9 or d["h_leg"] > hh + 1e-9:
        notes.append((f"进叉高度 {h_leg:g} 不在 {hi:g}~{hh:g} 区间",
                      f"华为 DKBA 14512-2022.10 表6（叉内墩最大宽度/进叉高度）"))
    if max(p.bearer_w, p.cross_w) > p.lim_leg_w + 1e-9:
        notes.append((f"叉内墩最大宽度 {max(p.bearer_w, p.cross_w):g} > {p.lim_leg_w:g}",
                      "华为 DKBA 14512-2022.10 表6"))
    def _entry_note(tag, ow, gmin):
        if ow >= p.lim_entry_pref - 1e-9:
            return
        if ow >= p.lim_entry_manual - 1e-9:
            notes.append((f"{tag}叉孔净宽 {ow:g} < 优选 {p.lim_entry_pref:g}"
                          f"（≥{p.lim_entry_manual:g}，仅适配手动液压叉车）",
                          "华为 DKBA 14512-2022.10 段271"))
        else:
            notes.append((f"{tag}叉孔净宽 {ow:g} < {p.lim_entry_manual:g}（不满足最小要求）",
                          "华为 DKBA 14512-2022.10 段271"))
        if gmin is not None and gmin < p.lim_gap - 1e-9:
            notes.append((f"{tag}相邻构件净间距 {gmin:g} < {p.lim_gap:g}",
                          "华为 DKBA 14512-2022.10 段270（液压叉车滚轮长约 170）"))
    _entry_note("短边进叉", ow_x, d["gap_x_min"])
    _entry_note("长边进叉", ow_y, d["gap_y_min"])
    if p.entry == "four" and d["entry_actual"] != "four":
        notes.append((f"选了「四向进叉」，但按当前构件排布只有 "
                      f"{'一个' if d['entry_actual'] == 'two' else '零个'}方向达标 —— "
                      f"请减小墩宽/横撑宽、加大端部边距，或改选「双向进叉」/换结构", "本程序几何校核"))
    if p.entry == "two" and d["entry_actual"] == "none":
        notes.append(("两个方向都不达标：请检查墩宽、横撑宽与总高", "本程序几何校核"))
    if fam["cls"] == "实木" and not p.ipcc_no:
        notes.append(("实木托盘未填处理机构编号：IPPC 标识无法完整", "IPPC 标识规范"))
    if fam["cls"] == "纸基":
        notes.append(("纸基托盘的承载能力须按客户实测/送样确认（无专门国标）", "docs/standards §E"))

    # ---- 载重对照（只对照，不自行判定） ----
    load_rows = [("动载（输入）", f"{p.dyn:g} kg"), ("静载（输入）", f"{p.static:g} kg")]
    if p.rack > 0:
        load_rows.append(("货架载（输入）", f"{p.rack:g} kg"))
    oem = PL.OEM.get(p.oem) if p.oem in PL.OEM else None
    if oem and p.oem == "huawei":
        load_rows.append(("华为表6 参考（1200×800 胶合板四向进叉）",
                          f"动载 ≤{oem['dyn_max']:g} / 静载 ≤{oem['static_max']:g}"))
        if p.dyn > oem["dyn_max"] + 1e-9:
            notes.append((f"动载输入 {p.dyn:g} 超过华为表6 参考上限 {oem['dyn_max']:g}",
                          "华为 DKBA 14512-2022.10 表6"))
        if p.static > oem["static_max"] + 1e-9:
            notes.append((f"静载输入 {p.static:g} 超过华为表6 参考上限 {oem['static_max']:g}",
                          "华为 DKBA 14512-2022.10 表6"))
    d["load_rows"] = load_rows
    d["checks"] = notes

    # ---- 参数表行 ----
    rows = []
    rows.append(("— 基本", ""))
    rows.append(("材料族", f"{fam['name']}（{fam['cls']}）"))
    rows.append(("结构型式", f"{st['name']}（{st['desc']}）"))
    rows.append(("进叉形式", f"{en['name']} {en['term']}"))
    rows.append(("外尺寸 L×W×H（含面板）", f"{L:g} × {W:g} × {H:g}"))
    rows.append(("顶/底铺板", f"{'满铺' if p.deck == 'solid' else '板条'}"
                              f" t顶={t_top:g} / t底={t_bot:g}"))
    if p.deck == "boards":
        rows.append(("板条", f"宽 {p.b:g} · {d['deck_n_top']:g} 条 · 实际间距 "
                             f"{d['deck_gap_actual']:g}（目标 {p.g:g}）· 两端齐边"))
    rows.append(("— 尺寸链", ""))
    rows.append(("墩/梁高（顶铺板下净高）", f"{h_leg:g}"))
    rows.append(("纵梁 / 横撑 / 垫块", f"{kr} / {mkc} / {len(leg_xy)}"))
    if y_runners:
        rows.append(("纵梁中心 y", ", ".join(f"{v:g}" for v in y_runners)))
    if x_crosses:
        rows.append(("横撑中心 x", ", ".join(f"{v:g}" for v in x_crosses)))
    rows.append(("端部边距 纵梁/横撑", f"{e_r:g} / {e_c:g}"))
    rows.append(("— 进叉校核", ""))
    rows.append(("短边进叉（货叉沿长向）",
                 f"叉孔净宽 {ow_x:g} · 相邻间距 {_f(d['gap_x_min'])} · {sx}"))
    rows.append(("长边进叉（货叉沿宽向）",
                 f"叉孔净宽 {ow_y:g} · 相邻间距 {_f(d['gap_y_min'])} · {sy}"))
    rows.append(("实际进叉形式", PL.ENTRY[d["entry_actual"]]["name"]
                 if d["entry_actual"] in PL.ENTRY else "无"))
    rows.append(("— 材料", ""))
    rows.append(("顶/底铺板面积", f"{a_deck:.4f} m²"))
    rows.append(("纵梁 / 横撑 / 垫块面积",
                 f"{a_bearer:.4f} / {a_cross:.4f} / {a_legs:.4f} m²"))
    rows.append(("展开/用材总面积", f"{d['area_total']:.4f} m²"))
    rows.append(("连接件（参考）", f"约 {nails} 点（每接点 3~4，按厂内工艺调整）"))
    rows.append(("— 载重", ""))
    rows += load_rows
    rows.append(("— 处理与合规", ""))
    rows.append(("材料说明", fam["materials"]))
    rows.append(("处理方式", PL.treat_text(p.family, p.treat_code, p.ipcc_no)))
    rows.append(("工艺", fam["process"]))
    rows.append(("依据", fam["source"]))
    if oem:
        rows.append((f"校核基准", f"{oem['name']}"))
    return errs, rows, d


def _f(v):
    return "—" if v is None else f"{v:g}"


def report(p):
    """与其它模块同签名：(errs, rows, d)。"""
    return design(p)


def test_plan(p, d):
    """GB/T 4995-2025 试验选择清单（项目名来自 GB/T 4996-2025；载荷数值不臆造）。"""
    rows = [("试验项目", "对应考核", "出处")]
    for nm, what, src in PL.TESTS:
        rows.append((nm, what, src))
    return rows


def compliance_lines(p, d):
    """图纸技术要求用的合规声明（每条都带来源）。"""
    fam = PL.FAMILIES[p.family]
    out = [
        f"1. 尺寸口径：外廓 {p.L:g}×{p.W:g}×{p.H:g}（总高含面板）；平面尺寸按现行 "
        f"GB/T 2934-2007（联运通用平托盘 主要尺寸及公差）；国际口径见 ISO 6780:2003。",
        f"2. 进叉形式：{PL.ENTRY[p.entry]['name']}（{PL.ENTRY[p.entry]['term']}）；"
        f"术语按 GB/T 3716-2023（等同 ISO 445:2013）。",
        f"3. 进叉接口：叉孔净宽短边 {d['open_x']:g} / 长边 {d['open_y']:g}；"
        f"墩/梁高（顶铺板下净高）{d['h_leg']:g}；叉内墩最大宽度 "
        f"{max(p.bearer_w, p.cross_w):g}。判据：净宽 ≥620（优选）/≥530（仅手动液压）、"
        f"正交构件间距 ≥190、墩宽 ≤160、进叉高度 90~156 —— 依据华为 "
        f"DKBA 14512-2022.10 表6 与段270/段271。",
        f"4. 性能与试验：按 GB/T 4995-2025（平托盘 性能要求和试验选择）选择试验项目，"
        f"试验方法按 GB/T 4996-2025（平托盘 试验方法）；试验载荷按 GB/T 4995-2025 表 1 取值。"
        f"出口对应 ISO 8611-1:2025 / ISO 8611-2。",
        f"5. 材料与处理：{fam['materials']}；{PL.treat_text(p.family, p.treat_code, p.ipcc_no)}。",
    ]
    if fam["ispm15_exempt"]:
        out.append("6. 出口检疫：本托盘为人工板/非木质材料，属 ISPM 15 豁免范围，免熏蒸、"
                   "不适用 IPPC 标识。")
    else:
        out.append(f"6. 出口检疫：实木件须按 ISPM 15 完成 "
                   f"{PL.treat_text(p.family, p.treat_code, p.ipcc_no)}，"
                   f"并在实木件上加施 IPPC 标识（不得自行印制）。")
    out.append(f"7. 连接：{fam['process']}；连接件参考用量约 {d['nails_ref']} 点，"
               f"按厂内工艺标准执行（本条为参考值，非标准限值）。")
    if p.oem in PL.OEM:
        out.append(f"8. 主机厂依据：{PL.OEM[p.oem]['name']}（校核基准见 "
                   f"docs/standards/pallet-standards.md D 节，逐条带锚点）。")
    out.append("9. 本图仅表达外形与构件排布；未含厂方工艺修正系数与材料强度计算。")
    return out


if __name__ == "__main__":
    p = Params()
    errs, rows, d = design(p)
    print("errs:", errs)
    for k, v in rows:
        print(f"  {k:28s} {v}")
    print("checks:")
    for t, s in d["checks"]:
        print(f"  - {t}   [{s}]")
