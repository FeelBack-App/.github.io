#!/usr/bin/env python3
"""
build_figures.py
================
Pipeline : PPTX → PNG → assets/figures/{slug}/

Logique de mapping :
  - Une slide AVEC liens = slide "header" : elle fixe le contexte URL pour les
    slides suivantes. Elle n'est pas exportée.
  - Une slide SANS liens (et non vide) = schéma à exporter, hérite du dernier
    contexte URL.
  - Une slide vide = ignorée.

Usage :
    pyenv activate landing-feelback
    python _sources/build_figures.py
"""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from pptx import Presentation

# ── Config ───────────────────────────────────────────────────────────────────

REPO_ROOT   = Path(__file__).parent.parent
PPTX_DEFAULT = REPO_ROOT / "_sources" / "to-export-by-pages.pptx"
OUT_DIR      = REPO_ROOT / "assets" / "figures"
MANIFEST_PATH = OUT_DIR / "manifest.json"

# ── Helpers ──────────────────────────────────────────────────────────────────

def url_to_slug(url: str) -> str:
    parsed = urlparse(url)
    path   = parsed.path.rstrip("/")
    basename = os.path.basename(path)
    stem   = os.path.splitext(basename)[0]
    if stem in ("", "index"):
        fragment = parsed.fragment
        stem = f"index-{fragment}" if fragment else "index"
    return stem


def get_slide_links(slide) -> list:
    """Collecte tous les hyperliens présents sur une slide."""
    links = []
    for shape in slide.shapes:
        try:
            addr = shape.click_action.hyperlink.address
            if addr:
                links.append(addr)
        except Exception:
            pass
        if hasattr(shape, "text_frame"):
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    try:
                        addr = run.hyperlink.address
                        if addr:
                            links.append(addr)
                    except Exception:
                        pass
    return list(dict.fromkeys(links))


def pick_context_url(links: list) -> str | None:
    """
    Depuis les liens d'un header, retourne l'URL cible la plus spécifique.
    Préfère les liens vers des sous-pages (.html sans #fragment) aux ancres
    d'index. Prend le premier lien spécifique trouvé.
    """
    sub_pages = [u for u in links if ".html" in u and "#" not in u]
    if sub_pages:
        return sub_pages[0]
    # fallback : ancre index
    return links[0] if links else None


def has_content(slide) -> bool:
    """Renvoie True si la slide a du contenu visible (texte ou image)."""
    for shape in slide.shapes:
        if hasattr(shape, "text") and shape.text.strip():
            return True
        if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
            return True
    return False


def export_all_slides_png(pptx_path: Path, tmp: Path) -> list:
    """Export PPTX → PDF → PNG par slide via LibreOffice + pdftoppm."""
    print("  [LibreOffice] PDF export…")
    subprocess.run(
        ["libreoffice", "--headless", "--convert-to", "pdf",
         "--outdir", str(tmp), str(pptx_path)],
        check=True, capture_output=True,
    )
    pdfs = list(tmp.glob("*.pdf"))
    if not pdfs:
        raise RuntimeError("Export PDF échoué.")

    print("  [pdftoppm] PNG par slide…")
    subprocess.run(
        ["pdftoppm", "-r", "200", "-png", str(pdfs[0]), str(tmp / "slide")],
        check=True,
    )
    pngs = sorted(tmp.glob("slide-*.png"))
    print(f"  → {len(pngs)} PNGs générés.")
    return pngs


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pptx", default=str(PPTX_DEFAULT))
    args = parser.parse_args()

    pptx_path = Path(args.pptx)
    print(f"\n📂 PPTX : {pptx_path}")
    print(f"📁 Output : {OUT_DIR}\n")

    prs    = Presentation(pptx_path)
    slides = list(prs.slides)

    # 1. Mapper slides → URL par propagation du contexte
    slide_map   = []
    current_url = None

    for i, slide in enumerate(slides):
        links = get_slide_links(slide)

        if links:
            # Slide header → met à jour le contexte, pas exportée
            current_url = pick_context_url(links)
            slug   = url_to_slug(current_url) if current_url else None
            status = "⏭  header"
            slide_map.append({
                "idx": i + 1, "url": current_url, "slug": slug,
                "export": False, "status": status,
            })
        elif not has_content(slide):
            # Slide vide → ignorée
            slide_map.append({
                "idx": i + 1, "url": None, "slug": None,
                "export": False, "status": "🔲 vide",
            })
        else:
            # Slide contenu → hérite du contexte courant
            slug   = url_to_slug(current_url) if current_url else None
            status = f"✅ → {slug}" if slug else "⚠️  pas de contexte"
            slide_map.append({
                "idx": i + 1, "url": current_url, "slug": slug,
                "export": bool(slug), "status": status,
            })

    for s in slide_map:
        print(f"  Slide {s['idx']:2d}  [{s['status']}]")

    to_export = [s for s in slide_map if s["export"]]
    print(f"\n→ {len(to_export)} slides à exporter (sur {len(slides)} total)\n")

    if not to_export:
        print("Rien à exporter.")
        return

    # 2. Export PNG
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp      = Path(tmpdir)
        all_pngs = export_all_slides_png(pptx_path, tmp)

        if len(all_pngs) != len(slides):
            print(f"⚠️  {len(all_pngs)} PNGs pour {len(slides)} slides — décalage possible.")

        # 3. Ranger dans assets/figures/{slug}/
        manifest      = {}
        slug_counters = {}

        for entry in to_export:
            idx  = entry["idx"]
            slug = entry["slug"]
            if idx > len(all_pngs):
                print(f"  ⚠️  Slide {idx} : PNG manquant, skipped.")
                continue

            png_src  = all_pngs[idx - 1]
            dest_dir = OUT_DIR / slug
            dest_dir.mkdir(parents=True, exist_ok=True)

            n = slug_counters.get(slug, 0) + 1
            slug_counters[slug] = n
            dest_name = f"fig-{n:02d}.png"
            dest_path = dest_dir / dest_name
            shutil.copy(png_src, dest_path)

            rel = str(dest_path.relative_to(REPO_ROOT))
            manifest.setdefault(slug, []).append(rel)
            print(f"  Slide {idx:2d} → {rel}")

    # 4. Manifest JSON
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"\n✅ Manifest : {MANIFEST_PATH}")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
