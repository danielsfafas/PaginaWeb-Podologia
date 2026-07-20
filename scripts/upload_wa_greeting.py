#!/usr/bin/env python3
"""
Genera/subida de imagen de saludo WhatsApp y actualiza settings en el backend Podología.

Uso:
  python scripts/upload_wa_greeting.py --image path/to.png
  PODO_API_BASE=http://52.15.58.248:8000 PODO_ADMIN_LOGIN=admin@podoclinicam.com PODO_ADMIN_PASSWORD=... python scripts/upload_wa_greeting.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import httpx

DEFAULT_GREETING_TEXT = "Buen día PodoclinicAM"
DEFAULT_IMAGE = (
    Path(__file__).resolve().parents[3]
    / ".cursor"
    / "projects"
    / "c-Shared"
    / "assets"
    / "wa_tree_greeting_podoclinicam.png"
)
# Ruta alternativa si se ejecuta desde repo Shared
ALT_IMAGE = Path(__file__).resolve().parents[1].parent.parent.parent / "assets" / "wa_tree_greeting_podoclinicam.png"


def _resolve_image(path: str | None) -> Path:
    if path:
        p = Path(path)
        if not p.is_file():
            raise SystemExit(f"No existe la imagen: {p}")
        return p
    for cand in (
        Path(os.environ.get("WA_GREETING_IMAGE", "")),
        DEFAULT_IMAGE,
        Path(r"c:\Shared\.cursor\projects\c-Shared\assets\wa_tree_greeting_podoclinicam.png"),
        ALT_IMAGE,
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
    raise SystemExit("Indica --image o define WA_GREETING_IMAGE")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", help="PNG/JPG del saludo (logo PodoclinicAM)")
    parser.add_argument("--greeting-text", default=os.environ.get("WA_GREETING_TEXT", DEFAULT_GREETING_TEXT))
    parser.add_argument("--api-base", default=os.environ.get("PODO_API_BASE", "http://52.15.58.248:8000"))
    parser.add_argument("--login", default=os.environ.get("PODO_ADMIN_LOGIN", "admin@podoclinicam.com"))
    parser.add_argument("--password", default=os.environ.get("PODO_ADMIN_PASSWORD", "PodoAdmin2024!"))
    args = parser.parse_args()

    base = args.api_base.rstrip("/")
    api = f"{base}/api"
    image_path = _resolve_image(args.image)

    with httpx.Client(timeout=60.0) as client:
        login_r = client.post(
            f"{api}/auth/login",
            json={"login": args.login, "password": args.password},
        )
        if login_r.status_code >= 400:
            print("Login falló:", login_r.status_code, login_r.text[:300], file=sys.stderr)
            sys.exit(1)
        token = login_r.json().get("token")
        if not token:
            print("Login sin token", file=sys.stderr)
            sys.exit(1)
        headers = {"Authorization": f"Bearer {token}"}

        settings_r = client.get(f"{api}/admin/settings", headers=headers)
        settings_r.raise_for_status()
        settings = settings_r.json()

        with image_path.open("rb") as f:
            files = {"file": (image_path.name, f, "image/png")}
            up_r = client.post(
                f"{api}/admin/whatsapp-tree-greeting-image",
                headers=headers,
                files=files,
            )
        if up_r.status_code >= 400:
            print("Subida falló:", up_r.status_code, up_r.text[:400], file=sys.stderr)
            sys.exit(1)
        image_url = up_r.json().get("image_url")
        if not image_url:
            print("Respuesta sin image_url:", up_r.json(), file=sys.stderr)
            sys.exit(1)

        settings["wa_tree_greeting_image_url"] = image_url
        settings["wa_tree_greeting_text"] = args.greeting_text.strip()

        put_r = client.put(f"{api}/admin/settings", headers=headers, json=settings)
        if put_r.status_code >= 400:
            print("Guardar settings falló:", put_r.status_code, put_r.text[:400], file=sys.stderr)
            sys.exit(1)

        pub_img = client.get(f"{api}/public/wa-tree-greeting-image-url")
        pub_txt = client.get(f"{api}/public/wa-tree-greeting-text")

    print("OK imagen subida:", image_url)
    print("OK saludo texto:", args.greeting_text)
    if pub_img.status_code == 200:
        print("Público image_url:", pub_img.json())
    if pub_txt.status_code == 200:
        print("Público greeting_text:", pub_txt.json())


if __name__ == "__main__":
    main()
