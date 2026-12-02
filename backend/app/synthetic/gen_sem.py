from __future__ import annotations

import io
from typing import Any

import cv2
import numpy as np
from PIL import Image


def generate_sem_synthetic(mean_diameter_nm: float = 50.0) -> dict[str, Any]:
    """Generate a realistic synthetic SEM micrograph with non-overlapping bright nanoparticles and bottom scale bar."""
    rng = np.random.default_rng(404)
    w, h = 640, 520
    roi_h = 460
    scale_nm_per_px = 2.0  # 1 px = 2.0 nm -> 50 nm particle = 25 px diameter (radius 12.5 px)

    # Dark carbon substrate with subtle SEM speckle texture
    img = rng.normal(34.0, 6.0, size=(h, w)).clip(0, 255).astype(np.float32)

    target_n = 55
    placed: list[tuple[float, float, float]] = []
    diams_nm: list[float] = []

    mu_ln = np.log(mean_diameter_nm) - 0.5 * (0.16 ** 2)
    sig_ln = 0.16

    for _ in range(3000):
        if len(placed) >= target_n:
            break
        d_nm = float(np.clip(rng.lognormal(mu_ln, sig_ln), 24.0, 96.0))
        r_px = (d_nm / scale_nm_per_px) / 2.0
        cx = float(rng.uniform(r_px + 10, w - r_px - 10))
        cy = float(rng.uniform(r_px + 10, roi_h - r_px - 10))
        if all(np.hypot(cx - ox, cy - oy) > (r_px + orad + 4.5) for ox, oy, orad in placed):
            placed.append((cx, cy, r_px))
            diams_nm.append(d_nm)
            # Draw bright sphere-shaded nanoparticle
            yy, xx = np.ogrid[:h, :w]
            dist2 = (xx - cx) ** 2 + (yy - cy) ** 2
            inside = dist2 <= r_px ** 2
            shade = np.sqrt(np.maximum(1.0 - dist2 / max(r_px ** 2, 1.0), 0.0))
            img[inside] = np.clip(175.0 + 68.0 * shade[inside] + rng.normal(0.0, 5.0, size=int(np.sum(inside))), 0, 255)

    img_u8 = cv2.GaussianBlur(img.astype(np.uint8), (3, 3), 0.6)
    rgb = cv2.cvtColor(img_u8, cv2.COLOR_GRAY2RGB)

    # Draw standard bottom SEM info banner (excluded by exclude_bottom_pct=12)
    rgb[roi_h:, :, :] = 18
    bar_px = 100  # 100 px = 200 nm
    cv2.rectangle(rgb, (w - 140, roi_h + 26), (w - 140 + bar_px, roi_h + 33), (255, 255, 255), -1)
    cv2.putText(rgb, "200 nm  (100 px, 2.0 nm/px)", (20, roi_h + 34), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1, cv2.LINE_AA)

    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    true_mean = float(np.mean(diams_nm))

    return {
        "files": [{"filename": f"synthetic_sem_nanoparticles_{int(round(mean_diameter_nm))}nm.png", "content": buf.getvalue()}],
        "ground_truth": {
            "mean_diameter_nm": round(true_mean, 2),
            "n_particles": len(placed),
            "scale_nm_per_px": scale_nm_per_px,
        },
        "default_params": {
            "scale_nm_per_px": scale_nm_per_px,
            "scale_bar_nm": 200.0,
            "scale_bar_px": 100.0,
            "particle_polarity": "bright",
            "threshold_mode": "otsu",
            "blur_kernel": 3,
            "watershed_split": True,
            "watershed_min_dist_px": 6,
            "min_diam_px": 6.0,
            "max_diam_px": 200.0,
            "min_circularity": 0.45,
            "exclude_bottom_pct": 12.0,
            "dist_model": "lognormal",
        },
    }
