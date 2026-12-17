#!/usr/bin/env python3
"""Monta, para cada post da fila, o pacote que o Claude agenda no Buffer pelo conector.

Uso (da raiz do repositório):
  python publicacao/buffer.py                 todos os posts da fila
  python publicacao/buffer.py ID [ID...]      só esses
  python publicacao/buffer.py --aprovados     só os aprovados

Sai um JSON por post: tipo no Instagram (reel ou post), horário em UTC, legenda, links públicos
da mídia (raw.githubusercontent.com no commit atual, que precisa estar no GitHub) e o quadro da
capa dos Reels em milissegundos (a API do Buffer não aceita imagem de capa própria).
O Buffer baixa a mídia uma vez, na hora em que o post é criado.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from fila import Item, listar  # noqa: E402

REPO = "gavmen/ias-publicador"
TIPO_INSTAGRAM = {"reels": "reel", "carrossel": "post", "imagem": "post", "story": "story"}


def base_url() -> str:
    sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    return f"https://raw.githubusercontent.com/{REPO}/{sha}"


def pacote(it: Item, base: str, pasta_fila: str) -> dict:
    op = it.opcoes
    rel = os.path.relpath(it.pasta, os.getcwd()).replace(os.sep, "/")
    midia = []
    for nome in it.dados.get("midia", []):
        tipo = "video" if nome.lower().endswith((".mp4", ".mov")) else "image"
        midia.append({"tipo": tipo, "url": f"{base}/{rel}/{nome}"})
    quando = it.quando.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    p = {
        "id": it.id,
        "aprovado": bool(it.dados.get("aprovado")),
        "instagram": TIPO_INSTAGRAM[it.tipo],
        "quando_brasilia": it.quando.strftime("%d/%m %H:%M"),
        "dueAt": quando,
        "texto": it.legenda,
        "midia": midia,
    }
    if it.tipo == "reels":
        p["thumbnail_offset_ms"] = op.get("thumb_offset_ms")
        p["compartilhar_no_feed"] = op.get("share_to_feed", True)
        if op.get("teste"):
            p["trial_reel"] = op["teste"]
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--aprovados", action="store_true")
    ap.add_argument("--fila", default="fila")
    ap.add_argument("--base", help="endereço público da raiz do repositório (padrão: raw do commit atual)")
    a = ap.parse_args(argv)
    base = a.base or base_url()
    itens = [it for it in listar(a.fila) if (not a.ids or it.id in a.ids) and (not a.aprovados or it.dados.get("aprovado"))]
    print(json.dumps([pacote(it, base, a.fila) for it in itens], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
