#!/usr/bin/env python3
"""
integrate.py
============
Injecte les figures (issues de build_figures.py) dans les pages HTML du site.

Fonctionnement :
  - Lit assets/figures/manifest.json  →  {slug: [chemins PNG]}
  - Pour chaque slug, trouve la/les page(s) HTML correspondante(s)
  - Cherche le marqueur  <!-- figures:{slug} -->  dans le HTML
  - Injecte un bloc <div class="figures-block"> après le marqueur
  - Si un bloc existe déjà (run précédent), il est remplacé — idempotent

Marqueur à placer dans le HTML :
    <!-- figures:index-vision -->
    <!-- figures:produit-individuel -->
    etc.

Usage :
    pyenv activate landing-feelback
    python _sources/integrate.py [--dry-run]
"""

import argparse
import json
import os
import re
from pathlib import Path

# ── Config ───────────────────────────────────────────────────────────────────

REPO_ROOT     = Path(__file__).parent.parent
MANIFEST_PATH = REPO_ROOT / "assets" / "figures" / "manifest.json"

# Pages HTML à scanner (relative au REPO_ROOT)
HTML_FILES = [
    REPO_ROOT / "index.html",
    *REPO_ROOT.glob("pages/**/*.html"),
]

# Slug → chemin relatif depuis la page HTML qui le contient
# (les chemins dans le manifest sont relatifs à REPO_ROOT)

# ── Helpers ──────────────────────────────────────────────────────────────────

BLOCK_START = "<!-- figures-block:start -->"
BLOCK_END   = "<!-- figures-block:end -->"


def build_figures_block(slug: str, figures: list[str], html_path: Path) -> str:
    """
    Construit le bloc HTML à injecter.
    Les chemins d'image sont rendus relatifs à la page HTML hôte.
    """
    lines = [BLOCK_START]
    lines.append('<div class="figures-block" style="margin-top:2.5rem;display:flex;flex-direction:column;gap:1.5rem">')

    for fig_path_str in figures:
        fig_path = REPO_ROOT / fig_path_str
        # Chemin relatif depuis la page HTML vers l'image
        rel = os.path.relpath(fig_path, html_path.parent)
        lines.append(
            f'  <img src="{rel}" alt="{slug}" '
            f'style="width:100%;border-radius:12px;border:0.5px solid var(--color-border-tertiary)">'
        )

    lines.append("</div>")
    lines.append(BLOCK_END)
    return "\n".join(lines)


def inject_into_html(html_path: Path, slug: str, figures: list[str], dry_run: bool) -> bool:
    """
    Cherche le marqueur <!-- figures:{slug} --> dans html_path et injecte
    (ou remplace) le bloc de figures juste après.
    Retourne True si une modification a été faite.
    """
    content = html_path.read_text(encoding="utf-8")
    marker  = f"<!-- figures:{slug} -->"

    if marker not in content:
        return False

    # Supprimer un bloc existant entre BLOCK_START et BLOCK_END s'il suit le marqueur
    # Pattern : marqueur \n? bloc_existant
    existing_pattern = re.compile(
        re.escape(marker) + r"\s*" + re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END),
        re.DOTALL,
    )

    new_block = build_figures_block(slug, figures, html_path)
    replacement = f"{marker}\n{new_block}"

    if existing_pattern.search(content):
        new_content = existing_pattern.sub(replacement, content)
    else:
        new_content = content.replace(marker, replacement)

    if new_content == content:
        return False

    if not dry_run:
        html_path.write_text(new_content, encoding="utf-8")

    return True


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true",
                        help="Affiche ce qui serait fait sans modifier les fichiers")
    args = parser.parse_args()

    if not MANIFEST_PATH.exists():
        print(f"❌ Manifest introuvable : {MANIFEST_PATH}")
        print("   Lance d'abord : python _sources/build_figures.py")
        return

    manifest: dict = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    print(f"\n📋 Manifest : {len(manifest)} slug(s)")
    for slug, figs in manifest.items():
        print(f"   {slug} → {len(figs)} figure(s)")

    print(f"\n🔍 Scan de {len(list(HTML_FILES))} fichiers HTML…\n")

    total_injected = 0

    for slug, figures in manifest.items():
        matched = False
        for html_path in HTML_FILES:
            if not html_path.exists():
                continue
            modified = inject_into_html(html_path, slug, figures, dry_run=args.dry_run)
            if modified:
                rel_html = html_path.relative_to(REPO_ROOT)
                tag = "  [dry-run]" if args.dry_run else ""
                print(f"  ✅ {slug} → {rel_html}{tag}")
                total_injected += 1
                matched = True

        if not matched:
            print(f"  ⚠️  {slug} : aucun marqueur <!-- figures:{slug} --> trouvé dans les HTML")

    print(f"\n{'(dry-run) ' if args.dry_run else ''}{'✅' if total_injected else '⚠️ '} {total_injected} injection(s) effectuée(s).")

    if total_injected == 0 and not args.dry_run:
        print("\n💡 Pour utiliser integrate.py, ajoute dans ta page HTML :")
        print("       <!-- figures:{slug} -->")
        print("   ex: <!-- figures:index-vision -->")


if __name__ == "__main__":
    main()
