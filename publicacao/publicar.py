#!/usr/bin/env python3
"""Publica no Instagram os posts da fila (fila/<id>/post.json), pela API oficial da Meta.

Uso (rodar da raiz do repositório):
  python publicacao/publicar.py listar              mostra a fila e o estado de cada post
  python publicacao/publicar.py ensaio [ID...]      confere tudo e mostra o que seria enviado (sem internet)
  python publicacao/publicar.py conta               confere o token: conta, seguidores e cota de 24 h
  python publicacao/publicar.py conferir ID         cria o post na Meta e espera ficar pronto, SEM publicar
  python publicacao/publicar.py publicar ID         publica agora um post aprovado
  python publicacao/publicar.py vencidos            publica os aprovados cujo horário chegou (o robô usa este)
  python publicacao/publicar.py aprovar ID          marca como aprovado (só com o ok do Gabriel)

Variáveis: IG_TOKEN (obrigatória fora do ensaio), IG_USER_ID, IG_HOST, IG_API_VERSAO, MIDIA_URL_BASE
(endereço público da raiz do repositório, para a Meta baixar imagens e capas), IG_VIDEO_MODO
("arquivo" = upload direto, padrão no graph.facebook.com; "link" = a Meta baixa de MIDIA_URL_BASE).
Para pausar o robô sem mexer em nada: crie o arquivo fila/PAUSAR.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from fila import EXT_VIDEO, Item, listar  # noqa: E402
from midia import tem_ffprobe  # noqa: E402

FUSO_BR = dt.timezone(dt.timedelta(hours=-3))


def agora() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def br(t: dt.datetime) -> str:
    return t.astimezone(FUSO_BR).strftime("%d/%m %H:%M")


# ---------------------------------------------------------------------- links públicos
def url_publica(item: Item, nome: str) -> str | None:
    base = os.environ.get("MIDIA_URL_BASE", "").rstrip("/")
    if not base:
        return None
    rel = os.path.relpath(item.caminho(nome), os.getcwd()).replace(os.sep, "/")
    return f"{base}/{urllib.request.pathname2url(rel).lstrip('/')}"


def conferir_link(url: str, esperado: str) -> None:
    """Baixa o 1º byte do link como a Meta faria. Repositório privado dá 404 aqui."""
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": "ias-publicador"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tipo = r.headers.get("Content-Type", "")
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"A Meta não vai conseguir baixar {url}: {e}. O repositório precisa ser público "
                         "(imagens e capas entram por link).")
    if esperado and esperado not in tipo:
        print(f"  aviso: {url} vem como {tipo!r} (esperado {esperado})")


class JaPublicado(Exception):
    """O contêiner deste post já aparece como publicado (rodada anterior caiu depois de publicar)."""


def impressao(item: Item) -> str:
    """Resumo do post e do conteúdo dos arquivos: se mudar, contêiner criado antes não serve mais.
    (Usa o conteúdo, não a data do arquivo, porque o checkout do GitHub muda as datas.)"""
    dados = {k: v for k, v in item.dados.items() if k not in ("aprovado", "aprovado_em")}
    h = hashlib.sha256(json.dumps(dados, sort_keys=True).encode())
    h.update(item.legenda.encode())
    for nome in item.midia + ([item.dados["capa"]] if item.dados.get("capa") else []):
        caminho = item.caminho(nome)
        tam = os.path.getsize(caminho)
        with open(caminho, "rb") as fh:
            h.update(f"{nome}:{tam}".encode())
            h.update(fh.read(1 << 20))
            if tam > 2 << 20:
                fh.seek(-(1 << 20), 2)
                h.update(fh.read())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------------- montar os pedidos
def modo_video(ig) -> str:
    padrao = "link" if "instagram.com" in getattr(ig, "host", "graph.facebook.com") else "arquivo"
    return os.environ.get("IG_VIDEO_MODO", padrao)


def params_comuns(item: Item) -> dict:
    op = item.opcoes
    p = {}
    if op.get("colaboradores") and item.tipo != "story":
        p["collaborators"] = op["colaboradores"]
    if op.get("ia"):
        p["is_ai_generated"] = True
    return p


def criar_video(ig, item: Item, nome: str, params: dict) -> str:
    if modo_video(ig) == "arquivo":
        r = ig.criar_container(upload_type="resumable", **params)
        print(f"  enviando {nome} ({os.path.getsize(item.caminho(nome)) / 2**20:.1f} MB) direto do arquivo...")
        ig.enviar_arquivo(r["id"], item.caminho(nome), r.get("uri"))
        return str(r["id"])
    url = url_publica(item, nome)
    if not url:
        raise SystemExit("IG_VIDEO_MODO=link precisa de MIDIA_URL_BASE.")
    conferir_link(url, "")
    return str(ig.criar_container(video_url=url, **params)["id"])


def criar_imagem(ig, item: Item, nome: str, params: dict) -> str:
    url = url_publica(item, nome)
    if not url:
        raise SystemExit("Imagem só entra por link público: defina MIDIA_URL_BASE.")
    conferir_link(url, "image/jpeg")
    return str(ig.criar_container(image_url=url, **params)["id"])


def montar(ig, item: Item) -> str:
    """Cria os contêineres na Meta e espera o final ficar pronto. Devolve o id do contêiner final."""
    op, leg, tipo = item.opcoes, item.legenda, item.tipo
    if tipo == "reels":
        p = {"media_type": "REELS", "caption": leg, "audio_name": op.get("audio_name"), **params_comuns(item)}
        if op.get("teste"):
            p["trial_params"] = {"graduation_strategy": op["teste"]}
        else:
            p["share_to_feed"] = op.get("share_to_feed", True)
        capa = item.dados.get("capa")
        if capa and url_publica(item, capa):
            conferir_link(url_publica(item, capa), "image/jpeg")
            p["cover_url"] = url_publica(item, capa)
        elif op.get("thumb_offset_ms") is not None:
            p["thumb_offset"] = int(op["thumb_offset_ms"])
        cid = criar_video(ig, item, item.midia[0], p)
    elif tipo == "imagem":
        p = {"caption": leg, **params_comuns(item)}
        if op.get("alt_text"):
            p["alt_text"] = op["alt_text"][0]
        cid = criar_imagem(ig, item, item.midia[0], p)
    elif tipo == "story":
        nome = item.midia[0]
        p = {"media_type": "STORIES", **params_comuns(item)}
        cid = criar_video(ig, item, nome, p) if nome.lower().endswith(EXT_VIDEO) else criar_imagem(ig, item, nome, p)
    elif tipo == "carrossel":
        filhos = []
        for nome in item.midia:
            if nome.lower().endswith(EXT_VIDEO):
                filhos.append(criar_video(ig, item, nome, {"media_type": "VIDEO", "is_carousel_item": True}))
            else:
                filhos.append(criar_imagem(ig, item, nome, {"is_carousel_item": True}))
            print(f"  item {len(filhos)}/{len(item.midia)}: {nome} -> {filhos[-1]}")
        for f in filhos:
            ig.esperar_pronto(f)
        cid = str(ig.criar_container(media_type="CAROUSEL", children=",".join(filhos), caption=leg,
                                     **params_comuns(item))["id"])
    else:
        raise SystemExit(f"tipo desconhecido: {tipo}")
    ig.esperar_pronto(cid)
    return cid


def preparar_container(ig, item: Item) -> str:
    """Reaproveita o contêiner de uma tentativa anterior (até 23 h e com o mesmo conteúdo) ou cria um novo."""
    est = item.estado()
    marca = impressao(item)
    if est.get("container") and est.get("impressao") == marca:
        idade = agora() - dt.datetime.fromisoformat(est["criado_em"])
        if idade < dt.timedelta(hours=23):
            st = ig.get(est["container"], fields="status_code").get("status_code")
            if st == "FINISHED":
                print(f"  reaproveitando o contêiner {est['container']} (criado há {idade})")
                return est["container"]
            if st == "PUBLISHED":
                raise JaPublicado(est["container"])
    cid = montar(ig, item)
    item.gravar_estado({"container": cid, "criado_em": agora().isoformat(), "impressao": marca})
    return cid


def concluir(item: Item, media_id: str, info: dict, raiz_publicados: str) -> str:
    """Grava o resultado, move a pasta para publicados/ e tira o vídeo (o histórico do git guarda)."""
    resultado = {"id": item.id, "tipo": item.tipo, "agendado": item.dados["quando"],
                 "publicado_em": agora().isoformat(), "media_id": media_id,
                 "permalink": info.get("permalink"), "teste": item.opcoes.get("teste")}
    with open(item.caminho("resultado.json"), "w", encoding="utf-8") as fh:
        json.dump(resultado, fh, ensure_ascii=False, indent=2)
    os.makedirs(raiz_publicados, exist_ok=True)
    with open(os.path.join(raiz_publicados, "historico.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(resultado, ensure_ascii=False) + "\n")
    destino = os.path.join(raiz_publicados, item.id)
    if os.path.exists(destino):
        destino += "-" + agora().strftime("%H%M%S")
    shutil.move(item.pasta, destino)
    for nome in os.listdir(destino):
        if nome.lower().endswith(EXT_VIDEO):
            os.remove(os.path.join(destino, nome))
    return destino


def publicar_item(ig, item: Item, raiz_publicados: str) -> dict:
    print(f"\n== {item.id} ({item.tipo}, agendado {br(item.quando)})")
    try:
        cid = preparar_container(ig, item)
    except JaPublicado as e:
        print(f"  o contêiner {e} já estava publicado (uma rodada anterior caiu depois de publicar); "
              "só registro, sem publicar de novo")
        destino = concluir(item, "desconhecido", {"permalink": None}, raiz_publicados)
        return {"permalink": None, "pasta": destino}
    media_id = ig.publicar(cid)
    info = {}
    try:
        info = ig.midia(media_id)
    except Exception as e:  # noqa: BLE001
        print(f"  aviso: publicado, mas não consegui ler o link ({e})")
    destino = concluir(item, media_id, info, raiz_publicados)
    print(f"  PUBLICADO: {info.get('permalink') or media_id}  (pasta movida para {destino})")
    return info


# ---------------------------------------------------------------------- comandos
def achar(fila_dir: str, ident: str) -> Item:
    for it in listar(fila_dir):
        if it.id == ident or it.id.startswith(ident):
            return it
    raise SystemExit(f"não achei {ident!r} em {fila_dir}/")


def cmd_listar(a):
    itens = listar(a.fila)
    if not itens:
        print("fila vazia")
    for it in itens:
        prob = it.problemas(conferir_midia=False)
        estado = "APROVADO" if it.aprovado else "aguardando aprovação"
        if prob:
            estado += f" · {len(prob)} problema(s)"
        print(f"{br(it.quando)}  {it.tipo:9s} {it.id:45s} {estado}")
    if os.path.exists(os.path.join(a.fila, "PAUSAR")):
        print("\nROBÔ PAUSADO (existe fila/PAUSAR)")


def plano(item: Item) -> list[str]:
    """Os pedidos que seriam feitos à API, em texto (para o ensaio)."""
    def link(n):
        return url_publica(item, n) or f"<MIDIA_URL_BASE>/{os.path.relpath(item.caminho(n), os.getcwd())}"

    op, linhas = item.opcoes, []
    extras = []
    if op.get("colaboradores"):
        extras.append(f"collaborators={op['colaboradores']}")
    if op.get("ia"):
        extras.append("is_ai_generated=true")
    ex = (" " + " ".join(extras)) if extras else ""
    leg = item.legenda.replace("\n", " ⏎ ")
    leg = leg if len(leg) < 90 else leg[:87] + "..."
    if item.tipo == "reels":
        modo = "upload direto do arquivo (upload_type=resumable)" if os.environ.get("IG_VIDEO_MODO", "arquivo") == "arquivo" \
            else f"video_url={link(item.midia[0])}"
        teste = f" trial_params={{graduation_strategy:{op['teste']}}}" if op.get("teste") else \
            f" share_to_feed={str(op.get('share_to_feed', True)).lower()}"
        capa = f" cover_url={link(item.dados['capa'])}" if item.dados.get("capa") else ""
        audio = f" audio_name={op['audio_name']!r}" if op.get("audio_name") else ""
        linhas.append(f"POST /{{conta}}/media media_type=REELS{teste}{capa}{audio}{ex}")
        linhas.append(f"     vídeo: {item.midia[0]} via {modo}")
    elif item.tipo == "carrossel":
        for n in item.midia:
            linhas.append(f"POST /{{conta}}/media is_carousel_item=true {'media_type=VIDEO (upload direto)' if n.lower().endswith(EXT_VIDEO) else 'image_url=' + link(n)}")
        linhas.append(f"POST /{{conta}}/media media_type=CAROUSEL children=<{len(item.midia)} ids>{ex}")
    elif item.tipo == "imagem":
        linhas.append(f"POST /{{conta}}/media image_url={link(item.midia[0])}{ex}")
    else:
        linhas.append(f"POST /{{conta}}/media media_type=STORIES {item.midia[0]}")
    linhas.append("GET  /{contêiner}?fields=status_code  (repete até FINISHED)")
    linhas.append("POST /{conta}/media_publish creation_id={contêiner}")
    if item.tipo != "story":
        linhas.append(f"     legenda: {leg}")
    return linhas


def cmd_ensaio(a):
    itens = [achar(a.fila, i) for i in a.ids] if a.ids else listar(a.fila)
    if not itens:
        print("fila vazia")
        return 0
    ruins = 0
    if not tem_ffprobe():
        print("aviso: sem ffprobe; os vídeos não foram conferidos por dentro")
    for it in itens:
        prob = it.problemas()
        print(f"\n== {it.id} · {it.tipo} · {br(it.quando)} · {'APROVADO' if it.aprovado else 'aguardando aprovação'}")
        for p in prob:
            print(f"  ERRO: {p}")
        for av in it.avisos():
            print(f"  aviso: {av}")
        if not prob:
            for linha in plano(it):
                print(f"  {linha}")
        ruins += bool(prob)
    print(f"\n{len(itens) - ruins} de {len(itens)} prontos para publicar")
    return 1 if ruins else 0


def cmd_conta(a):
    from ig import Instagram
    ig = Instagram()
    p = ig.perfil()
    c = ig.cota()
    print(f"conta: @{p.get('username')} (id {ig.conta}) · {p.get('followers_count')} seguidores · "
          f"{p.get('media_count')} posts")
    print(f"cota da API: {c['usados']} de {c['limite']} posts nas últimas {c['janela_s'] // 3600} h")


def cmd_conferir(a):
    from ig import Instagram
    it = achar(a.fila, a.id)
    prob = it.problemas()
    if prob:
        raise SystemExit("corrija antes:\n  " + "\n  ".join(prob))
    ig = Instagram()
    cid = preparar_container(ig, it)
    print(f"\nOK: a Meta aceitou e processou {it.id} (contêiner {cid}). Nada foi publicado. "
          "O contêiner vale 24 h e é reaproveitado se publicar até lá.")


def cmd_publicar(a):
    from ig import Instagram
    it = achar(a.fila, a.id)
    if not it.aprovado:
        raise SystemExit(f"{it.id} não está aprovado. Publicação só com o ok do Gabriel.")
    prob = it.problemas()
    if prob:
        raise SystemExit("corrija antes:\n  " + "\n  ".join(prob))
    publicar_item(Instagram(), it, a.publicados)


def cmd_vencidos(a):
    if os.path.exists(os.path.join(a.fila, "PAUSAR")):
        print("robô pausado (fila/PAUSAR existe): nada a fazer")
        return 0
    tolerancia = dt.timedelta(hours=a.tolerancia_h)
    prontos = [i for i in listar(a.fila) if i.aprovado and i.vencido()]
    if not prontos:
        print(f"{br(agora())}: nenhum post aprovado com horário vencido")
        return 0
    from ig import Instagram
    ig = Instagram()
    falhas = 0
    feitos = 0
    for it in prontos:
        if feitos >= a.max:
            print(f"limite de {a.max} por rodada; o resto sai na próxima")
            break
        atraso = agora() - it.quando
        if atraso > tolerancia:
            horas = atraso.total_seconds() / 3600
            print(f"\n== {it.id}: atrasado {horas:.1f} h (> {a.tolerancia_h:g} h). Não publico sozinho; "
                  "mude o 'quando' ou publique à mão.")
            falhas += 1
            continue
        prob = it.problemas(conferir_midia=tem_ffprobe())
        if prob:
            print(f"\n== {it.id}: não publicado:\n  " + "\n  ".join(prob))
            falhas += 1
            continue
        cota = ig.cota()
        if cota["usados"] >= cota["limite"]:
            print(f"cota da API esgotada ({cota['usados']}/{cota['limite']} em 24 h); tento na próxima rodada")
            break
        try:
            publicar_item(ig, it, a.publicados)
            feitos += 1
        except Exception as e:  # noqa: BLE001
            print(f"  FALHOU: {e}")
            with open(it.caminho("erro.txt"), "a", encoding="utf-8") as fh:
                fh.write(f"{agora().isoformat()} {e}\n")
            falhas += 1
    return 1 if falhas else 0


def cmd_aprovar(a):
    it = achar(a.fila, a.id)
    it.dados["aprovado"] = True
    it.dados["aprovado_em"] = agora().isoformat()
    it.salvar()
    print(f"{it.id}: aprovado para {br(it.quando)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fila", default="fila")
    ap.add_argument("--publicados", default="publicados")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listar").set_defaults(f=cmd_listar)
    e = sub.add_parser("ensaio")
    e.add_argument("ids", nargs="*")
    e.set_defaults(f=cmd_ensaio)
    sub.add_parser("conta").set_defaults(f=cmd_conta)
    for nome, f in (("conferir", cmd_conferir), ("publicar", cmd_publicar), ("aprovar", cmd_aprovar)):
        s = sub.add_parser(nome)
        s.add_argument("id")
        s.set_defaults(f=f)
    v = sub.add_parser("vencidos")
    v.add_argument("--max", type=int, default=2, help="no máximo N posts por rodada")
    v.add_argument("--tolerancia-h", type=float, default=6, help="não publica sozinho se atrasou mais que isso")
    v.set_defaults(f=cmd_vencidos)
    a = ap.parse_args(argv)
    return a.f(a) or 0


if __name__ == "__main__":
    sys.exit(main())
