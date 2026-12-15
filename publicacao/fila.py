"""A fila de posts: uma pasta por post em fila/<id>/ com post.json e os arquivos.

post.json (exemplo de Reels):
{
  "id": "2026-12-17-1900-mesma-ia",
  "tipo": "reels",                     # reels | carrossel | imagem | story
  "quando": "2026-12-17T19:00:00-03:00",
  "aprovado": false,                   # só o Gabriel aprova; o robô ignora o que não está aprovado
  "legenda_arquivo": "legenda.txt",    # ou "legenda": "texto"
  "midia": ["video.mp4"],              # carrossel: 2 a 10 arquivos, na ordem
  "capa": "capa.jpg",                  # Reels: capa (opcional)
  "opcoes": {
    "share_to_feed": true,             # Reels também na grade
    "thumb_offset_ms": 0,              # quadro da capa se não houver capa.jpg
    "audio_name": "IA Sem Limites · Mesma IA",
    "colaboradores": [],               # até 3 @ (convite de collab)
    "teste": null,                     # Trial Reel: "MANUAL" ou "SS_PERFORMANCE"
    "ia": false,                       # rótulo "Informações de IA" (is_ai_generated)
    "alt_text": []                     # texto alternativo por imagem (só imagem única)
  },
  "notas": "livre"
}
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re

from midia import problemas_imagem, problemas_video

TIPOS = ("reels", "carrossel", "imagem", "story")
EXT_VIDEO = (".mp4", ".mov")
EXT_IMAGEM = (".jpg", ".jpeg")


class Item:
    def __init__(self, pasta: str):
        self.pasta = pasta
        self.id = os.path.basename(pasta.rstrip("/"))
        with open(os.path.join(pasta, "post.json"), encoding="utf-8") as fh:
            self.dados = json.load(fh)

    # ---------------------------------------------------------------- campos
    @property
    def tipo(self) -> str:
        return self.dados.get("tipo", "")

    @property
    def aprovado(self) -> bool:
        return self.dados.get("aprovado") is True

    @property
    def quando(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.dados["quando"])

    @property
    def opcoes(self) -> dict:
        return self.dados.get("opcoes") or {}

    @property
    def legenda(self) -> str:
        if self.dados.get("legenda_arquivo"):
            with open(self.caminho(self.dados["legenda_arquivo"]), encoding="utf-8") as fh:
                return fh.read().strip()
        return (self.dados.get("legenda") or "").strip()

    @property
    def midia(self) -> list[str]:
        return list(self.dados.get("midia") or [])

    def caminho(self, nome: str) -> str:
        return os.path.join(self.pasta, nome)

    def vencido(self, agora: dt.datetime | None = None) -> bool:
        agora = agora or dt.datetime.now(dt.timezone.utc)
        return self.quando <= agora

    def salvar(self):
        with open(os.path.join(self.pasta, "post.json"), "w", encoding="utf-8") as fh:
            json.dump(self.dados, fh, ensure_ascii=False, indent=2)
            fh.write("\n")

    # ---------------------------------------------------------------- estado (para retomar)
    def estado(self) -> dict:
        p = self.caminho("estado.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                return json.load(fh)
        return {}

    def gravar_estado(self, estado: dict):
        with open(self.caminho("estado.json"), "w", encoding="utf-8") as fh:
            json.dump(estado, fh, ensure_ascii=False, indent=2)

    # ---------------------------------------------------------------- validação
    def problemas(self, conferir_midia: bool = True) -> list[str]:
        """Tudo o que impede este item de ser publicado (lista vazia = pronto)."""
        d, erros = self.dados, []
        if d.get("id") and d["id"] != self.id:
            erros.append(f"id {d['id']!r} diferente do nome da pasta {self.id!r}")
        if self.tipo not in TIPOS:
            return erros + [f"tipo {self.tipo!r} (use {', '.join(TIPOS)})"]
        try:
            q = self.quando
            if q.tzinfo is None:
                erros.append("'quando' sem fuso horário (use -03:00)")
        except Exception:
            erros.append(f"'quando' inválido: {d.get('quando')!r} (formato 2026-12-17T19:00:00-03:00)")
        leg = self.legenda if (d.get("legenda") or d.get("legenda_arquivo")) else ""
        if self.tipo != "story":
            if not leg:
                erros.append("sem legenda")
            if len(leg) > 2200:
                erros.append(f"legenda com {len(leg)} caracteres (máx. 2200)")
            if len(re.findall(r"(?<!\w)#\w+", leg)) > 30:
                erros.append("mais de 30 hashtags")
            if len(re.findall(r"(?<![\w.])@[\w.]+", leg)) > 20:
                erros.append("mais de 20 menções")
        arquivos = self.midia
        if not arquivos:
            return erros + ["sem arquivos em 'midia'"]
        faltando = [n for n in arquivos + ([d["capa"]] if d.get("capa") else []) if not os.path.exists(self.caminho(n))]
        erros += [f"arquivo não encontrado: {n}" for n in faltando]
        videos = [a for a in arquivos if a.lower().endswith(EXT_VIDEO)]
        imagens = [a for a in arquivos if a.lower().endswith(EXT_IMAGEM)]
        outros = [a for a in arquivos if a not in videos and a not in imagens]
        if outros:
            erros.append(f"formato não aceito: {', '.join(outros)} (vídeo .mp4/.mov, imagem .jpg)")
        if self.tipo == "reels" and (len(arquivos) != 1 or not videos):
            erros.append("Reels precisa de exatamente 1 vídeo")
        if self.tipo == "imagem" and (len(arquivos) != 1 or not imagens):
            erros.append("imagem única precisa de exatamente 1 JPEG")
        if self.tipo == "story" and len(arquivos) != 1:
            erros.append("story precisa de exatamente 1 arquivo")
        if self.tipo == "carrossel" and not 2 <= len(arquivos) <= 10:
            erros.append(f"carrossel com {len(arquivos)} itens (a API aceita 2 a 10)")
        op = self.opcoes
        if op.get("teste") not in (None, "MANUAL", "SS_PERFORMANCE"):
            erros.append("opcoes.teste deve ser null, MANUAL ou SS_PERFORMANCE")
        if op.get("teste") and self.tipo != "reels":
            erros.append("Trial Reel (opcoes.teste) só existe para Reels")
        if len(op.get("colaboradores") or []) > 3:
            erros.append("no máximo 3 colaboradores")
        if op.get("colaboradores") and self.tipo == "story":
            erros.append("story não aceita colaboradores")
        if conferir_midia:  # confere por dentro cada arquivo que existe, mesmo havendo outros erros
            for a in videos:
                if a not in faltando:
                    erros += [f"{a}: {p}" for p in problemas_video(self.caminho(a), self.tipo)]
            for a in imagens:
                if a not in faltando:
                    erros += [f"{a}: {p}" for p in problemas_imagem(self.caminho(a), self.tipo)]
            if d.get("capa") and d["capa"] not in faltando:
                erros += [f"capa: {p}" for p in problemas_imagem(self.caminho(d["capa"]), "capa")]
        return erros

    def avisos(self) -> list[str]:
        """Coisas que não impedem a publicação, mas fogem das regras do projeto."""
        av = []
        leg = self.legenda if (self.dados.get("legenda") or self.dados.get("legenda_arquivo")) else ""
        n_hash = len(re.findall(r"(?<!\w)#\w+", leg))
        if n_hash > 3:
            av.append(f"{n_hash} hashtags (regra do projeto: 0 a 3)")
        if self.tipo == "reels" and not self.dados.get("capa"):
            av.append("Reels sem capa.jpg (a capa vira o quadro de thumb_offset_ms)")
        return av


def listar(pasta_fila: str) -> list[Item]:
    itens = []
    if not os.path.isdir(pasta_fila):
        return itens
    for nome in sorted(os.listdir(pasta_fila)):
        p = os.path.join(pasta_fila, nome)
        if os.path.isfile(os.path.join(p, "post.json")):
            itens.append(Item(p))
    return sorted(itens, key=lambda i: (i.dados.get("quando", ""), i.id))
