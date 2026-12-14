# CHECKPOINT — VivaLeve (youtube-vivaleve-automacao)

Ler junto com o `CLAUDE.md` (que descreve o pipeline em detalhe). Este arquivo guarda **estado, decisões e próximas tarefas**.
Atualizado em 14/12/2026.

## Objetivo
Crescimento orgânico com alcance de quem ainda não conhece a marca: busca/recomendação de receita no YouTube,
Facebook e Instagram (@ebook.com.receitas) → assistir → clicar no link do e-book (ou do site receitas.viverleve.site).
Sem promessa de saúde/emagrecimento, sem métricas ou depoimentos inventados, só imagens licenciadas do prato do horário.

## Estado atual (o que já funciona, sem sessão aberta do Claude)
- Publicação automática por GitHub Actions (`vivaleve-cloud-videos.yml`, dispatcher, heartbeat e watchdog com recuperação).
- Volume variável 6–15/dia replanejado todo dia pelo `seo-review.yml` (`config/volume_plan.json`).
- Shorts 9:16 "relâmpago" + horizontais 16:9 de busca + 1 receita completa grátis/dia.
- Edição viral (gancho no prato pronto, cortes rápidos, legenda palavra a palavra, trilha licenciada).
- Thumbnail exclusiva do canal, títulos no modelo do vídeo com mais views, playlists e legendas `.srt`.
- Facebook (vídeo/carrossel com link clicável + UTM) e Instagram (Reels, carrossel, imagem, Stories).
- Revisão diária de SEO com dados reais do canal: `video-automation/seo/learnings-vivaleve.json` e `RELATORIO-SEO-vivaleve.md`.
- Anti-repetição: ledger por data+horário, clipes dos últimos 3 dias, receitas sem repetir no dia.

## Métricas disponíveis (relatório de 13/12/2026, 115 vídeos públicos)
- Mediana 4,2 views/dia por vídeo; média 28,0 (poucos vídeos puxam quase tudo).
- Melhores: Sorvete de Fruta Congelada (352/dia), Smoothie Bowl de Açaí (4.303 views), saladas "Desse Jeito" (~150/dia),
  café da manhã (tapioca, overnight oats, panqueca: ~100/dia).
- Fracos: títulos "receita prática/rápida", chás, carnes; vários horizontais com 0 views.
- Não disponíveis via API atual: % de não inscritos, CTR de impressões, retenção (exigem YouTube Analytics API, escopo
  `yt-analytics.readonly`, ainda não autorizado), alcance de não seguidores do Instagram/Facebook (Insights não coletado).

## Alterações desta sessão (14/12/2026)
1. **Detecção de virais do próprio canal** (`seo/seo_performance_review.py`): o relatório diário agora grava
   `outliers` (vídeos ≥2× a mediana de views/dia; ≥5× = "prioritario"; piso de mediana 1,0 e mínimo de 20 views),
   `format_scores` (Shorts × horizontais, pelo `#Shorts` no título/descrição/tags) e `category_scores`
   (tipo de prato pela mesma regra das playlists de `cloud/youtube_extras.py`), com recomendações e tabelas no relatório.
   `fetch_videos` passa a pedir `contentDetails` (mesmo custo de cota: 1 unidade por lote de 50).
2. **Termos virais limpos**: hashtags/menções (nomes de criadores como `#camilabeatriz`) não viram termo, e cada canal
   conta uma vez por termo (a série "Manual básico do jovem de 18 anos" sozinha não vira tendência).
   `viral_references` passa a guardar o nome do canal.
3. **Dado do canal pesa contra a moda**: `generate_slideshow.load_priority_terms` soma `weak_terms` (negativos) aos
   termos virais/boost — ex.: "leite" (viral lá fora, −1,0 aqui) deixa de puxar a escolha de receitas.
4. Testes novos: `video-automation/tests/test_viral_detection.py`. Suíte completa: 216 testes OK.

## Decisões
- Limiares 2×/5× da mediana são parâmetros iniciais; calibrar quando houver 30+ dias de dados.
- Pontuação editorial 0–100 do briefing **não** foi ligada como bloqueio de publicação: sem retenção/CTR reais ela seria
  palpite e poderia derrubar horários. Os sinais reais (views/dia por termo, formato, tipo de prato) já guiam a escolha.
- Horários, quantidade e identidade visual mantidos (só o `volume_plan` decide volume, como já autorizado).

## Pendências / próximas tarefas
1. Ler `format_scores`/`category_scores`/`outliers` no próximo relatório (após o `seo-review.yml` de 14/12) e, se os
   Shorts seguirem muito acima, propor mudar a proporção 2 Shorts : 1 horizontal (precisa de autorização).
2. Autorizar YouTube Analytics (`yt-analytics.readonly`) para medir não inscritos, CTR e retenção por vídeo.
3. Coletar Insights do Instagram/Facebook (alcance de não seguidores, compartilhamentos, salvamentos) com o token atual.
4. Usar `category_scores` na escolha de receitas (hoje só termos), depois de alguns dias de dados.
5. Cron de recuperação a cada 30 min com `scripts/next_due_slot.py` (pendência antiga do CLAUDE.md).

## Autorizações existentes
- Publicação pública automática no YouTube/Facebook/Instagram pelos workflows (segredos no GitHub).
- Fluxo: branch → commit → dry-run → PR → merge squash no `main`. Nunca publicar em teste.
