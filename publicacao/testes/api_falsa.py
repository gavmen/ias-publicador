"""API do Instagram simulada, para testar o publicador sem tocar na conta real.

Imita os endpoints usados pelo publicador (Graph API v26.0 + upload retomável) e confere o que chega:
token, parâmetros obrigatórios, cabeçalhos do upload, ordem dos passos. Imagens e vídeos por link são
baixados de verdade (como a Meta faz), então um link errado falha aqui também.
"""
from __future__ import annotations

import itertools
import json
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONTA = "17841400000000001"
TOKEN = "token-de-teste"


class Estado:
    def __init__(self):
        self.ids = itertools.count(900000000000001)
        self.containers: dict[str, dict] = {}
        self.publicados: dict[str, dict] = {}
        self.pedidos: list[tuple[str, str, dict]] = []
        self.cota_usada = 0
        self.trava = threading.Lock()


def criar_servidor(porta: int = 0):
    est = Estado()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _resp(self, codigo, corpo):
            dados = json.dumps(corpo).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def _erro(self, msg, codigo=400, code=100, sub=None):
            self._resp(codigo, {"error": {"message": msg, "type": "OAuthException", "code": code,
                                          "error_subcode": sub, "is_transient": False}})

        def _params(self):
            url = urllib.parse.urlparse(self.path)
            p = dict(urllib.parse.parse_qsl(url.query))
            if self.command == "POST" and not url.path.startswith("/rupload"):
                n = int(self.headers.get("Content-Length") or 0)
                p.update(dict(urllib.parse.parse_qsl(self.rfile.read(n).decode())))
            return url.path, p

        def do_GET(self):
            caminho, p = self._params()
            with est.trava:
                est.pedidos.append(("GET", caminho, {k: v for k, v in p.items() if k != "access_token"}))
            if p.get("access_token") != TOKEN:
                return self._erro("Invalid OAuth access token", 401, 190)
            partes = caminho.strip("/").split("/")[1:]  # tira a versão
            if partes == ["me", "assigned_instagram_accounts"]:
                return self._resp(200, {"data": [{"id": CONTA, "username": "iaprofundada"}]})
            if partes == [CONTA]:
                return self._resp(200, {"id": CONTA, "username": "iaprofundada", "name": "IA Sem Limites",
                                        "followers_count": 0, "media_count": 0})
            if partes == [CONTA, "content_publishing_limit"]:
                return self._resp(200, {"data": [{"quota_usage": est.cota_usada,
                                                  "config": {"quota_total": 50, "quota_duration": 86400}}]})
            if len(partes) == 1 and partes[0] in est.containers:
                c = est.containers[partes[0]]
                c["consultas"] += 1
                if c["status"] == "IN_PROGRESS" and c["consultas"] >= 2 and c["pronto_para_processar"]:
                    c["status"] = "FINISHED"
                return self._resp(200, {"id": partes[0], "status_code": c["status"], "status": c["status"]})
            if len(partes) == 1 and partes[0] in est.publicados:
                m = est.publicados[partes[0]]
                return self._resp(200, {"id": partes[0], "permalink": f"https://www.instagram.com/p/FALSO{partes[0][-4:]}/",
                                        "media_type": m["media_type"], "media_product_type": m["produto"],
                                        "timestamp": "2026-12-17T22:00:00+0000"})
            if len(partes) == 2 and partes[1] == "insights" and partes[0] in est.publicados:
                return self._resp(200, {"data": [{"name": n, "values": [{"value": 1}]} for n in p.get("metric", "").split(",")]})
            return self._erro(f"objeto desconhecido: {caminho}", 404, 100)

        def do_POST(self):
            caminho, p = self._params()
            if caminho.startswith("/rupload/"):
                return self._upload(caminho.split("/")[-1])
            with est.trava:
                est.pedidos.append(("POST", caminho, {k: v for k, v in p.items() if k != "access_token"}))
            if p.get("access_token") != TOKEN:
                return self._erro("Invalid OAuth access token", 401, 190)
            partes = caminho.strip("/").split("/")[1:]
            if partes == [CONTA, "media"]:
                return self._criar(p)
            if partes == [CONTA, "media_publish"]:
                cid = p.get("creation_id")
                c = est.containers.get(cid)
                if not c:
                    return self._erro("creation_id desconhecido")
                if c["status"] != "FINISHED":
                    return self._erro("Media ID is not available", 400, 9007, 2207027)
                c["status"] = "PUBLISHED"
                mid = str(next(est.ids))
                est.publicados[mid] = {"media_type": c["tipo_midia"], "produto": c["produto"], "container": cid}
                est.cota_usada += 1
                return self._resp(200, {"id": mid})
            return self._erro(f"rota desconhecida: {caminho}", 404)

        def _criar(self, p):
            mt = p.get("media_type", "IMAGE")
            item = p.get("is_carousel_item") == "true"
            if mt not in ("IMAGE", "REELS", "STORIES", "CAROUSEL", "VIDEO"):
                return self._erro(f"media_type inválido {mt}")
            if mt == "CAROUSEL":
                filhos = [f for f in p.get("children", "").split(",") if f]
                if not 2 <= len(filhos) <= 10:
                    return self._erro("children precisa de 2 a 10 itens")
                for f in filhos:
                    c = est.containers.get(f)
                    if not c or not c["carrossel"] or c["status"] != "FINISHED":
                        return self._erro(f"filho {f} inválido ou não pronto")
            if mt == "VIDEO" and not item:
                return self._erro("VIDEO só como item de carrossel (use REELS)")
            if "trial_params" in p:
                tp = json.loads(p["trial_params"])
                if mt != "REELS" or tp.get("graduation_strategy") not in ("MANUAL", "SS_PERFORMANCE"):
                    return self._erro("trial_params inválido")
            if "collaborators" in p and len(json.loads(p["collaborators"])) > 3:
                return self._erro("no máximo 3 colaboradores")
            if not item and mt != "STORIES" and mt != "CAROUSEL" and "caption" not in p:
                return self._erro("sem legenda")
            pronto = True
            resposta = {}
            cid = str(next(est.ids))
            if p.get("upload_type") == "resumable":
                pronto = False
                resposta["uri"] = f"http://{self.headers['Host']}/rupload/{cid}"
            elif mt in ("REELS", "VIDEO") or (mt == "STORIES" and "video_url" in p):
                pronto = self._baixar(p["video_url"], "video")
            elif mt in ("IMAGE", "STORIES"):
                if "image_url" not in p:
                    return self._erro("image_url obrigatório")
                if not self._baixar(p["image_url"], "image/jpeg"):
                    return self._erro(f"Meta não conseguiu baixar {p['image_url']}", 400, 9004, 2207052)
            if "cover_url" in p and not self._baixar(p["cover_url"], "image/jpeg"):
                return self._erro("capa inacessível", 400, 9004)
            est.containers[cid] = {"status": "IN_PROGRESS", "consultas": 0, "pronto_para_processar": pronto,
                                   "tipo_midia": "VIDEO" if mt in ("REELS", "VIDEO") else ("CAROUSEL_ALBUM" if mt == "CAROUSEL" else "IMAGE"),
                                   "produto": {"REELS": "REELS", "STORIES": "STORY"}.get(mt, "FEED"),
                                   "carrossel": item, "params": p}
            resposta["id"] = cid
            return self._resp(200, resposta)

        def _baixar(self, url, tipo):
            try:
                with urllib.request.urlopen(url, timeout=20) as r:
                    ct = r.headers.get("Content-Type", "")
                    r.read(64)
                return tipo in ct or tipo == "video"
            except Exception:
                return False

        def _upload(self, cid):
            c = est.containers.get(cid)
            n = int(self.headers.get("Content-Length") or 0)
            corpo = self.rfile.read(n)
            if self.headers.get("Authorization") != f"OAuth {TOKEN}":
                return self._erro("upload sem 'Authorization: OAuth <token>'", 401, 190)
            if not c:
                return self._erro("contêiner desconhecido no upload")
            if self.headers.get("offset") != "0" or self.headers.get("file_size") != str(len(corpo)):
                return self._erro(f"cabeçalhos offset/file_size errados ({self.headers.get('offset')}, "
                                  f"{self.headers.get('file_size')} vs {len(corpo)})")
            if corpo[4:8] != b"ftyp":
                return self._erro("o arquivo enviado não parece MP4")
            c["pronto_para_processar"] = True
            c["bytes"] = len(corpo)
            with est.trava:
                est.pedidos.append(("UPLOAD", cid, {"bytes": len(corpo)}))
            return self._resp(200, {"success": True})

    srv = ThreadingHTTPServer(("127.0.0.1", porta), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, est
