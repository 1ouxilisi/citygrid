# -*- coding: utf-8 -*-
"""drawlib —— 工程图纸双后端渲染库
同一份几何数据同时输出 DXF(CAD) 与 PDF。
坐标: 模型空间使用真实毫米(1:1)，文字高度/线宽统一用"图纸毫米"描述。
"""
import math
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import Polygon as MPoly
import ezdxf
from ezdxf.enums import TextEntityAlignment

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]
FONT_FAMILY = ["Noto Sans CJK SC", "Microsoft YaHei", "SimHei",
               "WenQuanYi Zen Hei", "PingFang SC", "DejaVu Sans"]
_FONT = None


def font_prop():
    """找一个能显示中文的字体：先按已知路径找，找不到再退回族名，都不行就 DejaVu。"""
    global _FONT
    if _FONT is None:
        for p in FONT_CANDIDATES:
            if not os.path.exists(p):
                continue
            try:
                fm.fontManager.addfont(p)
                _FONT = fm.FontProperties(fname=p)
                break
            except Exception:
                _FONT = None
        if _FONT is None:
            _FONT = fm.FontProperties(family=FONT_FAMILY)
    return _FONT


ACI = {1: "#d81e06", 2: "#c8a000", 3: "#00a03c", 4: "#00a8a8",
       5: "#1a3fd4", 6: "#b020c0", 7: "#000000", 8: "#7a7a7a",
       9: "#bdbdbd", 15: "#ffffff", 252: "#f0f0f0", 253: "#f5f5f5", 254: "#e9e9e9", 255: "#fcfcfc", 30: "#d81e06"}

DASH = {None: None, "dash": (7, 4), "dot": (1, 3), "center": (18, 4, 4, 4),
        "hid": (5, 3)}

ALIGN = {
    ("left", "base"): TextEntityAlignment.LEFT,
    ("center", "base"): TextEntityAlignment.BOTTOM_CENTER,
    ("right", "base"): TextEntityAlignment.RIGHT,
    ("left", "center"): TextEntityAlignment.MIDDLE_LEFT,
    ("center", "center"): TextEntityAlignment.MIDDLE_CENTER,
    ("right", "center"): TextEntityAlignment.MIDDLE_RIGHT,
    ("left", "top"): TextEntityAlignment.TOP_LEFT,
    ("center", "top"): TextEntityAlignment.TOP_CENTER,
    ("right", "top"): TextEntityAlignment.TOP_RIGHT,
}


class Sheet:
    def __init__(self, w, h, scale=1.0, name="", no="", margin=(25, 10, 10, 10)):
        self.W, self.H = w, h          # 图纸幅面 mm
        self.scale = scale             # 出图比例 1/100 表示图纸=模型*scale
        self.name, self.no = name, no
        self.m = margin                # 左 上 下 右
        self.model = []                # 模型空间图元
        self.paper = []                # 图纸空间图元(图框/标题栏/图例)
        self.border = self._border_rect()
        self.vp = self.border          # 视口范围(图纸mm)
        self._vc = None                # 视口中心(模型坐标)

    def set_view(self, cx, cy):
        self._vc = (cx, cy)
        return self

    # ---------- 基础 ----------
    def _border_rect(self):
        l, t, b, r = self.m
        return (l, b, self.W - l - r, self.H - t - b)

    def _push(self, d, paper):
        (self.paper if paper else self.model).append(d)

    def line(self, x1, y1, x2, y2, lw=0.25, color=7, dash=None,
             layer="0", paper=False):
        self._push(dict(t="line", o=(x1, y1, x2, y2), lw=lw, color=color,
                        dash=dash, layer=layer), paper)

    def rect(self, x, y, w, h, lw=0.25, color=7, dash=None, fill=None,
             layer="0", paper=False):
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        self.poly(pts, closed=True, lw=lw, color=color, dash=dash, fill=fill,
                  layer=layer, paper=paper)

    def poly(self, pts, closed=False, lw=0.25, color=7, dash=None, fill=None,
             layer="0", paper=False):
        self._push(dict(t="poly", o=list(pts), closed=closed, lw=lw, color=color,
                        dash=dash, fill=fill, layer=layer), paper)

    def circle(self, cx, cy, r, lw=0.25, color=7, fill=None, layer="0",
               paper=False):
        self._push(dict(t="circle", o=(cx, cy, r), lw=lw, color=color,
                        fill=fill, layer=layer), paper)

    def text(self, x, y, s, h=2.5, align="left", valign="base", rot=0,
             color=7, bold=False, layer="0", paper=False):
        self._push(dict(t="text", o=(x, y), s=str(s), h=h, align=align,
                        valign=valign, rot=rot, color=color, bold=bold,
                        layer=layer), paper)

    # ---------- 组合图元 ----------
    def dim_h(self, x1, x2, y, txt=None, h=2.2, ext=1.5, lw=0.18, color=7,
              layer="DIM", up=True, gap=0.6):
        """水平尺寸线, y 为尺寸线纵向位置; ext 为起止界线相对本体的引出长度参数"""
        self.line(x1, y, x2, y, lw=lw, color=color, layer=layer)
        for xx in (x1, x2):
            self.line(xx - 0.9, y - 0.9, xx + 0.9, y + 0.9, lw=lw,
                      color=color, layer=layer)
        t = txt if txt is not None else "%g" % abs(x2 - x1)
        self.text((x1 + x2) / 2, y + (gap if up else -gap), t, h=h,
                  align="center", valign="base" if up else "top",
                  color=color, layer=layer)

    def dim_v(self, y1, y2, x, txt=None, h=2.2, lw=0.18, color=7,
              layer="DIM", right=True, gap=0.6):
        self.line(x, y1, x, y2, lw=lw, color=color, layer=layer)
        for yy in (y1, y2):
            self.line(x - 0.9, yy - 0.9, x + 0.9, yy + 0.9, lw=lw,
                      color=color, layer=layer)
        t = txt if txt is not None else "%g" % abs(y2 - y1)
        self.text(x + (gap if right else -gap), (y1 + y2) / 2, t, h=h,
                  align="left" if right else "right", valign="center", rot=90,
                  color=color, layer=layer)

    def leader(self, pts, txt, h=2.2, lw=0.18, color=7, layer="TXT"):
        """带箭头的引线标注, pts 为折线点列, 文字置于末点"""
        self.poly(pts, closed=False, lw=lw, color=color, layer=layer)
        ex, ey = pts[0]
        dx, dy = pts[1][0] - ex, pts[1][1] - ey
        n = math.hypot(dx, dy) or 1
        ux, uy = dx / n, dy / n
        self.poly([(ex, ey), (ex + ux * 2.2 - uy * 0.7, ey + uy * 2.2 + ux * 0.7),
                   (ex + ux * 2.2 + uy * 0.7, ey + uy * 2.2 - ux * 0.7)],
                  closed=True, fill=color, lw=0, color=color, layer=layer)
        lx, ly = pts[-1]
        self.text(lx, ly, txt, h=h, align="left", valign="center", color=color,
                  layer=layer)

    # ---------- 图框/标题栏 ----------
    def add_frame(self, project="", subtitle="", designed="", drawn="",
                  checked="", date="", drawing_no="", scale_text="",
                  company="XX 建筑设计研究院  电气专业",
                  stage="施工图设计", rev_no="A", rev_date="", 
                  rev_desc="初次出图"):
        l, t, b, r = self.m
        W, H = self.W, self.H
        self.rect(0, 0, W, H, lw=0.5, layer="FRAME", paper=True)
        self.rect(l, b, W - l - r, H - t - b, lw=0.7, layer="FRAME", paper=True)
        # ---- 标题栏 180x(56+14) 含修订栏 ----
        tw, th = 180.0, 56.0
        rh = 14.0
        x0, y0 = W - r - tw, b
        self.rect(x0, y0, tw, th + rh, lw=0.7, layer="FRAME", paper=True)
        C = lambda *a, **k: self.text(*a, layer="FRAME", paper=True, **k)
        # 修订栏（表头 6 + 内容 11）
        hr = 6.0
        vr = rh - hr
        self.rect(x0, y0 + th, tw, rh, lw=0.25, layer="FRAME", paper=True)
        self.line(x0, y0 + th + vr, x0 + tw, y0 + th + vr, lw=0.2,
                  layer="FRAME", paper=True)
        cx1, cx2 = x0 + 16, x0 + 44
        for xx in (cx1, cx2):
            self.line(xx, y0 + th, xx, y0 + th + rh, lw=0.2, layer="FRAME",
                      paper=True)
        C(x0 + 8, y0 + th + vr + hr / 2, "版次", h=1.8, align="center",
          valign="center")
        C((cx1 + cx2) / 2, y0 + th + vr + hr / 2, "日   期", h=1.8,
          align="center", valign="center")
        C((cx2 + x0 + tw) / 2, y0 + th + vr + hr / 2, "修  订  内  容", h=1.8,
          align="center", valign="center")
        C(x0 + 8, y0 + th + vr / 2, rev_no, h=2.6, align="center",
          valign="center")
        C((cx1 + cx2) / 2, y0 + th + vr / 2, rev_date, h=2.0, align="center",
          valign="center")
        C((cx2 + x0 + tw) / 2, y0 + th + vr / 2, rev_desc, h=2.0,
          align="center", valign="center")

        def cell(x, y, w, h, label, value, hh=3.0):
            self.rect(x, y, w, h, lw=0.25, layer="FRAME", paper=True)
            C(x + 1.5, y + h / 2, label, h=2.2, valign="center")
            if value:
                C(x + w / 2 + 1, y + h / 2, value, h=hh, align="center",
                  valign="center")

        # 主区 (0..118) 四行 + 右区 (118..180)
        cell(x0 + 0, y0 + 44, 118, 12, "工程名称", project, 3.6)
        cell(x0 + 0, y0 + 33, 118, 11, "图纸名称", subtitle, 3.4)
        cell(x0 + 0, y0 + 22, 39, 11, "设  计", designed)
        cell(x0 + 39, y0 + 22, 39, 11, "制  图", drawn)
        cell(x0 + 78, y0 + 22, 40, 11, "校  核", checked)
        cell(x0 + 0, y0 + 11, 39, 11, "审  定", "")
        cell(x0 + 39, y0 + 11, 39, 11, "会  签", "")
        cell(x0 + 78, y0 + 11, 40, 11, "专业负责", "")
        cell(x0 + 0, y0 + 0, 39, 11, "专  业", "电  气")
        cell(x0 + 39, y0 + 0, 39, 11, "日  期", date, 2.6)
        cell(x0 + 78, y0 + 0, 40, 11, "比  例", scale_text, 2.8)
        cell(x0 + 118, y0 + 44, 62, 12, "图  号", drawing_no, 3.6)
        self.rect(x0 + 118, y0, 62, 44, lw=0.25, layer="FRAME", paper=True)
        C(x0 + 122, y0 + 34, company, h=2.6)
        C(x0 + 122, y0 + 25, "数据中心机房工程", h=2.6)
        C(x0 + 122, y0 + 16, "设计阶段：%s" % stage, h=2.3)
        C(x0 + 122, y0 + 8, "幅面：%s    版本：%s" % (
            "A0" if W > 1000 else "A1", rev_no), h=2.2)
        C(x0 + 122, y0 + 2.5, "CAD 出图：DXF R2010 / 矢量 PDF", h=1.9)

    def legend_box(self, x, y, w, items, title="图  例", h=2.4, row=9.0):
        n = len(items)
        hh = 12 + row * n
        self.rect(x, y, w, hh, lw=0.5, paper=True)
        self.line(x, y + hh - 8, x + w, y + hh - 8, lw=0.25, paper=True)
        self.text(x + w / 2, y + hh - 4, title, h=3.0, align="center",
                  valign="center", paper=True)
        for i, (kind, label) in enumerate(items):
            cy = y + hh - 8 - row * (i + 1) + row / 2 - 1
            if kind == "line":
                self.line(x + 4, cy, x + 20, cy, lw=0.5, paper=True)
            elif kind == "dash":
                self.line(x + 4, cy, x + 20, cy, lw=0.5, dash="dash", paper=True)
            elif kind == "dot":
                self.line(x + 4, cy, x + 20, cy, lw=0.5, dash="dot", paper=True)
            elif kind == "red":
                self.line(x + 4, cy, x + 20, cy, lw=0.7, color=1, paper=True)
            elif kind == "blue":
                self.line(x + 4, cy, x + 20, cy, lw=0.7, color=5, paper=True)
            elif kind == "green":
                self.line(x + 4, cy, x + 20, cy, lw=0.7, color=3, paper=True)
            elif kind == "rect":
                self.rect(x + 6, cy - 2.2, 12, 4.4, lw=0.35, paper=True)
            elif kind == "fill":
                self.rect(x + 6, cy - 2.2, 12, 4.4, lw=0.2, fill=9, paper=True)
            self.text(x + 23, cy, label, h=h, valign="center", paper=True)

    def north_arrow(self, cx, cy, r=9):
        self.circle(cx, cy, r, lw=0.35, paper=True)
        self.poly([(cx, cy + r * 0.85), (cx - r * 0.34, cy - r * 0.55),
                   (cx, cy - r * 0.18), (cx + r * 0.34, cy - r * 0.55)],
                  closed=True, lw=0.3, fill=7, paper=True)
        self.text(cx, cy + r + 3, "N", h=3.2, align="center", paper=True)

    # ---------- 渲染 ----------
    def _dxf_layer(self, doc, layer, color=7):
        if layer in doc.layers:
            return
        lay = doc.layers.add(layer, color=color)
        return lay

    def to_dxf(self, path):
        doc = ezdxf.new("R2010", setup=True)
        doc.units = ezdxf.units.MM
        doc.header["$INSUNITS"] = 4
        doc.header["$LTSCALE"] = 8
        if "TH" not in doc.styles:
            doc.styles.add("TH", font="simsun.ttc")
        msp = doc.modelspace()
        used = {p["layer"] for p in self.model} | {p["layer"] for p in self.paper}
        for lay in used:
            self._dxf_layer(doc, lay)
        self._emit(doc, msp, self.model, self.scale)
        lay_name = "图框-%s" % ("A0" if self.W > 1000 else "A1")
        layout = doc.layouts.new(lay_name)
        layout.page_setup(size=(self.W, self.H), margins=(0, 0, 0, 0),
                          units="mm", offset=(0, 0), scale=1)
        self._emit(doc, layout, self.paper, 1.0)
        # 视口
        x0, y0, w, h = self.vp
        cx, cy = x0 + w / 2, y0 + h / 2
        if self._vc:
            wcx, wcy = self._vc
        else:
            wcx, wcy = cx / self.scale, cy / self.scale
        layout.add_viewport(center=(cx, cy), size=(w, h),
                            view_center_point=(wcx, wcy),
                            view_height=h / self.scale)
        doc.saveas(path)
        return path

    def _emit(self, doc, target, prims, text_div=1.0):
        """text_div: 图纸mm -> 该空间长度单位的除数(模型空间为出图比例)"""
        for p in prims:
            t = p["t"]
            k = 1.0
            lw = int(round(p.get("lw", 0.25) * 100))
            att = dict(layer=p["layer"], color=p.get("color", 7),
                       lineweight=lw)
            if p.get("dash"):
                att["linetype"] = {"dash": "DASHED", "dot": "DOT",
                                   "center": "CENTER", "hid": "DASHED"}[p["dash"]]
            if t == "line":
                x1, y1, x2, y2 = p["o"]
                target.add_line((x1 * k, y1 * k), (x2 * k, y2 * k), dxfattribs=att)
            elif t == "poly":
                pts = [(x * k, y * k) for x, y in p["o"]]
                if p.get("fill") is not None:
                    if len(pts) >= 3:
                        h = target.add_hatch(color={15: 255}.get(p["fill"], p["fill"]), dxfattribs=dict(layer=p["layer"]))
                        h.paths.add_polyline_path(pts, is_closed=True)
                target.add_lwpolyline(pts, close=p.get("closed", False),
                                      dxfattribs=att)
            elif t == "circle":
                cx, cy, r = p["o"]
                target.add_circle((cx * k, cy * k), r * k, dxfattribs=att)
            elif t == "text":
                x, y = p["o"]
                th = p["h"] / text_div          # 图纸mm -> 模型单位
                t_ = target.add_text(
                    p["s"],
                    dxfattribs=dict(layer=p["layer"], color=p.get("color", 7),
                                    height=th, rotation=p.get("rot", 0),
                                    style="TH"))
                al = ALIGN[(p["align"], p["valign"])]
                t_.set_placement((x * k, y * k), align=al)
                if p.get("bold"):
                    t_.dxf.width = 1.0

    def to_pdf(self, path, dpi=200):
        fig = plt.figure(figsize=(self.W / 25.4, self.H / 25.4), dpi=dpi)
        fig.patch.set_facecolor("white")
        # 模型层(视口)
        x0, y0, w, h = self.vp
        axm = fig.add_axes([x0 / self.W, y0 / self.H, w / self.W, h / self.H])
        if self._vc:
            wcx, wcy = self._vc
        else:
            wcx, wcy = (x0 + w / 2) / self.scale, (y0 + h / 2) / self.scale
        half_w, half_h = w / 2 / self.scale, h / 2 / self.scale
        axm.set_xlim(wcx - half_w, wcx + half_w)
        axm.set_ylim(wcy - half_h, wcy + half_h)
        axm.set_aspect("equal")
        axm.axis("off")
        axm.patch.set_alpha(0)
        self._mpl(fig, axm, self.model, 1.0)
        # 图纸层置于最上层
        axp = fig.add_axes([0, 0, 1, 1])
        axp.set_xlim(0, self.W)
        axp.set_ylim(0, self.H)
        axp.set_aspect("equal")
        axp.axis("off")
        axp.patch.set_alpha(0)
        self._mpl(fig, axp, self.paper, 1.0)
        fig.savefig(path, format="pdf", facecolor="white")
        plt.close(fig)
        # 同一份几何数据顺带出一份 DXF（CAD 交付用）；CITYGRID_NO_DXF=1 可关掉
        if str(path).lower().endswith(".pdf") and os.environ.get("CITYGRID_NO_DXF") != "1":
            self.to_dxf(str(path)[:-4] + ".dxf")
        return path

    def to_png(self, path, dpi=110):
        fig = plt.figure(figsize=(self.W / 25.4, self.H / 25.4), dpi=dpi)
        fig.patch.set_facecolor("white")
        axp = fig.add_axes([0, 0, 1, 1])
        axp.set_xlim(0, self.W); axp.set_ylim(0, self.H)
        axp.set_aspect("equal"); axp.axis("off")
        axp.patch.set_alpha(0)
        x0, y0, w, h = self.vp
        axm = fig.add_axes([x0 / self.W, y0 / self.H, w / self.W, h / self.H])
        if self._vc:
            wcx, wcy = self._vc
        else:
            wcx, wcy = (x0 + w / 2) / self.scale, (y0 + h / 2) / self.scale
        half_w, half_h = w / 2 / self.scale, h / 2 / self.scale
        axm.set_xlim(wcx - half_w, wcx + half_w)
        axm.set_ylim(wcy - half_h, wcy + half_h)
        axm.set_aspect("equal"); axm.axis("off")
        axm.patch.set_alpha(0)
        self._mpl(fig, axm, self.model, 1.0)
        self._mpl(fig, axp, self.paper, 1.0)
        fig.savefig(path, dpi=dpi, facecolor="white")
        plt.close(fig)
        return path

    def _mpl(self, fig, ax, prims, k, clip=False):
        fp = font_prop()
        for p in prims:
            t = p["t"]
            col = ACI.get(p.get("color", 7), "#000")
            lw = max(0.05, p.get("lw", 0.25) * 2.8346)
            if t == "line":
                x1, y1, x2, y2 = [v * k for v in p["o"]]
                ln, = ax.plot([x1, x2], [y1, y2], color=col, lw=lw,
                              solid_capstyle="round", zorder=3)
                if p.get("dash"):
                    ln.set_dashes([d * 0.35 for d in DASH[p["dash"]]])
            elif t == "poly":
                pts = [(x * k, y * k) for x, y in p["o"]]
                if p.get("fill") is not None:
                    ax.add_patch(MPoly(pts, closed=True,
                                       fc=ACI.get(p["fill"], "#999"),
                                       ec="none", zorder=2))
                if p.get("lw", 0) > 0:
                    xs = [q[0] for q in pts] + ([pts[0][0]] if p.get("closed") else [])
                    ys = [q[1] for q in pts] + ([pts[0][1]] if p.get("closed") else [])
                    ln, = ax.plot(xs, ys, color=col, lw=lw, zorder=3)
                    if p.get("dash"):
                        ln.set_dashes([d * 0.35 for d in DASH[p["dash"]]])
            elif t == "circle":
                cx, cy, r = [v * k for v in p["o"]]
                ax.add_patch(plt.Circle((cx, cy), r, fill=(p.get("fill") is not None),
                                        fc=ACI.get(p.get("fill"), "none"),
                                        ec=col, lw=lw, zorder=3))
            elif t == "text":
                x, y = p["o"][0] * k, p["o"][1] * k
                fs = p["h"] * 2.8346          # 图纸mm -> pt, 与模型比例无关
                ax.text(x, y, p["s"], fontsize=fs, color=col,
                        ha={"left": "left", "center": "center",
                            "right": "right"}[p["align"]],
                        va={"base": "baseline", "center": "center",
                            "top": "top"}[p["valign"]],
                        rotation=p.get("rot", 0), rotation_mode="anchor",
                        fontproperties=fp, zorder=4,
                        fontweight="bold" if p.get("bold") else "normal")
