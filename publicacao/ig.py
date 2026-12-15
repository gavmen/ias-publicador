"""Cliente mínimo da API de publicação do Instagram (Graph API da Meta), só com a biblioteca padrão.

Serve para as duas configurações de app da Meta:

- **Unified Login** (padrão para apps criados em 2026): host ``graph.facebook.com``, token de
  "Business Integration System User". O vídeo sobe direto do arquivo (upload retomável em
  ``rupload.facebook.com``), sem precisar de link público.
- **Instagram Login** (apps antigos): host ``graph.instagram.com``. O vídeo precisa de link público.

Em qualquer uma, **imagem só entra por link público** (a Meta baixa o arquivo): por isso o robô usa o
endereço "raw" do GitHub do próprio repositório.

Variáveis de ambiente:
  IG_TOKEN          token de acesso (obrigatório; nunca gravar em arquivo)
  IG_USER_ID        id da conta do Instagram (opcional: é descoberto pelo token)
  IG_HOST           graph.facebook.com (padrão) ou graph.instagram.com
  IG_API_VERSAO     versão da Graph API (padrão v26.0)
  IG_BASE_URL       endereço completo da API (só para testes com a API simulada)
  IG_UPLOAD_URL     endereço do upload retomável (só para testes)
  IG_ESPERA_S       intervalo entre consultas do contêiner (padrão 6 s)
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

VERSAO_PADRAO = "v26.0"

# códigos de erro da Graph API que costumam passar sozinhos (vale tentar de novo)
CODIGOS_TRANSITORIOS = {1, 2, 4, 17, 32, 341, 613}


class ErroAPI(Exception):
    """Erro devolvido pela API (ou de rede). ``transitorio`` diz se vale tentar de novo."""

    def __init__(self, status: int, corpo, onde: str):
        self.status = status
        self.corpo = corpo
        self.onde = onde
        erro = corpo.get("error", {}) if isinstance(corpo, dict) else {}
        self.codigo = erro.get("code")
        self.subcodigo = erro.get("error_subcode")
        self.mensagem = erro.get("error_user_msg") or erro.get("message") or str(corpo)[:400]
        self.transitorio = bool(erro.get("is_transient")) or status >= 500 or status == 0 \
            or self.codigo in CODIGOS_TRANSITORIOS
        super().__init__(f"{onde}: HTTP {status} código {self.codigo}/{self.subcodigo}: {self.mensagem}")


class Instagram:
    def __init__(self, token: str | None = None, conta: str | None = None, host: str | None = None,
                 versao: str | None = None, base_url: str | None = None, upload_url: str | None = None,
                 espera_entre_consultas: float | None = None, log=print):
        self.token = token or os.environ.get("IG_TOKEN", "")
        if not self.token:
            raise SystemExit("Falta o token: defina IG_TOKEN (segredo do GitHub ou variável de ambiente).")
        self.host = host or os.environ.get("IG_HOST", "graph.facebook.com")
        self.versao = versao or os.environ.get("IG_API_VERSAO", VERSAO_PADRAO)
        self.base = (base_url or os.environ.get("IG_BASE_URL") or f"https://{self.host}/{self.versao}").rstrip("/")
        self.upload_base = (upload_url or os.environ.get("IG_UPLOAD_URL")
                            or f"https://rupload.facebook.com/ig-api-upload/{self.versao}").rstrip("/")
        self.espera = espera_entre_consultas if espera_entre_consultas is not None \
            else float(os.environ.get("IG_ESPERA_S", "6"))
        self.log = log
        self._conta = conta or os.environ.get("IG_USER_ID") or None

    # ------------------------------------------------------------------ HTTP
    def _pedido(self, metodo: str, caminho: str, params: dict | None = None, tentativas: int = 4):
        params = {k: v for k, v in (params or {}).items() if v is not None}
        for k, v in list(params.items()):
            if isinstance(v, (dict, list)):
                params[k] = json.dumps(v, ensure_ascii=False)
            elif isinstance(v, bool):
                params[k] = "true" if v else "false"
        params["access_token"] = self.token
        url = f"{self.base}/{caminho.lstrip('/')}"
        dados = None
        if metodo == "GET":
            url += "?" + urllib.parse.urlencode(params)
        else:
            dados = urllib.parse.urlencode(params).encode()
        onde = f"{metodo} /{caminho.lstrip('/')}"
        espera = 5.0
        for tentativa in range(1, tentativas + 1):
            try:
                req = urllib.request.Request(url, data=dados, method=metodo)
                if dados is not None:
                    req.add_header("Content-Type", "application/x-www-form-urlencoded")
                with urllib.request.urlopen(req, timeout=90) as r:
                    return json.loads(r.read().decode() or "{}")
            except urllib.error.HTTPError as e:
                try:
                    corpo = json.loads(e.read().decode() or "{}")
                except Exception:
                    corpo = {"error": {"message": f"resposta não JSON (HTTP {e.code})"}}
                erro = ErroAPI(e.code, corpo, onde)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                erro = ErroAPI(0, {"error": {"message": f"falha de rede: {e}"}}, onde)
            if not erro.transitorio or tentativa == tentativas:
                raise erro
            self.log(f"  aviso: {erro} — tentando de novo em {espera:.0f} s ({tentativa}/{tentativas})")
            time.sleep(espera)
            espera *= 2
        raise RuntimeError("inalcançável")

    def get(self, caminho, **params):
        return self._pedido("GET", caminho, params)

    def post(self, caminho, **params):
        return self._pedido("POST", caminho, params)

    # ------------------------------------------------------------------ conta
    @property
    def conta(self) -> str:
        if not self._conta:
            self._conta = self.descobrir_conta()
        return self._conta

    def descobrir_conta(self) -> str:
        """Acha o id da conta do Instagram ligada ao token."""
        if "instagram.com" in self.host:
            return str(self.get("me", fields="user_id,username")["user_id"])
        dados = self.get("me/assigned_instagram_accounts").get("data", [])
        if not dados:
            raise SystemExit("O token não tem nenhuma conta do Instagram atribuída. Gere o token de novo "
                             "depois de aceitar o convite de testador no Instagram.")
        if len(dados) > 1:
            self.log(f"  aviso: o token vê {len(dados)} contas; usando a 1ª ({dados[0].get('id')}). "
                     "Defina IG_USER_ID para escolher.")
        return str(dados[0]["id"])

    def perfil(self) -> dict:
        return self.get(self.conta, fields="username,name,followers_count,media_count")

    def cota(self) -> dict:
        """Quantos posts por API já foram feitos nas últimas 24 h e o limite."""
        r = self.get(f"{self.conta}/content_publishing_limit", fields="quota_usage,config")
        d = (r.get("data") or [{}])[0]
        cfg = d.get("config") or {}
        return {"usados": d.get("quota_usage", 0), "limite": cfg.get("quota_total", 50),
                "janela_s": cfg.get("quota_duration", 86400)}

    # ------------------------------------------------------------------ contêineres
    def criar_container(self, **params) -> dict:
        """POST /{conta}/media. Devolve o JSON (id e, no upload retomável, uri)."""
        return self.post(f"{self.conta}/media", **params)

    def enviar_arquivo(self, container_id: str, arquivo: str, uri: str | None = None) -> dict:
        """Upload retomável: manda os bytes do vídeo para o contêiner criado com upload_type=resumable."""
        url = uri or f"{self.upload_base}/{container_id}"
        tamanho = os.path.getsize(arquivo)
        espera = 5.0
        for tentativa in range(1, 5):
            with open(arquivo, "rb") as fh:
                req = urllib.request.Request(url, data=fh.read(), method="POST")
            req.add_header("Authorization", f"OAuth {self.token}")
            req.add_header("offset", "0")
            req.add_header("file_size", str(tamanho))
            req.add_header("Content-Type", "application/octet-stream")
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    return json.loads(r.read().decode() or "{}")
            except urllib.error.HTTPError as e:
                try:
                    corpo = json.loads(e.read().decode() or "{}")
                except Exception:
                    corpo = {"error": {"message": f"resposta não JSON (HTTP {e.code})"}}
                erro = ErroAPI(e.code, corpo, "upload do vídeo")
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                erro = ErroAPI(0, {"error": {"message": f"falha de rede: {e}"}}, "upload do vídeo")
            if not erro.transitorio or tentativa == 4:
                raise erro
            self.log(f"  aviso: {erro} — reenviando em {espera:.0f} s")
            time.sleep(espera)
            espera *= 2
        raise RuntimeError("inalcançável")

    def esperar_pronto(self, container_id: str, limite_s: float = 900) -> dict:
        """Consulta o contêiner até FINISHED. ERROR/EXPIRED viram exceção."""
        t0 = time.time()
        ultimo = None
        while True:
            r = self.get(container_id, fields="status_code,status")
            sc = r.get("status_code")
            if sc != ultimo:
                self.log(f"  contêiner {container_id}: {sc}")
                ultimo = sc
            if sc in ("FINISHED", "PUBLISHED"):
                return r
            if sc in ("ERROR", "EXPIRED"):
                raise ErroAPI(400, {"error": {"message": f"contêiner {sc}: {r.get('status')}"}},
                              f"processamento do contêiner {container_id}")
            if time.time() - t0 > limite_s:
                raise ErroAPI(0, {"error": {"message": f"contêiner ainda {sc} depois de {limite_s:.0f} s"}},
                              f"processamento do contêiner {container_id}")
            time.sleep(self.espera)

    def publicar(self, container_id: str) -> str:
        """POST /{conta}/media_publish. Devolve o id da mídia publicada."""
        return str(self.post(f"{self.conta}/media_publish", creation_id=container_id)["id"])

    def midia(self, media_id: str, campos: str = "id,permalink,shortcode,timestamp,media_type,media_product_type"):
        return self.get(media_id, fields=campos)

    def insights(self, media_id: str, metricas: list[str]) -> dict:
        r = self.get(f"{media_id}/insights", metric=",".join(metricas))
        saida = {}
        for item in r.get("data", []):
            valores = item.get("values") or [{}]
            saida[item.get("name")] = item.get("total_value", {}).get("value", valores[0].get("value"))
        return saida
