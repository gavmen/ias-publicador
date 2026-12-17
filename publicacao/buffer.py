#!/usr/bin/env python3
"""Monta, para cada post da fila, o pacote que o Claude agenda no Buffer pelo conector.

Uso (da raiz do repositório):
  python publicacao/buffer.py                 todos os posts da fila
  python publicacao/buffer.py ID [ID...]      só esses
  python publicacao/buffer.py --aprovados     só os aprovados

Sai um JSON por post, já no formato do create_post do Buffer: dueAt com fuso de Brasília,
legenda, metadata.instagram (type reel/post, shouldShareToFeed, isAiGenerated e, no Trial Reel,
trialReelGraduationStrategy), links públicos da mídia (raw.githubusercontent.com no commit atual,
que precisa estar no GitHub) com o nome de arquivo para o upload_asset, e o quadro da capa dos
Reels em milissegundos (o Buffer não aceita imagem de capa própria).
Fluxo no conector: upload_asset(url, name) de cada mídia, esperar "ready" (list_assets), depois
create_post(channelId, schedulingType="automatic", mode="customScheduled", dueAt, text, assets,
metadata).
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
    """Um post da fila no formato do create_post do Buffer (conector ou API)."""
    op = it.opcoes
    rel = os.path.relpath(it.pasta, os.getcwd()).replace(os.sep, "/")
    midia = []
    for nome in it.dados.get("midia", []):
        tipo = "video" if nome.lower().endswith((".mp4", ".mov")) else "image"
        # "nome" vai no upload_asset: o Buffer lê o formato pela extensão
        midia.append({"tipo": tipo, "url": f"{base}/{rel}/{nome}", "nome": f"{it.id}-{nome}"})
    instagram = {
        "type": TIPO_INSTAGRAM[it.tipo],
        "shouldShareToFeed": bool(op.get("share_to_feed", True)),
        "isAiGenerated": bool(op.get("ia", False)),
    }
    if op.get("teste"):  # Trial Reel: "manual" (o dono libera para os seguidores) ou "automatic"
        instagram["trialReelGraduationStrategy"] = str(op["teste"]).lower()
    if op.get("colaboradores"):
        instagram["collaborators"] = list(op["colaboradores"])
    p = {
        "id": it.id,
        "aprovado": bool(it.dados.get("aprovado")),
        "quando_brasilia": it.quando.strftime("%d/%m %H:%M"),
        "dueAt": it.quando.isoformat(),  # ISO 8601 com fuso (-03:00), como o Buffer pede
        "texto": it.legenda,
        "midia": midia,
        "metadata": {"instagram": instagram},
    }
    if it.tipo == "reels" and op.get("thumb_offset_ms") is not None:
        p["thumbnail_offset_ms"] = int(op["thumb_offset_ms"])  # capa = quadro do vídeo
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
