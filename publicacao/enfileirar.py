#!/usr/bin/env python3
"""Põe uma peça pronta na fila de publicação (fila/<data>-<hora>-<slug>/), já no padrão da Meta.

Exemplos (rodar da raiz do repositório):
  python publicacao/enfileirar.py reels --quando "2026-12-17 19:00" --slug mesma-ia \\
      --video saida/peca.mp4 --capa saida/capa.jpg --legenda legenda.txt --audio "IA Sem Limites · Mesma IA"
  python publicacao/enfileirar.py reels ... --teste SS_PERFORMANCE        (Trial Reel: só para quem não segue)
  python publicacao/enfileirar.py carrossel --quando "2026-12-18 12:00" --slug pedido-4-niveis \\
      --imagens slides/01.jpg slides/02.jpg ... --legenda legenda.txt

O vídeo é recodificado se fugir da especificação (áudio > 128 kbps, arquivo > 95 MB, moov no fim...).
As imagens viram JPEG sRGB 1080x1350. O post entra com "aprovado": false: só publica depois do ok.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from fila import Item  # noqa: E402
from midia import dimensoes_jpeg, preparar_imagem, preparar_video, problemas_imagem, problemas_video  # noqa: E402

FUSO_BR = dt.timezone(dt.timedelta(hours=-3))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tipo", choices=["reels", "carrossel", "imagem", "story"])
    ap.add_argument("--quando", required=True, help='horário de Brasília, "AAAA-MM-DD HH:MM"')
    ap.add_argument("--slug", required=True, help="nome curto, ex.: mesma-ia")
    ap.add_argument("--legenda", help="arquivo .txt com a legenda do post")
    ap.add_argument("--video")
    ap.add_argument("--capa")
    ap.add_argument("--imagens", nargs="*", default=[])
    ap.add_argument("--audio", help="nome do áudio original do Reels")
    ap.add_argument("--teste", choices=["MANUAL", "SS_PERFORMANCE"], help="publica como Trial Reel")
    ap.add_argument("--sem-feed", action="store_true", help="Reels só na aba Reels (fora da grade)")
    ap.add_argument("--ia", action="store_true", help="liga o rótulo de IA (imagem ou voz realista)")
    ap.add_argument("--colab", nargs="*", default=[], help="até 3 @ convidados para collab")
    ap.add_argument("--notas", default="")
    ap.add_argument("--fila", default="fila")
    a = ap.parse_args(argv)

    quando = dt.datetime.strptime(a.quando, "%Y-%m-%d %H:%M").replace(tzinfo=FUSO_BR)
    slug = re.sub(r"[^a-z0-9-]+", "-", a.slug.lower()).strip("-")
    ident = f"{quando:%Y-%m-%d-%H%M}-{slug}"
    pasta = os.path.join(a.fila, ident)
    if os.path.exists(pasta):
        raise SystemExit(f"já existe {pasta}")
    os.makedirs(pasta)
    midia: list[str] = []
    try:
        if a.tipo in ("reels", "story") and a.video:
            destino = os.path.join(pasta, "video.mp4")
            prob = problemas_video(a.video, a.tipo)
            if prob or not a.video.lower().endswith(".mp4"):
                print("recodificando o vídeo: " + ("; ".join(prob) or "formato"))
                p = preparar_video(a.video, destino)
                print(f"  ok: {os.path.getsize(destino) / 2**20:.0f} MB, {p['vbitrate'] / 1e6:.1f} Mbps, "
                      f"áudio {p['abitrate'] // 1000} kbps")
            else:
                shutil.copyfile(a.video, destino)
            midia.append("video.mp4")
        for i, img in enumerate(a.imagens, 1):
            nome = f"{i:02d}.jpg"
            destino = os.path.join(pasta, nome)
            if img.lower().endswith((".jpg", ".jpeg")) and not problemas_imagem(img, a.tipo) \
                    and dimensoes_jpeg(img) in ((1080, 1350), (1080, 1080), (1080, 1920)):
                shutil.copyfile(img, destino)
            else:
                prop = (9, 16) if a.tipo == "story" else (4, 5)
                preparar_imagem(img, destino, proporcao=prop)
            midia.append(nome)
        dados = {"id": ident, "tipo": a.tipo, "quando": quando.isoformat(), "aprovado": False, "midia": midia,
                 "opcoes": {}}
        if a.capa:
            if dimensoes_jpeg(a.capa) and not problemas_imagem(a.capa, "capa"):
                shutil.copyfile(a.capa, os.path.join(pasta, "capa.jpg"))
            else:
                preparar_imagem(a.capa, os.path.join(pasta, "capa.jpg"), proporcao=(9, 16))
            dados["capa"] = "capa.jpg"
        if a.legenda:
            shutil.copyfile(a.legenda, os.path.join(pasta, "legenda.txt"))
            dados["legenda_arquivo"] = "legenda.txt"
        op = dados["opcoes"]
        if a.tipo == "reels":
            op["share_to_feed"] = not a.sem_feed
            op["audio_name"] = a.audio
            op["teste"] = a.teste
        op["ia"] = a.ia
        op["colaboradores"] = a.colab
        if a.notas:
            dados["notas"] = a.notas
        with open(os.path.join(pasta, "post.json"), "w", encoding="utf-8") as fh:
            json.dump(dados, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    except Exception:
        shutil.rmtree(pasta, ignore_errors=True)
        raise
    it = Item(pasta)
    prob = it.problemas()
    for av in it.avisos():
        print(f"aviso: {av}")
    if prob:
        print("PROBLEMAS (corrija antes de aprovar):\n  " + "\n  ".join(prob))
        return 1
    print(f"na fila: {pasta} (aguardando aprovação; horário {quando:%d/%m %H:%M} de Brasília)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
