# Publicador do Instagram · IA Sem Limites

Robô que publica no **@iaprofundada** os posts aprovados da fila, no horário marcado, pela API oficial da Meta.
Roda de graça no GitHub Actions. **Nada vai ao ar sem `"aprovado": true` no `post.json`.**

Versão 1 · 15/12/2026 · testado de ponta a ponta contra uma API simulada (`publicacao/testes/testar.py`).
Ainda não falou com a Meta de verdade: falta o token (ver "Configuração").

## Publicação pelo Buffer (desde 17/12/2026)

O caminho do app da Meta (segredo `IG_TOKEN`) não foi adiante. Quem publica agora é o **Buffer**
(plano grátis), com o @iaprofundada conectado nele e o Claude agendando pelo conector do Buffer.

1. O post entra na fila com `"aprovado": false` e só muda com o ok do Gabriel (`publicar.py aprovar ID`).
2. `python publicacao/buffer.py --aprovados` monta, para cada post aprovado, o pacote no formato do
   `create_post` do Buffer: `dueAt` com fuso de Brasília, legenda, `metadata.instagram`
   (reel ou post, Trial Reel quando houver) e os links públicos da mídia neste repositório,
   presos ao commit.
3. O Claude sobe cada mídia com `upload_asset` (o Buffer baixa pelo link) e cria o post com
   `create_post` (`schedulingType: automatic`, `mode: customScheduled`). Dá para editar ou apagar
   no Buffer até o horário.

Limites do Buffer grátis: 10 posts agendados por canal de cada vez; Reels com áudio de até 128 kbps
(os da fila estão em ~115 kbps); capa do Reels só por quadro do vídeo (`thumb_offset_ms`).
O workflow "Publicar no Instagram" ficou só com a rodada manual, para não postar em dobro.

## Como funciona

1. **Produção.** O Claude produz a peça (Reels, carrossel, imagem ou story) e põe na fila com `enfileirar.py`.
   O post entra com `"aprovado": false`.
2. **Aprovação.** O Gabriel olha e aprova (ou pede ajuste). Só então o Claude roda `aprovar <id>`.
3. **Publicação.** A cada 15 minutos o GitHub roda `publicar.py vencidos`: publica os aprovados cujo horário chegou
   (no máximo 2 por rodada). Post com mais de 6 h de atraso **não** sai sozinho: fica marcado como falha para alguém decidir.
4. **Registro.** O post publicado vai para `publicados/<id>/resultado.json` (com o link) e ganha uma linha em
   `publicados/historico.jsonl`. O vídeo é apagado de `publicados/` para o repositório não crescer à toa.
5. **Métricas.** Todo dia às 9h (Brasília) o robô grava `metricas/metricas.csv` com alcance, curtidas, comentários,
   salvamentos, envios e **envios por alcance** (o sinal nº 1 para conta nova).

Para parar tudo sem mexer em nada: crie o arquivo `fila/PAUSAR`. Para voltar: apague o arquivo.

## Pastas

```
fila/<AAAA-MM-DD-HHMM-slug>/   post.json + mídia (video.mp4, capa.jpg, 01.jpg...) + legenda.txt
publicados/<id>/               resultado.json (id na Meta, link) depois de publicar
publicados/historico.jsonl     uma linha por post publicado
metricas/metricas.csv          métricas dos últimos 30 dias (atualiza todo dia)
publicacao/                    código (só biblioteca padrão do Python; ffmpeg e Pillow só no enfileirar)
.github/workflows/             publicar.yml (a cada 15 min) e metricas.yml (todo dia)
```

## Configuração (uma vez só)

### 1. Meta (app de desenvolvedor, grátis)

Apps novos não usam mais o "Instagram Login" antigo: o caminho atual é o **Login unificado** (graph.facebook.com),
com o app dentro de um portfólio empresarial. Não precisa de Página do Facebook.

1. Em developers.facebook.com, criar um app (tipo Empresa) ligado a um portfólio empresarial do Gabriel.
2. Use cases > **Manage messaging & content on Instagram** > Customize > **API setup with Unified login** (em português os nomes aparecem traduzidos).
3. Passo 1: criar uma configuração com as permissões `instagram_basic`, `instagram_content_publish`,
   `instagram_manage_insights` e `instagram_manage_comments`.
4. Passo 2: **Adicionar conta** e convidar o @iaprofundada como testador. Aceitar no instagram.com (no navegador):
   Configurações > Permissões do site > Apps e sites > Convites de testador.
5. **Gerar token.** Ele aparece uma vez só: copie direto para o segredo do GitHub (passo 2 abaixo), sem salvar em arquivo.

Para usar só na própria conta, o Acesso Padrão basta (não precisa de Revisão do app).

### 2. GitHub

1. Repositório **público** (a Meta baixa as imagens e capas por link público; o vídeo vai por upload direto).
   O token nunca fica no repositório, só nos segredos.
2. Settings > Secrets and variables > Actions > **New repository secret**:
   - `IG_TOKEN`: o token gerado na Meta.
   - `IG_USER_ID`: o id da conta do Instagram (opcional; o robô descobre sozinho pelo token).
3. Actions > "Publicar no Instagram" > Run workflow com o comando `conta`. Deve mostrar @iaprofundada e a cota de 24 h.
4. Antes do primeiro post real: rodar `conferir <id>` (cria o post na Meta sem publicar) e conferir se fica `FINISHED`.

## Comandos

Rodar da raiz do repositório:

```
python publicacao/publicar.py listar              fila e estado de cada post
python publicacao/publicar.py ensaio [ID...]      confere tudo e mostra o que seria enviado (sem internet)
python publicacao/publicar.py conta               confere o token: conta, seguidores e cota de 24 h
python publicacao/publicar.py conferir ID         cria o post na Meta e espera ficar pronto, SEM publicar
python publicacao/publicar.py publicar ID         publica agora um post aprovado
python publicacao/publicar.py vencidos            publica os aprovados cujo horário chegou (o robô usa este)
python publicacao/publicar.py aprovar ID          marca como aprovado (só com o ok do Gabriel)

python publicacao/enfileirar.py reels --quando "2026-12-17 19:00" --slug mesma-ia \
    --video peca.mp4 --capa capa.jpg --legenda legenda.txt --audio "IA Sem Limites · Mesma IA"
python publicacao/enfileirar.py carrossel --quando "2026-12-18 19:00" --slug golpe \
    --imagens 01.jpg 02.jpg ... --legenda legenda.txt
    (--teste SS_PERFORMANCE = Trial Reel · --sem-feed · --ia = rótulo de IA · --colab @a @b)

python publicacao/metricas.py --dias 30          grava metricas/metricas.csv
python publicacao/testes/testar.py               teste de ponta a ponta com a API simulada
```

No GitHub, os mesmos comandos rodam em Actions > "Publicar no Instagram" > Run workflow
(aceita `vencidos`, `conta`, `ensaio`, `listar`, `conferir <id>` e `publicar <id>`; qualquer outra coisa é recusada).

## O post.json

```jsonc
{
  "id": "2026-12-17-1900-mesma-ia",
  "tipo": "reels",                         // reels | carrossel | imagem | story
  "quando": "2026-12-17T19:00:00-03:00",   // horário de Brasília
  "aprovado": false,                       // só o ok do Gabriel muda isto
  "midia": ["video.mp4"],                  // carrossel: até 10 imagens/vídeos, na ordem
  "capa": "capa.jpg",                      // Reels: capa própria (senão usa thumb_offset_ms)
  "legenda_arquivo": "legenda.txt",
  "opcoes": {
    "share_to_feed": true,                 // Reels também na grade
    "audio_name": "IA Sem Limites · Mesma IA",
    "teste": null,                         // Trial Reel: "MANUAL" ou "SS_PERFORMANCE"
    "ia": false,                           // rótulo "feito com IA"
    "colaboradores": []                    // até 3 @ convidados para collab
  },
  "notas": "texto livre"
}
```

Se o conteúdo do post mudar depois de criado na Meta (legenda, mídia, opções), o robô percebe pela impressão digital
e cria um contêiner novo. Se o contêiner já tiver sido publicado, ele só registra e não publica de novo.

## Regras da Meta que o robô confere antes de enviar

- **Reels:** MP4 com `moov` no início, H.264/HEVC 4:2:0, 23 a 60 qps, até 1920 de largura, até 25 Mbps,
  áudio AAC até 48 kHz e 128 kbps, de 3 s a 15 min, até 300 MB (e até 95 MB aqui, por causa do GitHub).
  O `enfileirar.py` recodifica o que fugir disso (H.264 high, CRF 17, teto 14 Mbps, AAC 128k, faststart).
- **Imagens:** só JPEG, até 8 MB, largura 320 a 1440, proporção 4:5 a 1,91:1, sRGB. O `enfileirar.py` converte para 1080x1350.
- **Story em vídeo:** 3 a 60 s, até 100 MB.
- **Legenda:** até 2.200 caracteres, 30 hashtags e 20 menções (regra do projeto: 0 a 3 hashtags; o ensaio avisa).
- **Cota:** a Meta limita os posts por 24 h (o endpoint informa 50); o robô confere antes de cada post.
- **O que a API não faz:** agendar do lado da Meta (por isso o robô), figurinhas, música em carrossel, enquetes de story.

## Segurança

- Token só em segredo do GitHub (`IG_TOKEN`) ou variável de ambiente. Nunca em arquivo, legenda ou commit.
- O workflow só aceita os comandos da lista acima; texto livre não chega ao shell.
- Uma rodada por vez (`concurrency`), então não há post em dobro.
- Se o token vencer, a rodada diária de métricas falha e o GitHub manda e-mail: é o aviso para gerar outro.

## Limites conhecidos

- O GitHub pode atrasar o agendamento alguns minutos em horário de pico (o post sai entre :04 e :20, por exemplo).
- Cada Reels soma ~50 MB ao histórico do git. O GitHub recomenda repositório abaixo de 1 GB (~20 Reels).
  Antes disso: limpar o histórico ou mover os vídeos para Releases.
- O ambiente do Claude não alcança os servidores da Meta; por isso quem publica é o GitHub Actions.
- Enquanto o segredo `IG_TOKEN` não existir, as rodadas agendadas só avisam "Robô em espera" e terminam sem erro.
- Em repositório público, o GitHub desliga os agendamentos depois de 60 dias sem nenhum commit. O robô faz commit a cada post
  e a cada dia de métricas, então isso só acontece se a conta ficar parada.
