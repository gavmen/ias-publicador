#!/usr/bin/env python3
"""Ensaio completo do publicador contra a API simulada (nada sai da máquina).

  python publicacao/testes/testar.py

Monta uma fila de teste numa pasta temporária (Reels, Trial Reel, carrossel com vídeo, imagem sem
aprovação, story no futuro, Reels atrasado), sobe a API falsa e um servidor de arquivos (o "GitHub raw"),
roda os comandos do publicador e confere o resultado. Precisa de ffmpeg e Pillow.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

AQUI = os.path.dirname(os.path.abspath(__file__))
PUBLICAR = os.path.join(os.path.dirname(AQUI), "publicar.py")
sys.path.insert(0, AQUI)
from api_falsa import CONTA, TOKEN, criar_servidor  # noqa: E402

FALHAS: list[str] = []


def checar(cond, msg):
    print(("  ok   " if cond else "  FALHA ") + msg)
    if not cond:
        FALHAS.append(msg)


def video(caminho, seg=4):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=1080x1920:r=30:d={seg}",
                    "-f", "lavfi", "-i", f"sine=f=440:d={seg}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", "-movflags", "+faststart",
                    "-use_editlist", "0", caminho], check=True)


def jpeg(caminho, w, h, cor):
    from PIL import Image
    Image.new("RGB", (w, h), cor).save(caminho, "JPEG", quality=90)


def item(raiz, ident, tipo, quando, aprovado, midia, outros=(), **extra):
    pasta = os.path.join(raiz, "fila", ident)
    os.makedirs(pasta, exist_ok=True)
    for nome, gerar in list(midia) + list(outros):
        gerar(os.path.join(pasta, nome))
    with open(os.path.join(pasta, "legenda.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"Legenda de teste de {ident}.\n\nManda pra quem precisa ver. #ia")
    dados = {"id": ident, "tipo": tipo, "quando": quando.isoformat(), "aprovado": aprovado,
             "legenda_arquivo": "legenda.txt", "midia": [n for n, _ in midia]}
    dados.update(extra)
    with open(os.path.join(pasta, "post.json"), "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=2)
    return pasta


def rodar(raiz, env, *args):
    r = subprocess.run([sys.executable, PUBLICAR, *args], cwd=raiz, env=env, capture_output=True, text=True)
    saida = (r.stdout + r.stderr).strip()
    print("    $ publicar.py " + " ".join(args) + f"  -> código {r.returncode}")
    for linha in saida.splitlines():
        print("      | " + linha)
    return r.returncode, saida


def main():
    agora = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).replace(microsecond=0)
    raiz = tempfile.mkdtemp(prefix="ias-teste-")
    os.makedirs(os.path.join(raiz, "fila"))
    v = os.path.join(raiz, "_v.mp4")
    video(v)

    def copia_video(dest):
        with open(v, "rb") as a, open(dest, "wb") as b:
            b.write(a.read())

    item(raiz, "a-reels", "reels", agora - dt.timedelta(minutes=10), True,
         [("video.mp4", copia_video)], outros=[("capa.jpg", lambda p: jpeg(p, 1080, 1920, (242, 236, 225)))],
         capa="capa.jpg", opcoes={"share_to_feed": True, "audio_name": "IA Sem Limites · teste", "ia": False})
    item(raiz, "b-trial", "reels", agora - dt.timedelta(minutes=9), True, [("video.mp4", copia_video)],
         opcoes={"teste": "SS_PERFORMANCE", "thumb_offset_ms": 1500})
    item(raiz, "c-carrossel", "carrossel", agora - dt.timedelta(minutes=8), True,
         [("01.jpg", lambda p: jpeg(p, 1080, 1350, (35, 64, 255))), ("02.jpg", lambda p: jpeg(p, 1080, 1350, (255, 62, 138))),
          ("03.mp4", copia_video), ("04.jpg", lambda p: jpeg(p, 1080, 1350, (255, 214, 10)))],
         opcoes={"colaboradores": ["parceiro.teste"]})
    item(raiz, "d-imagem-sem-ok", "imagem", agora - dt.timedelta(minutes=7), False,
         [("01.jpg", lambda p: jpeg(p, 1080, 1350, (23, 18, 14)))])
    item(raiz, "e-story-futuro", "story", agora + dt.timedelta(days=2), True,
         [("01.jpg", lambda p: jpeg(p, 1080, 1920, (23, 18, 14)))])
    item(raiz, "f-reels-atrasado", "reels", agora - dt.timedelta(hours=10), True, [("video.mp4", copia_video)])
    item(raiz, "g-quadrado-errado", "carrossel", agora + dt.timedelta(days=1), False,
         [("01.jpg", lambda p: jpeg(p, 1080, 1920, (0, 0, 0))), ("02.png", lambda p: open(p, "wb").write(b"x"))])

    api, est = criar_servidor()
    class Quieto(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    arquivos = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quieto, directory=raiz))
    threading.Thread(target=arquivos.serve_forever, daemon=True).start()
    env = dict(os.environ, IG_TOKEN=TOKEN, IG_BASE_URL=f"http://127.0.0.1:{api.server_port}/v26.0",
               MIDIA_URL_BASE=f"http://127.0.0.1:{arquivos.server_port}", IG_ESPERA_S="0.05",
               NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost", PYTHONIOENCODING="utf-8")
    env.pop("IG_USER_ID", None)

    print("\n1. ensaio (sem internet): acha os problemas antes de qualquer envio")
    cod, s = rodar(raiz, {k: v for k, v in env.items() if k not in ("IG_TOKEN", "MIDIA_URL_BASE")}, "ensaio")
    checar(cod == 1, "ensaio devolve erro porque há um item com problema")
    checar("formato não aceito: 02.png" in s and "proporção 1080x1920" in s, "aponta PNG e proporção errada no carrossel")
    checar("6 de 7 prontos" in s, "os outros 6 itens passam")
    import shutil
    shutil.rmtree(os.path.join(raiz, "fila", "g-quadrado-errado"))

    print("\n2. conta: descobre o id pelo token e lê a cota")
    cod, s = rodar(raiz, env, "conta")
    checar(cod == 0 and "@iaprofundada" in s and "0 de 50" in s, "conta e cota lidas")

    print("\n3. publicar sem aprovação é recusado")
    cod, s = rodar(raiz, env, "publicar", "d-imagem-sem-ok")
    checar(cod != 0 and "não está aprovado" in s, "recusa post sem o ok")

    print("\n4. pausa: com fila/PAUSAR o robô não faz nada")
    open(os.path.join(raiz, "fila", "PAUSAR"), "w").close()
    cod, s = rodar(raiz, env, "vencidos")
    checar(cod == 0 and "pausado" in s and not est.publicados, "robô pausado não publica")
    os.remove(os.path.join(raiz, "fila", "PAUSAR"))

    print("\n5. conferir: cria na Meta e espera ficar pronto, sem publicar")
    cod, s = rodar(raiz, env, "conferir", "a-reels")
    checar(cod == 0 and not est.publicados, "conferir não publica")
    criados_antes = sum(1 for m, c, p in est.pedidos if m == "POST" and c.endswith("/media"))

    print("\n6. vencidos: publica os aprovados com horário vencido")
    cod, s = rodar(raiz, env, "vencidos", "--max", "5")
    checar(cod == 1, "termina com aviso (há um post atrasado demais)")
    checar(len(est.publicados) == 3, f"3 publicados (foram {len(est.publicados)})")
    checar("reaproveitando o contêiner" in s, "reaproveita o contêiner criado no 'conferir'")
    criados_reels_a = [p for m, c, p in est.pedidos if m == "POST" and c.endswith("/media") and p.get("media_type") == "REELS"]
    checar(len(criados_reels_a) == 2, "Reels do item a não foi criado duas vezes")
    reels = [p for m, c, p in est.pedidos if m == "POST" and c.endswith("/media") and p.get("media_type") == "REELS"]
    a = next(p for p in reels if "cover_url" in p)
    b = next(p for p in reels if "trial_params" in p)
    checar(a.get("share_to_feed") == "true" and a["cover_url"].endswith("/fila/a-reels/capa.jpg"), "Reels com capa e share_to_feed")
    checar(a.get("audio_name") == "IA Sem Limites · teste" and a.get("upload_type") == "resumable", "nome do áudio e upload direto")
    checar(json.loads(b["trial_params"]) == {"graduation_strategy": "SS_PERFORMANCE"} and "share_to_feed" not in b
           and b.get("thumb_offset") == "1500", "Trial Reel com trial_params, sem share_to_feed, capa por thumb_offset")
    car = next(p for m, c, p in est.pedidos if m == "POST" and p.get("media_type") == "CAROUSEL")
    checar(len(car["children"].split(",")) == 4 and json.loads(car["collaborators"]) == ["parceiro.teste"],
           "carrossel com 4 itens e colaborador")
    ups = [p for m, c, p in est.pedidos if m == "UPLOAD"]
    checar(len(ups) == 3 and all(u["bytes"] == os.path.getsize(v) for u in ups), "3 vídeos enviados inteiros (2 Reels + 1 do carrossel)")
    checar(not any(m == "POST" and p.get("creation_id") and est.containers[p["creation_id"]]["status"] != "PUBLISHED"
                   for m, c, p in est.pedidos), "só publica contêiner pronto")
    pub = os.path.join(raiz, "publicados")
    hist = open(os.path.join(pub, "historico.jsonl"), encoding="utf-8").read().splitlines()
    checar(len(hist) == 3 and all(json.loads(h)["permalink"].startswith("https://www.instagram.com/p/") for h in hist),
           "histórico com 3 linhas e links")
    checar(sorted(os.listdir(os.path.join(raiz, "fila"))) == ["d-imagem-sem-ok", "e-story-futuro", "f-reels-atrasado"],
           "ficam na fila: sem aprovação, futuro e atrasado")
    checar(not any(n.endswith(".mp4") for d in os.listdir(pub) if os.path.isdir(os.path.join(pub, d))
                   for n in os.listdir(os.path.join(pub, d))), "vídeos tirados de publicados/ (o git guarda)")
    checar("atrasado" in s, "avisa do post atrasado em vez de publicar de madrugada")

    print("\n7. rodar de novo não publica nada em dobro")
    n = len(est.publicados)
    cod, s = rodar(raiz, env, "vencidos")
    checar(len(est.publicados) == n, "nenhuma publicação repetida")

    print("\n8. link quebrado (repositório privado) é pego antes de mandar para a Meta")
    item(raiz, "h-link-quebrado", "imagem", agora - dt.timedelta(minutes=1), True,
         [("01.jpg", lambda p: jpeg(p, 1080, 1350, (1, 2, 3)))])
    env_ruim = dict(env, MIDIA_URL_BASE=f"http://127.0.0.1:{arquivos.server_port}/nao-existe")
    cod, s = rodar(raiz, env_ruim, "publicar", "h-link-quebrado")
    checar(cod != 0 and "precisa ser público" in s, "explica que o repositório precisa ser público")

    print("\n9. métricas: lê os posts publicados e grava o CSV com envios por alcance")
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(PUBLICAR), "metricas.py")], cwd=raiz, env=env,
                       capture_output=True, text=True)
    print("      | " + (r.stdout + r.stderr).strip().replace("\n", "\n      | "))
    import csv
    linhas = list(csv.DictReader(open(os.path.join(raiz, "metricas", "metricas.csv"), encoding="utf-8")))
    checar(r.returncode == 0 and len(linhas) == 3, "CSV com os 3 posts")
    checar(all(l["envios_por_alcance"] == "1.0000" for l in linhas), "coluna envios_por_alcance calculada")

    api.shutdown()
    arquivos.shutdown()
    print(f"\n{'TUDO CERTO' if not FALHAS else str(len(FALHAS)) + ' FALHA(S)'} · pasta do teste: {raiz}")
    return 1 if FALHAS else 0


if __name__ == "__main__":
    sys.exit(main())
