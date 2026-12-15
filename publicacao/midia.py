"""Confere e prepara vídeos e imagens para as especificações da API do Instagram.

Especificações (documentação da Meta, IG User Media, consultada em 15/12/2026):
- Reels: MP4/MOV com moov no início, H.264 ou HEVC, 4:2:0, 23–60 fps, largura <= 1920, vídeo <= 25 Mbps,
  áudio AAC <= 48 kHz (128 kbps), 3 s a 15 min, <= 300 MB.
- Story em vídeo: mesmas regras, 3 a 60 s, <= 100 MB.
- Imagem (feed e carrossel): só JPEG, <= 8 MB, largura 320–1440, proporção entre 4:5 e 1,91:1, sRGB.
- Capa do Reels: JPEG <= 8 MB, 9:16 recomendado.
Regra do projeto: arquivo <= 95 MB (o GitHub recusa arquivo acima de 100 MB).
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess

LIMITE_GITHUB = 95 * 1024 * 1024


def tem_ffprobe() -> bool:
    return shutil.which("ffprobe") is not None


def sondar_video(caminho: str) -> dict:
    """Lê codec, tamanho, fps, duração e bitrates com o ffprobe."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", caminho],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), {})
    num, _, den = (v.get("r_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {
        "vcodec": v.get("codec_name"), "largura": int(v.get("width") or 0), "altura": int(v.get("height") or 0),
        "pix_fmt": v.get("pix_fmt"), "fps": fps, "vbitrate": int(v.get("bit_rate") or 0),
        "acodec": a.get("codec_name"), "ataxa": int(a.get("sample_rate") or 0), "abitrate": int(a.get("bit_rate") or 0),
        "duracao": float(d["format"].get("duration") or 0), "bytes": int(d["format"].get("size") or 0),
        "cores": v.get("color_primaries"),
    }


def moov_no_inicio(caminho: str) -> bool:
    """True se o átomo moov vem antes do mdat (o que o "+faststart" do ffmpeg garante)."""
    with open(caminho, "rb") as fh:
        pos = 0
        tam_total = os.path.getsize(caminho)
        while pos < tam_total:
            fh.seek(pos)
            cab = fh.read(16)
            if len(cab) < 8:
                return False
            tam, tipo = struct.unpack(">I4s", cab[:8])
            if tam == 1:
                tam = struct.unpack(">Q", cab[8:16])[0]
            elif tam == 0:
                tam = tam_total - pos
            if tipo == b"moov":
                return True
            if tipo == b"mdat":
                return False
            pos += tam
    return False


def problemas_video(caminho: str, tipo: str) -> list[str]:
    """Lista o que impede (ou arrisca) a publicação deste vídeo. Lista vazia = ok."""
    erros = []
    tam = os.path.getsize(caminho)
    if tam > LIMITE_GITHUB:
        erros.append(f"{tam / 2**20:.0f} MB: acima de 95 MB (o GitHub recusa >100 MB); rode preparar")
    if not tem_ffprobe():
        return erros
    p = sondar_video(caminho)
    dur_max = 60 if tipo in ("story", "carrossel") else 15 * 60
    if p["vcodec"] not in ("h264", "hevc"):
        erros.append(f"codec de vídeo {p['vcodec']} (precisa H.264 ou HEVC)")
    if p["pix_fmt"] not in ("yuv420p", "yuvj420p"):
        erros.append(f"pixel {p['pix_fmt']} (precisa 4:2:0)")
    if not 23 <= p["fps"] <= 60:
        erros.append(f"{p['fps']:.2f} fps (precisa 23 a 60)")
    if p["largura"] > 1920:
        erros.append(f"largura {p['largura']} (máx. 1920)")
    if p["vbitrate"] > 25_000_000:
        erros.append(f"vídeo a {p['vbitrate'] / 1e6:.1f} Mbps (máx. 25)")
    if p["acodec"] and p["acodec"] != "aac":
        erros.append(f"áudio {p['acodec']} (precisa AAC)")
    if p["ataxa"] > 48000:
        erros.append(f"áudio a {p['ataxa']} Hz (máx. 48 kHz)")
    if p["abitrate"] > 140_000:
        erros.append(f"áudio a {p['abitrate'] // 1000} kbps (a Meta pede 128)")
    if not 3 <= p["duracao"] <= dur_max:
        erros.append(f"duração {p['duracao']:.1f} s (aceito: 3 a {dur_max} s)")
    if not moov_no_inicio(caminho):
        erros.append("moov no fim do arquivo (precisa +faststart)")
    return erros


def preparar_video(entrada: str, saida: str, crf: int = 17, teto_mbps: float = 14.0) -> dict:
    """Recodifica para o padrão aceito pela Meta, sem mudar tamanho de quadro nem fps.

    CRF 17 com teto de 14 Mbps guarda o grão da textura e fica em ~60 MB para 36 s (a peça 01 sai do
    render com 22 Mbps e 101 MB). Áudio vai para AAC 128 kbps 48 kHz; cores etiquetadas em bt709;
    moov no início; sem lista de edição (a Meta pede "no edit lists")."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", entrada,
           "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", str(crf),
           "-maxrate", f"{teto_mbps}M", "-bufsize", f"{teto_mbps * 2}M", "-pix_fmt", "yuv420p",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", "-use_editlist", "0", saida]
    subprocess.run(cmd, check=True)
    return sondar_video(saida)


def dimensoes_jpeg(caminho: str) -> tuple[int, int] | None:
    """Largura e altura lidas do cabeçalho JPEG (sem bibliotecas). None se não for JPEG."""
    with open(caminho, "rb") as fh:
        if fh.read(2) != b"\xff\xd8":
            return None
        while True:
            b = fh.read(1)
            while b and b != b"\xff":
                b = fh.read(1)
            while b == b"\xff":
                b = fh.read(1)
            if not b:
                return None
            marcador = b[0]
            if marcador in (0xD8, 0x01) or 0xD0 <= marcador <= 0xD7:
                continue
            tam = struct.unpack(">H", fh.read(2))[0]
            if marcador in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                fh.read(1)
                h, w = struct.unpack(">HH", fh.read(4))
                return w, h
            fh.seek(tam - 2, 1)


def problemas_imagem(caminho: str, tipo: str) -> list[str]:
    erros = []
    tam = os.path.getsize(caminho)
    if tam > 8 * 1024 * 1024:
        erros.append(f"{tam / 2**20:.1f} MB (máx. 8 MB)")
    dims = dimensoes_jpeg(caminho)
    if not dims:
        return erros + ["não é JPEG (a API só aceita JPEG)"]
    w, h = dims
    if tipo in ("imagem", "carrossel"):
        if not 320 <= w <= 1440:
            erros.append(f"largura {w} (aceito: 320 a 1440)")
        prop = w / h
        if not 0.8 - 1e-3 <= prop <= 1.91 + 1e-3:
            erros.append(f"proporção {w}x{h} = {prop:.3f} (aceito: 4:5 a 1,91:1)")
    return erros


def preparar_imagem(entrada: str, saida: str, largura: int = 1080, proporcao: tuple[int, int] = (4, 5),
                    qualidade: int = 92) -> tuple[int, int]:
    """Converte para JPEG sRGB sem transparência, cortando ao centro para a proporção pedida."""
    from PIL import Image, ImageCms  # só é preciso do lado de quem produz (não no robô)

    im = Image.open(entrada)
    icc = im.info.get("icc_profile")
    if icc:
        import io
        try:
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                           ImageCms.createProfile("sRGB"), outputMode="RGB")
        except Exception:
            pass
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        fundo = Image.new("RGB", im.size, (255, 255, 255))
        fundo.paste(im, mask=im.split()[-1])
        im = fundo
    im = im.convert("RGB")
    alvo_w, alvo_h = largura, round(largura * proporcao[1] / proporcao[0])
    escala = max(alvo_w / im.width, alvo_h / im.height)
    im = im.resize((round(im.width * escala), round(im.height * escala)), Image.LANCZOS)
    x0, y0 = (im.width - alvo_w) // 2, (im.height - alvo_h) // 2
    im = im.crop((x0, y0, x0 + alvo_w, y0 + alvo_h))
    im.save(saida, "JPEG", quality=qualidade, subsampling=0, optimize=False)
    return alvo_w, alvo_h
