#!/usr/bin/env python3
"""Lê as métricas de cada post publicado (publicados/historico.jsonl) e grava metricas/metricas.csv.

  python publicacao/metricas.py [--dias 30]

Colunas pensadas para a fase de audiência: envios (shares) por alcance é o sinal nº 1 para conta nova
(Mosseri, nov/2026); depois retenção (taxa de pulo e tempo médio no Reels), seguidores ganhos e salvamentos.
Cada métrica que a API recusar para um tipo de post fica em branco, sem derrubar as outras.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from ig import ErroAPI, Instagram  # noqa: E402

METRICAS = {
    "reels": ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
              "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate", "reposts"],
    "carrossel": ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions", "follows",
                  "profile_visits", "reposts"],
    "imagem": ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions", "follows",
               "profile_visits", "reposts"],
    "story": ["views", "reach", "replies", "shares", "follows", "profile_visits", "total_interactions"],
}
COLUNAS = ["id", "tipo", "teste", "publicado_em", "permalink", "views", "reach", "shares", "envios_por_alcance",
           "saved", "likes", "comments", "follows", "profile_visits", "reels_skip_rate", "ig_reels_avg_watch_time",
           "ig_reels_video_view_total_time", "total_interactions", "reposts", "replies", "lido_em"]


def ler(ig: Instagram, media_id: str, metricas: list[str]) -> dict:
    try:
        return ig.insights(media_id, metricas)
    except ErroAPI as e:
        if e.transitorio:
            raise
    saida = {}  # alguma métrica não vale para este post: pergunta uma por uma
    for m in metricas:
        try:
            saida.update(ig.insights(media_id, [m]))
        except ErroAPI:
            pass
    return saida


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--publicados", default="publicados")
    ap.add_argument("--saida", default="metricas/metricas.csv")
    ap.add_argument("--dias", type=int, default=30, help="só posts publicados nos últimos N dias")
    a = ap.parse_args(argv)
    hist = os.path.join(a.publicados, "historico.jsonl")
    if not os.path.exists(hist):
        print("nada publicado ainda")
        return 0
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.dias)
    posts = [json.loads(linha) for linha in open(hist, encoding="utf-8") if linha.strip()]
    posts = [p for p in posts if p.get("media_id") not in (None, "desconhecido")
             and dt.datetime.fromisoformat(p["publicado_em"]) >= limite]
    antigas = {}
    if os.path.exists(a.saida):
        with open(a.saida, encoding="utf-8") as fh:
            antigas = {l["id"]: l for l in csv.DictReader(fh)}
    ig = Instagram()
    agora = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    for p in posts:
        v = ler(ig, p["media_id"], METRICAS.get(p["tipo"], METRICAS["imagem"]))
        linha = {"id": p["id"], "tipo": p["tipo"], "teste": p.get("teste") or "", "publicado_em": p["publicado_em"],
                 "permalink": p.get("permalink") or "", "lido_em": agora}
        linha.update({k: v.get(k, "") for k in COLUNAS if k in v})
        if v.get("reach"):
            linha["envios_por_alcance"] = f"{(v.get('shares') or 0) / v['reach']:.4f}"
        antigas[p["id"]] = linha
        print(f"{p['id']}: {v.get('views')} views, alcance {v.get('reach')}, envios {v.get('shares')}, "
              f"salvos {v.get('saved')}")
    os.makedirs(os.path.dirname(a.saida) or ".", exist_ok=True)
    with open(a.saida, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUNAS, extrasaction="ignore")
        w.writeheader()
        for linha in sorted(antigas.values(), key=lambda l: l.get("publicado_em", "")):
            w.writerow(linha)
    print(f"gravado {a.saida} ({len(antigas)} posts)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
