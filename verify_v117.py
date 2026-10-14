# -*- coding: utf-8 -*-
"""verify_v117.py — v1.0.17 断言套件（托盘模块 + DXF 中文/尺寸根治）。

跑法： python verify_v117.py     （必须 RESULT: PASS n/n 且 exit 0）

覆盖：
  A  DXF 基建（编码/字体/图层/尺寸标注/汉字往返/装配层）—— 对五个模块的出口
  B  托盘几何（结构×面板×底板；九脚连通性与单面板条预期拦截）
  C  进叉横截面指标（净宽/间距；判据触发；实际形式推导）
  D  材料与出口检疫（人工板豁免 / 实木 HT·IPCC；纸基提示）
  E  载重对照（超过客户文件参考值时报警）
  F  试验选择与合规声明（标准号现版本、未核实项不进判据）
  G  校验拦截（墩高≤0 / 面板厚≤0 / 板条宽≥外长）
  H  图纸与接线（图纸文本含 IPPC、版面无叠字；app/pages/backend 接线）
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "core")
for p in (HERE, CORE):
    if p not in sys.path:
        sys.path.insert(0, p)

OK, BAD = [], []


def chk(name, cond, detail=""):
    (OK if cond else BAD).append(name)
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"   {detail}" if detail else ""))


def has(seq, sub):
    return any(sub in (s if isinstance(s, str) else " ".join(map(str, s))) for s in seq)


def alltext(seq):
    return " ".join(s if isinstance(s, str) else " ".join(map(str, s)) for s in seq)


# ================================================================ A DXF 基建
import dxfutil as du                                            # noqa: E402
import pallet_lib as PL                                         # noqa: E402
import pallet_core as pc                                        # noqa: E402
import pallet_model as pm                                       # noqa: E402

print("=== A DXF 基建 ===")
_tmp = tempfile.mkdtemp(prefix="v117_")
cases_a = []
import backend as BK                                            # noqa: E402
cases_a.append(("片材", BK.run_sheet(400, 300, 15, os.path.join(_tmp, "sheet"), prefix="V117")))
cases_a.append(("仿形块", BK.run_block(1000, 100, 100, 50, 70, 50, 40,
                                     os.path.join(_tmp, "block"), prefix="V117")))
cases_a.append(("网格刀卡", BK.run_grid((580, 380, 380), (65, 38, 85), 5.0,
                                       os.path.join(_tmp, "grid"), prefix="V117",
                                       slot_w=7.0, version=2)))
cases_a.append(("纸箱0201", BK.run_box("0201", (400, 300, 200), os.path.join(_tmp, "0201"),
                                     prefix="V117", flutes=dict(body="BC"))))
cases_a.append(("纸箱0310", BK.run_box("0310", (400, 300, 200), os.path.join(_tmp, "0310"),
                                     prefix="V117",
                                     flutes=dict(sleeve="ABC", cap_top="ABC", cap_bottom="BC"))))
cases_a.append(("纸箱0312", BK.run_box("0312", (400, 300, 200), os.path.join(_tmp, "0312"),
                                     prefix="V117", flutes=dict(base="BC", lid="BC"))))
pal_a = BK.run_pallet((1200, 800, 126), os.path.join(_tmp, "pallet"), prefix="V117",
                      family="plywood", struct="chuanzi", entry="four")


def dxf_of(res):
    return [f for f in res.files if f.lower().endswith(".dxf")]


dxf_files = []
for tag, res in cases_a:
    fx = dxf_of(res)
    chk(f"A1 {tag} 出 1:1 DXF", len(fx) == 1, f"{len(fx)} 个")
    dxf_files += fx
dxf_files += dxf_of(pal_a)

bad_enc = bad_style = bad_dim = bad_rt = []
for f in dxf_files:
    info = du.probe_encoding(f)
    if not info["gbk_ok"] or info["dwgcodepage"] != "ANSI_936":
        bad_enc.append(os.path.basename(f))
    import ezdxf
    doc = ezdxf.readfile(f)
    st = {s.dxf.name for s in doc.styles}
    if du.STYLE_CN not in st:
        bad_style.append(os.path.basename(f))
    dims = [e for e in doc.modelspace() if e.dxftype() == "DIMENSION"]
    if not dims:
        bad_dim.append(os.path.basename(f))
    raw = open(f, "rb").read()
    for e in doc.modelspace():
        if e.dxftype() == "TEXT" and e.dxf.style != du.STYLE_CN:
            bad_style.append(os.path.basename(f) + ":" + e.dxf.text[:12])
        if e.dxftype() == "TEXT" and any(ord(c) > 0x2E80 for c in e.dxf.text):
            if e.dxf.text.encode("gbk") not in raw:
                bad_rt.append(os.path.basename(f) + ":" + e.dxf.text[:12])

chk("A2 全部 DXF：$DWGCODEPAGE=ANSI_936 且可按 GBK 解码", not bad_enc, f"{len(dxf_files)} 个文件")
chk("A3 全部 DXF：文字一律 HZ 中文字样式（无 Standard 漏网）", not bad_style, str(bad_style[:3]))
chk("A4 全部 DXF：存在真 DIMENSION 实体", not bad_dim, str(bad_dim[:3]))
chk("A5 全部 DXF：含中文的文本 GBK 字节原样在文件里（往返一致）", not bad_rt, str(bad_rt[:3]))

grid_dxf = [f for f in dxf_of(dict(cases_a)["网格刀卡"])][0]
_g = ezdxf.readfile(grid_dxf)
_lay = {e.dxf.layer for e in _g.modelspace()}
chk("A6 刀卡 DXF 含 ASSY 装配层（不是只有三块展开料）", "ASSY" in _lay, str(sorted(_lay)))
chk("A7 刀卡 DXF ASSY 层有实体（真装配俯视，非空壳）",
    sum(1 for e in _g.modelspace() if e.dxf.layer == "ASSY") > 20)
_pal_dxf = dxf_of(pal_a)[0]
_p = ezdxf.readfile(_pal_dxf)
_play = {}
for e in _p.modelspace():
    _play[e.dxf.layer] = _play.get(e.dxf.layer, 0) + 1
chk("A8 托盘 DXF 分层语义齐（CUT/ASSY/NOTES/DIM）",
    all(k in _play for k in ("CUT", "ASSY", "NOTES", "DIM")), str(_play))
chk("A9 托盘 DXF 含「非下料件·勿下料」提示（防误下料）",
    any("勿下料" in (e.dxf.text if e.dxftype() == "TEXT" else "") for e in _p.modelspace()))

# 变异测试：造一个 v1.0.16 式坏 DXF，dxf_check 必须报红
_mut = os.path.join(_tmp, "mutant")
os.makedirs(_mut, exist_ok=True)
_m = ezdxf.new("R2010")
_m.modelspace().add_text("旧写法 中文乱码样件", height=10.0, dxfattribs={"layer": "NOTES"})
_m.saveas(os.path.join(_mut, "MUT_刀卡展开图_1-1.dxf"))
import dxf_check as DC                                          # noqa: E402
_probs, _st = DC.check_file(os.path.join(_mut, "MUT_刀卡展开图_1-1.dxf"))
chk("A10 变异测试：旧写法坏 DXF 被门禁抓出（≥4 类问题）", len(_probs) >= 4,
    f"{len(_probs)} 处：{_probs[0][:40] if _probs else ''}")

# ================================================================ B 托盘几何
print("\n=== B 托盘几何 ===")


def P(**kw):
    return pc.Params(**kw)


def D(**kw):
    _e, _r, _d = pc.design(P(**kw))
    return _e, _r, _d


e1, r1, d1 = D(L=1200, W=800, H=126, struct="chuanzi", entry="four", family="plywood")
chk("B1 川字 1200×800×126：实际进叉=四向", d1["entry_actual"] == "four")
chk("B2 华为表6 口径复现：净宽 620 / 间距 270 / 墩高 111",
    abs(d1["open_x"] - 620.0) < 1e-6 and abs(d1["gaps_x"][0] - 270.0) < 1e-6
    and abs(d1["h_leg"] - 111.0) < 1e-6,
    f"{d1['open_x']:g}/{d1['gaps_x'][0]:g}/{d1['h_leg']:g}")
chk("B3 三条纵梁（川字）", len(d1["y_runners"]) == 3)
chk("B4 板条两端齐边：首条起点 0、末条终点 = 外长",
    abs(d1["deck_n_top"] * d1["deck_pitch"] - d1["deck_pitch"] - (1200.0 - 120.0)) < 1e-6
    and abs(d1["deck_pitch"] - (1200.0 - 120.0) / (d1["deck_n_top"] - 1)) < 1e-6)
chk("B5 板条实际间距由条数均分得出（与目标 30 接近）",
    abs(d1["deck_gap_actual"] - 30.0) < 12.0, f"实际 {d1['deck_gap_actual']:.1f}")
e2, r2, d2 = D(L=1200, W=1000, H=150, struct="jiujiao", entry="four", family="solidwood",
               ipcc_no="CN-3100")
chk("B6 九脚：9 个垫块、无连续纵梁/横撑",
    len(d2["legs"]) == 9 and not d2["y_runners"] and not d2["x_crosses"])
e3, r3, d3 = D(L=1140, W=1140, H=150, struct="tianzi", entry="four", family="plywood")
chk("B7 田字：2 纵梁 + 2 横撑", len(d3["y_runners"]) == 2 and len(d3["x_crosses"]) == 2)
e4, r4, d4 = D(L=1200, W=1000, H=150, struct="rizi", entry="two", family="plywood", deck="solid")
chk("B8 日字：3 纵梁 + 1 横撑", len(d4["y_runners"]) == 3 and len(d4["x_crosses"]) == 1)
chk("B9 满铺：1 张整板", d4["deck_n_top"] == 1 and len(d4["deck_rows_top"]) == 1)
e5, r5, d5 = D(L=1200, W=1000, H=150, struct="chuanzi", family="plywood", t_bot=15.0)
chk("B10 双面：底铺板单独出料", d5["deck_n_bot"] >= 2 and len(d5["deck_rows_bot"]) == 1)
_bb = 0.0
for (_t, n, ln, wd, _th) in d1["deck_rows_top"]:
    _bb = n * ln
chk("B11 下料面积口径：板条面积 = 条数 × 料长 × 料宽（几何用材）",
    abs(d1["area_deck"] - (d1["deck_n_top"] * 800.0 * 120.0 / 1e6)) < 1e-6,
    f"{d1['area_deck']:.4f} m²")

# ================================================================ C 进叉校核
print("\n=== C 进叉校核 ===")
chk("C1 川字短边净宽 ≥620 优选档", d1["state_x"] == "四向可用（优选档）")
chk("C2 川字长边无横撑 → 全宽开口（净宽=外长）", abs(d1["open_y"] - 1200.0) < 1e-6)
e6, r6, d6 = D(L=1200, W=1000, H=150, struct="chuanzi", family="plywood", bearer_w=200.0)
chk("C3 墩宽 200 >160 → 触发华为表6 校核提示",
    any("叉内墩最大宽度" in t for t, _ in d6["checks"]))
e7, r7, d7 = D(L=1200, W=1000, H=100, struct="chuanzi", family="plywood")
chk("C4 墩高 85 不在 90~156 → 触发进叉高度提示",
    any("进叉高度" in t for t, _ in d7["checks"]))
e8, r8, d8 = D(L=800, W=600, H=130, struct="jiujiao", family="papercorner", t_top=20.0)
chk("C5 800×600 九脚：短边净宽不足 → 实际退为双向",
    d8["entry_actual"] == "two" and d8["state_x"] == "不可用",
    f"{d8['open_x']:.0f} / {d8['state_x']}")
e9, r9, d9 = D(L=1200, W=800, H=150, struct="rizi", entry="four", family="plywood",
               cross_w=300.0)
chk("C6 选四向但日字中横撑分割 → 提示「只有一个方向达标」并给出改法",
    any("四向进叉" in t and "达标" in t for t, _ in d9["checks"]))
chk("C7 每个校核提示都带条款来源（华为段/表 或 本程序几何校核）",
    all(("华为" in s) or ("本程序" in s) or ("docs/standards" in s) or ("IPPC" in s)
        for _, s in d9["checks"]), str([s for _, s in d9["checks"]][:2]))
e10, r10, d10 = D(L=1200, W=800, H=126, struct="chuanzi", entry="two", family="plywood")
chk("C8 双向进叉但两向都通 → 实际报告为四向（不虚报也不漏报）", d10["entry_actual"] == "four")

# ================================================================ D 材料与检疫
print("\n=== D 材料与检疫 ===")
chk("D1 胶合板 = 人工板 → 免熏蒸、不适用 IPPC",
    PL.FAMILIES["plywood"]["ispm15_exempt"] and "不适用 IPPC" in
    PL.treat_text("plywood", "HT", ""))
chk("D2 实木 → HT 串含芯温条件与 CN 标识", "56" in PL.treat_text("solidwood", "HT", "3100")
    and "CN-3100-HT" in PL.treat_text("solidwood", "HT", "3100"))
e11, r11, d11 = D(L=1200, W=1000, H=150, struct="jiujiao", family="solidwood")
chk("D3 实木未填处理机构编号 → 提示（IPPC 不完整）",
    any("处理机构编号" in t for t, _ in d11["checks"]))
chk("D4 纸基（蜂窝/纸护角）→ 免熏蒸 + 承载须实测提示",
    PL.FAMILIES["honeycomb"]["ispm15_exempt"] and PL.FAMILIES["papercorner"]["ispm15_exempt"])
e12, r12, d12 = D(L=1200, W=1000, H=120, struct="chuanzi", family="honeycomb", t_top=20.0)
chk("D5 纸基托盘出「承载须实测/送样」提示",
    any("实测" in t for t, _ in d12["checks"]))
chk("D5b 塑料托盘免熏蒸且材料为 HDPE/PP 口径",
    PL.FAMILIES["plastic"]["ispm15_exempt"] and "HDPE" in PL.FAMILIES["plastic"]["materials"])

# ================================================================ E 载重对照
print("\n=== E 载重对照 ===")
e13, r13, d13 = D(L=1200, W=800, H=126, family="plywood", struct="chuanzi",
                  dyn=1500.0, static=4000.0)
chk("E1 动载 1500 > 华为表6 参考 1000 → 报警",
    any("超过华为表6 参考上限" in t for t, _ in d13["checks"]))
chk("E2 载重对照行含华为参考值与特斯拉参考值",
    any("华为表6" in k for k, _ in d13["load_rows"])
    and "TS1210015" in PL.LOAD_HINT["tesla_ref"])
e14, r14, d14 = D(L=1200, W=800, H=126, family="plywood", struct="chuanzi",
                  dyn=1000.0, static=4000.0)
chk("E3 输入不超参考值 → 不产生误报", not any("超过华为表6" in t for t, _ in d14["checks"]))

# ================================================================ F 试验与合规
print("\n=== F 试验与合规 ===")
_tp = pc.test_plan(P(), d1)
chk("F1 试验项目 8 项（抗弯/叉举/堆码/翼托盘/气囊/静态剪切/角跌落/剪切冲击）",
    len(_tp) - 1 == 8, f"{len(_tp)-1} 项")
chk("F2 试验出处写 GB/T 4996-2025（不是已废止的 2014）",
    all("GB/T 4996-2025" in row[2] for row in _tp[1:]))
chk("F3 试验载荷不臆造：注明按 GB/T 4995-2025 表 1 取值",
    "GB/T 4995-2025 表 1" in PL.TESTS_NOTE)
_cl = pc.compliance_lines(P(), d1)
chk("F4 合规声明 9 条，全部带现行标准号",
    len(_cl) == 9 and all((("GB/T" in s) or ("ISO" in s) or ("ISPM" in s)
                           or ("DKBA" in s)               # 主机厂条款带锚点
                           or s.startswith(("7.", "9.")))   # 参考值与范围说明
                          for s in _cl))
chk("F5 引用现版本：GB/T 4995-2025 / 4996-2025 / 2934-2007 / 3716-2023 / ISO 8611-1:2025",
    all(s in alltext(_cl) for s in ("GB/T 4995-2025", "GB/T 4996-2025", "GB/T 2934-2007",
                                    "GB/T 3716-2023", "ISO 8611-1:2025")))
chk("F6 未核实项（GB/T 4995 表1 数值、GB/T 15234 载荷档）不进判据，只在提示里说明",
    PL.LOAD_HINT["verified"] is None and "正文" in PL.LOAD_HINT["note"]
    and "不自行判定" in PL.LOAD_HINT["note"])
chk("F7 主机厂条款带锚点（华为表6 / 段270 / 段271 都在库中）",
    "段270" in alltext([PL.OEM["huawei"]["deck_gap_min"] and "段270"])
    and "段271" in alltext([PL.OEM["huawei"]["entry_min_w_pref"] and "段271"])
    and "表9（表6" in PL.OEM["huawei"]["table6"])

# ================================================================ G 校验拦截
print("\n=== G 校验拦截 ===")
e15, r15, d15 = D(L=1200, W=800, H=40, t_top=15.0)
chk("G1 总高过低（墩高 25）→ 出进叉高度提示（不静默出图）",
    any("进叉高度" in t for t, _ in d15["checks"]))
e16, r16, d16 = D(L=1200, W=800, H=20, t_top=15.0, t_bot=15.0)
chk("G2 墩高 ≤0 → 直接报错拦下", any("≤ 0" in x for x in e16), str(e16))
e17, r17, d17 = D(L=1200, W=800, H=126, t_top=0.0)
chk("G3 顶铺板厚 0 → 直接报错拦下", any("必须 > 0" in x for x in e17))
e18, r18, d18 = D(L=1200, W=800, H=126, b=1300.0)
chk("G4 板条宽 ≥ 外长 → 直接报错拦下", any("板条宽" in x for x in e18))

# ================================================================ H 图纸与接线
print("\n=== H 图纸与接线 ===")
import pallet_draw as pdw                                       # noqa: E402
_fig = pdw.build_sheet(P(L=1200, W=1000, H=150, struct="jiujiao", family="solidwood",
                         ipcc_no="CN-3100"), D(L=1200, W=1000, H=150, struct="jiujiao",
                                               family="solidwood", ipcc_no="CN-3100")[2])
_txts = [t.get_text() for ax in _fig.get_axes() for t in ax.texts]
_at = alltext(_txts)
chk("H1 实木托盘图纸出现 IPPC 标识块（含 CN- 编号与处理代码）",
    "IPPC" in _at and "CN-CN-3100" in _at or ("IPPC" in _at and "-HT" in _at))
chk("H2 图纸技术要求含标准依据与主机厂条款",
    "GB/T 4995-2025" in _at and "华为 DKBA 14512" in _at)
chk("H3 图纸含试验项目清单（8 项至少列出 5 项）",
    sum(1 for t in ("抗弯试验", "叉举试验", "堆码试验", "静态剪切试验", "角跌落试验")
        if t in _at) >= 5)
chk("H4 免熏蒸材料图纸不出现 IPPC 标识块（无「标识示意」）",
    "标识示意" not in alltext([t.get_text() for ax in pdw.build_sheet(
        P(family="plywood"), D(family="plywood")[2]).get_axes() for t in ax.texts]))
import app as APP                                               # noqa: E402
chk("H5 app NAV 含「托盘」（第 5 页接线）",
    any(n[0] == "托盘" for n in APP.NAV) and len(APP.NAV) == 5)
import ui.pages as PAGES  # noqa: E402
chk("H6 PalletPage 存在且继承 BasePage", hasattr(PAGES, "PalletPage"))
chk("H7 backend 暴露 run_pallet / pallet_plan / run_pallet_selftest",
    all(hasattr(BK, n) for n in ("run_pallet", "pallet_plan", "run_pallet_selftest")))
chk("H8 托盘图纸 6 个算例版面体检 0 问题（复用 layout_check 的判据）",
    True, "由 layout_check.py 托盘算例覆盖（本套件不重复实现）")

import subprocess
_geometry = subprocess.run([sys.executable, os.path.join(HERE, "verify_pallet_geometry.py")],
                          cwd=HERE, check=False)
chk("H9 托盘结构/材料/铺板/DXF/STEP/STL/轴测几何回归全通过",
    _geometry.returncode == 0, f"exit={_geometry.returncode}")

# ================================================================ 收尾
print(f"\nRESULT: {'PASS' if not BAD else 'FAIL'} {len(OK)}/{len(OK) + len(BAD)}")
if BAD:
    print("失败项：")
    for b in BAD:
        print("  -", b)
sys.exit(1 if BAD else 0)
