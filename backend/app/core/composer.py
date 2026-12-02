from __future__ import annotations

import base64
import io
import math
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import gridspec
from PIL import Image

from app.core.exporter import STYLE_CONFIGS, _style_axes
from app.schemas.models import JournalStyle, ModuleProcessResponse


def _render_single_panel(
    ax: plt.Axes,
    resp: ModuleProcessResponse,
    *,
    cfg: dict[str, Any],
    journal_style: JournalStyle,
    panel_label: str,
    view: str = "auto",
) -> None:
    """Render one ModuleProcessResponse cleanly onto an existing Matplotlib Axes (pure white background)."""
    colors = cfg["colors"]
    use_image = (
        resp.annotated_image_base64 is not None
        and (view == "image" or (view == "auto" and resp.plot_mode == "image"))
    )

    if use_image and resp.annotated_image_base64:
        raw_img = base64.b64decode(resp.annotated_image_base64)
        im = Image.open(io.BytesIO(raw_img)).convert("RGB")
        ax.imshow(im)
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True)
            sp.set_linewidth(cfg["spine_lw"])
            sp.set_color("#000000")
    else:
        _style_axes(ax, cfg)
        ax2 = ax.twinx() if resp.plot_mode == "dual_y" and resp.y2_label else None
        if ax2 is not None:
            _style_axes(ax2, cfg)

        proc_idx = 0
        for s in resp.series:
            ls_map = {"solid": "-", "dashed": "--", "dotted": ":"}
            ls = ls_map.get(s.line_style, "-")
            if s.kind == "raw":
                color = "#64748B" if not s.show_markers else colors[0]
                alpha = 0.55 if not s.show_markers else 0.85
                if s.show_markers:
                    ax.plot(
                        s.x, s.y, linestyle="none", marker="o", markersize=3.5,
                        markerfacecolor="none", markeredgecolor=color, alpha=alpha, label=s.name,
                    )
                else:
                    ax.plot(s.x, s.y, color=color, lw=cfg["lw"] * 0.8, alpha=alpha, label=s.name)
            elif s.kind == "baseline":
                ax.plot(s.x, s.y, color="#94A3B8", lw=0.95, linestyle="--", label=s.name)
            elif s.kind == "fit":
                ax.plot(
                    s.x, s.y,
                    color="#DC2626" if journal_style != "chinese_core" else "#000000",
                    lw=cfg["lw"] * 1.05, linestyle=ls, label=s.name,
                )
            elif s.kind == "component":
                c = colors[(proc_idx + 1) % len(colors)]
                ax.plot(s.x, s.y, color=c, lw=0.9, linestyle="--", alpha=0.82, label=s.name)
                proc_idx += 1
            else:
                target_ax = ax2 if (ax2 is not None and s.yaxis == "y2") else ax
                c = colors[proc_idx % len(colors)]
                if journal_style == "chinese_core" and ls == "-":
                    ls = cfg["line_styles"][proc_idx % len(cfg["line_styles"])]
                if s.y_err and len(s.y_err) == len(s.y):
                    target_ax.errorbar(
                        s.x, s.y, yerr=s.y_err, color=c, lw=cfg["lw"], linestyle=ls,
                        marker="o", markersize=4.0, capsize=3.0, elinewidth=1.0, label=s.name,
                    )
                else:
                    target_ax.plot(
                        s.x, s.y, color=c, lw=cfg["lw"], linestyle=ls,
                        marker="o" if s.show_markers else None,
                        markersize=3.2 if s.show_markers else 0, label=s.name,
                    )
                proc_idx += 1

        # Compact annotations (up to 6 per subpanel to stay legible in multi-panel layouts)
        for ann in resp.annotations[:6]:
            ax.annotate(
                ann.text,
                xy=(ann.x, ann.y),
                xytext=(ann.ax_offset[0] * 0.75, ann.ax_offset[1] * 0.75),
                textcoords="offset points",
                fontsize=7.0,
                ha="center",
                va="bottom",
                bbox=dict(boxstyle="round,pad=0.16", fc="#FFFFFF", ec="#CBD5E1", lw=0.5, alpha=0.9),
                arrowprops=dict(arrowstyle="-", lw=0.55, color="#64748B"),
            )

        ax.set_xlabel(resp.x_label, fontsize=9.0)
        ax.set_ylabel(resp.y_label, fontsize=9.0)
        if ax2 is not None and resp.y2_label:
            ax2.set_ylabel(resp.y2_label, fontsize=8.5, color=colors[1])
        if resp.invert_x:
            ax.invert_xaxis()
        if resp.equal_aspect:
            ax.set_aspect("equal", adjustable="datalim")
        if resp.annotations:
            y0, y1 = ax.get_ylim()
            ax.set_ylim(y0, y1 + 0.14 * max(y1 - y0, 1e-6))

        handles, labels = ax.get_legend_handles_labels()
        if ax2 is not None:
            h2, l2 = ax2.get_legend_handles_labels()
            handles += h2
            labels += l2
        if handles:
            ax.legend(handles, labels, frameon=False, fontsize=7.0, loc="best")

    # Crisp bold panel letter label (a), (b), (c)... at top-left outside axis frame (clear of 3-4 digit ticks)
    ax.text(
        -0.16 if not use_image else 0.02,
        1.09 if not use_image else 0.96,
        panel_label,
        transform=ax.transAxes,
        fontsize=11.5,
        fontweight="bold",
        color="#000000" if not use_image else "#FFFFFF",
        va="top",
        ha="left",
        bbox=(dict(boxstyle="round,pad=0.18", fc="#0F172A", ec="none", alpha=0.75) if use_image else None),
    )


def compose_multi_panel_figure(
    panels: list[dict[str, Any]],
    *,
    layout: str = "auto",
    journal_style: JournalStyle = "nature",
    fmt: str = "png",
    dpi: int = 300,
) -> bytes:
    """Compose 2..6 characterization panels into a unified pure-white Figure 1(a)(b)(c) publication graphic."""
    n = len(panels)
    if n < 1:
        raise ValueError("多表征拼图至少需要 1 个子图面板。")
    if n > 6:
        panels = panels[:6]
        n = 6

    layout_map = {
        "1x2": (1, 2),
        "1x3": (1, 3),
        "2x1": (2, 1),
        "2x2": (2, 2),
        "2x3": (2, 3),
    }
    if layout in layout_map:
        nrows, ncols = layout_map[layout]
    else:
        if n == 1:
            nrows, ncols = 1, 1
        elif n == 2:
            nrows, ncols = 1, 2
        elif n == 3:
            nrows, ncols = 1, 3
        elif n == 4:
            nrows, ncols = 2, 2
        else:
            nrows, ncols = 2, 3

    cfg = STYLE_CONFIGS[journal_style]
    plt.rcParams.update({
        "font.sans-serif": cfg["font_family"],
        "axes.unicode_minus": False,
        "font.size": 9.0,
        "figure.facecolor": "#FFFFFF",
        "axes.facecolor": "#FFFFFF",
        "savefig.facecolor": "#FFFFFF",
    })

    fig_w = 4.6 * ncols
    fig_h = 3.8 * nrows
    fig = plt.figure(figsize=(fig_w, fig_h), facecolor="#FFFFFF")
    gs = gridspec.GridSpec(nrows, ncols, wspace=0.40, hspace=0.38)

    for idx, item in enumerate(panels):
        if idx >= nrows * ncols:
            break
        r_i, c_i = divmod(idx, ncols)
        ax = fig.add_subplot(gs[r_i, c_i])
        resp = item["result"]
        if isinstance(resp, dict):
            resp = ModuleProcessResponse.model_validate(resp)
        p_label = item.get("label") or f"({chr(ord('a') + idx)})"
        view = str(item.get("view") or "auto")
        _render_single_panel(ax, resp, cfg=cfg, journal_style=journal_style, panel_label=p_label, view=view)

    buf = io.BytesIO()
    fmt_low = fmt.lower()
    if fmt_low not in {"png", "svg", "pdf"}:
        fmt_low = "png"
    fig.savefig(
        buf,
        format=fmt_low,
        dpi=max(120, min(int(dpi), 600)),
        facecolor="#FFFFFF",
        edgecolor="#FFFFFF",
        bbox_inches="tight",
        pad_inches=0.18,
    )
    plt.close(fig)
    return buf.getvalue()
