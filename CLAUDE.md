# Canal 3 — VivaLeve (youtube-vivaleve-automacao)

Instruções para o Claude Code neste repositório. O modelo de referência é o canal
Instagram (`youtube-instagram-automacao`): copie de lá o **padrão** (post automático,
thumbnails, SEO), mas com o **estilo e as regras deste canal**. Não mexer nos outros repositórios daqui.

## O canal
- YouTube: "VivaLeve" (`UCY3xA7DHiiD-8gTeVAcWNgg`). Receitas leves, vídeo horizontal 16:9 (~35 s).
- Objetivo: busca por receita → assistir → clicar no link da descrição.
- Horários: agenda por data em `video-automation/config/schedule.json` (`cloud/schedule_config.py`). Até 05/12: 6/dia (08:00 11:00 14:00 16:30 17:00 20:00).
  Escalada: a partir de 06/12, 10/dia (3 normais + 7 Shorts, 07:00–20:30 intercalados); a partir de 13/12, 15/dia (5 + 10, 07:00–21:00).
  **Volume variável (desde 13/12/2026):** `config/volume_plan.json` (`cloud/volume_plan.py`) define quantos vídeos cada data publica
  (6, 8, 10, 12 ou 15, nunca igual ao dia anterior; horários 07:00–21:00 de hora em hora, 2 Shorts por horizontal, receita completa perto das 14:00).
  O `seo-review.yml` roda todo dia, mede as visualizações/dia de cada lote diário por quantidade e replaneja os 7 dias seguintes
  (testa até cada quantidade ter 3 dias medidos; depois usa mais a melhor). Hoje e o passado nunca são reescritos. Datas fora do plano usam `schedule.json`.
  Mudar volume = editar `schedules` no JSON (vale da meia-noite da data `from`). O horário devido sai de `scripts/next_due_slot.py`.
- Catálogo de receitas é **privado**: vem do repositório `marketingdigitalmkt24-code/emagrecer-vivaleve`
  (checkout em `private-source/`, secret `VIVALEVE_SOURCE_TOKEN`). `video-automation/data/recipes.json` está no `.gitignore` — nunca commitar.
- Catálogos extras no repo privado, em `video-automation/data/extra/`: `colecao-1000.json` (Coleção 1.000 Receitas) e
  `sucos-naturais.json` (152 sucos), gerados por `video-automation/scripts/import_ebook_pdf.py` a partir dos PDFs.
  `generate_slideshow.load_recipes()` mistura tudo (71 + 1.000 + 152) num rodízio estável. O "Guia de Sucos Detox" ficou de fora
  (sem modo de preparo e com promessas de saúde). Nunca commitar os PDFs nem os JSONs aqui.

## Pipeline (o que já funciona)
| Etapa | Arquivo |
|---|---|
| Receita do horário e vídeo | `video-automation/cloud/generate_slideshow.py` (rotação, legendas, voz `pt-BR-FranciscaNeural`) |
| Sem repetir visual | `cloud/recent_clips.py` lê os metadados arquivados (últimos 3 dias) e Mixkit/Pixabay pulam clipes/fotos já usados |
| Imagens em movimento licenciadas | `video_clips.py`, `mixkit_clips.py`, `pixabay_clips.py`, `internet_archive_clips.py`, `pexels_clips.py`, `cookcut_free.py` |
| Virais de referência | `cloud/trend_discovery.py` (reaproveita `viral_references` da revisão diária de SEO enquanto tiver < 36 h, sem gastar cota; só sem essa lista faz 2 buscas: 1 termo amplo alternado + ingrediente) → gancho do título/narração do Short (`title_style.viral_hook`); o relatório de SEO grava `viral_terms` da semana, que com `boost_terms` priorizam a escolha de receitas (`select_recipe_for_slot` com pares exclusivos por horário, sem repetir no dia) |
| Pesquisa de busca (YouTube Agent Skill) | `video-automation/affiliate/youtube_agent_research.py` (perfil VivaLeve em `CHANNEL_PROFILES`) |
| Prévia de criação (cartelas sobre o vídeo) | `cloud/recipe_preview.py`: abertura (nome + selo) → ingredientes (só nomes) → preparo (só verbos) → "receita completa no e-book" |
| Receita "completa" grátis | `cloud/recipe_story.py` depois da filmagem principal: busca 2 outros ingredientes da receita (vídeo do Pixabay; sem vídeo, foto) e o prato pronto no fim (foto do Pixabay `"<ingrediente> <prato>"`; sem ela, termina no melhor clipe; Openverse desligado, ver "Qualidade das imagens"). Tudo passa por `pixabay_clips.matches_recipe` (sem ingrediente/prato que a receita não leva). Cenas intercaladas, prato pronto por último (abre o gancho e fecha o vídeo) |
| Qualidade das imagens | Openverse desligado no prato pronto (`VIVALEVE_OPENVERSE_DISH=true` religa, só fotografia, sem rawpixel): trazia gravuras/fotos antigas com cara de serralheria (19/12/2026). `pixabay_clips.REJECT_CONTEXT` recusa ferramentas, metal, oficina, gravura/ilustração, colheita; fotos do Pixabay com < 15 curtidas (`MIN_PHOTO_LIKES`) só entram se faltar opção |
| Sem vídeo licenciado do prato | fotos do prato/ingredientes do Pixabay com zoom lento (`pixabay_clips.find_pixabay_food_photos`, `visual_mode=licensed_photos`) |
| Sem vídeo nem foto | `cloud/motion_scenes.py`: cenas animadas originais (nunca outro prato), `visual_mode=original_motion_scenes` |
| Thumbnail | `cloud/generate_thumbnail.py` (quadro limpo da filmagem, sem legenda/cartela, o mais nítido) → `cloud/vivaleve_thumbnail_style.py` |
| Short em tela cheia 9:16 (formato principal) | `config/schedule.json` `vertical_slots` [1,3,4,6] (08:00, 14:00, 16:30, 20:00): `generate_slideshow` renderiza 1080x1920 (filmagem cortada em tela cheia, `recipe_preview.build_vertical_overlays`, legendas acima da UI do Shorts), narração curta `build_short_narration` ("link no perfil do canal"). 11:00 e 17:00 seguem horizontais para busca. `make_short.py` (Short derivado com tarja) fica desligado (`shorts_slots` vazio) |
| Formato do Short | `schedule.json` `short_style`: `relampago` (padrão, modelo do Short "Smoothie Bowl de Açaí" com 4.256 views: 7–10 s, direto na ação, sem cartelas, só legenda curta, clipes ordenados para terminar no prato pronto, narração `sales_copy.lightning_narration`) ou `classico` (cartelas + narração longa) |
| Edição viral (grátis) | `cloud/viral_edit.py`: vídeo abre no prato pronto com gancho grande, cortes rápidos (1 s no Short, 2,4 s no horizontal) com zoom, legenda palavra por palavra (ASS, Poppins, palavra ativa dourada), trilha animada da Mixkit (licença gratuita, `music_credit` no metadado; sem música se o site falhar) e fim "SALVA ESSA RECEITA". Narração relâmpago abre com gancho falado (`sales_copy.spoken_hook`). Pixabay prioriza ação (despejar, bater, mãos) e, no Short, vídeo gravado em pé; pune textura/close parado (`pixabay_clips.clip_score`). Capa do Instagram com faixa de gancho e selo "SALVA PRA DEPOIS" |
| Títulos | `cloud/title_style.py`: Title Case + emoji do prato + "Com <ingredientes>" (Short e horizontal; sem ingrediente extra, "Receita Fácil") + `| VivaLeve`. Os horizontais "Receita Fácil e Rápida" tiveram 0 views (relatório 11/12/2026); modelo: "Smoothie Bowl de Açaí 🍓 Com Frutas, Chia e Granola" (4.256 views). Evitar "prática/leve/saudável" (abaixo da média no relatório de SEO) |
| Facebook (Página) | `cloud/publish_facebook.py` depois do YouTube: vídeo da Página com post (link clicável, `utm_source=facebook`); Short usa a versão `-facebook.mp4` (narração/cartela "clique no link da descrição"); registro `facebook-uploaded-…` (teste: `facebook-test-…`); segredos `FACEBOOK_PAGE_ID`/`FACEBOOK_PAGE_TOKEN`; input `facebook_only` publica só no Facebook (teste). Falha no Facebook nunca derruba o YouTube |
| Instagram (@ebook.com.receitas, antes @ebook.vivaleve) | `cloud/publish_instagram.py` por último (depois do Facebook), mesmo segredo `FACEBOOK_PAGE_TOKEN` (precisa de `instagram_basic` + `instagram_content_publish`). Cada horário vira 1 post, intercalando formatos (`instagram_content.instagram_format`): Shorts → Reels (`-instagram.mp4`, "link na bio", envio direto em rupload.facebook.com); receita completa → carrossel com a receita; vídeos normais → alterna carrossel (capa, nomes dos ingredientes, resultado, e-book) e imagem única 1080x1350. Imagens vão ao Instagram pela CDN de uma foto não publicada da Página (apagada depois). Legenda com SEO (palavra-chave na 1ª linha, "como fazer…", 5 hashtags, sem link: "link na bio"). Registro `instagram-uploaded-…` (teste: `instagram-test-…`); input `instagram_only` publica só no Instagram (teste). Falha no Instagram nunca derruba YouTube/Facebook. Limite temporário ("request limit", código 4/2207051) → espera 2 e 6 min e tenta de novo (`with_rate_limit_retry`); status do processamento conferido com espera crescente (5→60 s); log `INSTAGRAM_QUOTA: X de 100`. **Stories** (4–5/dia, `instagram_content.story_plan`): Reels da manhã, do meio e da noite viram Story em vídeo; a receita completa vira arte "Receita completa grátis"; um horário normal depois dela vira arte "+1.000 receitas no e-book"; artes 1080x1920 com "LINK NA BIO" (API não tem figurinha de link). Post e Story são independentes; registro `instagram-story-uploaded-…` (teste `instagram-story-test-…`, input `instagram_story_only`) |
| Instagram 22 posts/dia (extras) | `cloud/instagram_extra.py` + `vivaleve-instagram-extra.yml` (disparado pelo `vivaleve-heartbeat.yml` a cada 5 min quando há extra devido — o cron do GitHub quase não dispara nesta conta; cron :13/:43 fica de reforço; 1 extra por execução, recupera até 180 min): completa o dia até `config/instagram_extra.json` `daily_target` (22) com posts só do Instagram nas meias horas livres 07:00–22:30, formato que equilibra Reels/carrossel/imagem e não repete o post anterior. Receita própria (rodízio separado, nunca a do canal no dia), só mídia licenciada da receita (sem mídia, pula a receita). Registro `instagram-extra-uploaded-<data>-x<NN>-…`; `plan --date` mostra a agenda; PR roda dry-run dos 3 formatos. **Reels de teste** (trial reels, API desde 12/2025): `trial_reels: alternate` intercala teste/normal entre os Reels do dia (canal + extras, `instagram_extra.trial_reel`), `trial_params` `SS_PERFORMANCE` (Instagram promove sozinho o que for bem); conta sem o recurso → publica normal (`INSTAGRAM_TRIAL_UNAVAILABLE`); ledger guarda `trial_reel` para comparar |
| Receita completa gratuita (1/dia) | `config/open_recipes.json` (60 receitas originais, fora dos e-books, públicas), horário `open_recipe_slots` (14:30 / 14:00): vídeo normal com narração e cartelas de ingredientes/passos (`open_recipe_cards.py`, `sales_copy.open_recipe_narration`), título "Receita Completa", descrição com a receita escrita; no Facebook vira post com carrossel de imagens (`facebook_images`) e link clicável. `is_publication_eligible` só permite receita completa de id `open-` |
| Playlists + legenda pesquisável | `cloud/youtube_extras.py` depois do upload público: playlist temática por tipo de prato (Saladas, Sucos, Café da Manhã, Sopas, Lanches, Sobremesas, Almoço e Jantar; receita completa também em "Receitas Completas Grátis") e o `.srt` enviado como faixa de legenda pt-BR (só nos horizontais: custa 400 unidades de cota). Liga só com o segredo `YOUTUBE_MANAGE_REFRESH_TOKEN` (escopo `youtube.force-ssl`) + opcionais `YOUTUBE_MANAGE_CLIENT_ID`/`_SECRET`, gerados só pelo navegador (`docs/youtube-playlists-legendas.md`); teste: workflow `vivaleve-test-playlist-access.yml`; falha só avisa |
| Site de receitas (GitHub Pages, https://receitas.viverleve.site) | `video-automation/site/build_site.py` + `vivaleve-site-pages.yml` (push, diário 06:41, manual): uma página por receita aberta com schema.org Recipe/VideoObject, vídeo do canal embutido (título começa com o nome da receita), botões do e-book `utm_source=github_pages&utm_campaign=<receita>`, sitemap/robots. Pages precisa estar com Source = GitHub Actions |
| Upload | `cloud/publish_youtube_private.py`; registro em `archive_github_release.py` (ledger no repo privado, tag `vivaleve-archive-AAAA-MM`) |
| Agenda | `.github/workflows/vivaleve-cloud-videos.yml` (crons por horário, 60 min de tolerância) |
| Monitor | `vivaleve-publication-watchdog.yml` + `video-automation/monitor/channel.json` (recupera até 240 min) |
| SEO contínuo | `seo-review.yml` → `video-automation/seo/learnings-vivaleve.json` |

### Estilo da thumbnail (exclusivo deste canal)
Prato em tela cheia (cores realçadas), sombra verde à esquerda, **nome da receita tirado do título** em Bitter Black
(creme, última linha dourada), selo redondo com benefício lido do título (FIT, SEM AÇÚCAR, AIRFRYER, CREMOSA, "30 MIN"…; padrão "FÁCIL"),
chip "VivaLeve" com folha, chips "COM: <até 3 ingredientes>" e faixa "RECEITA COMPLETA". Não usar o roxo do Instagram nem o laranja da Shopee.

### Instagram nas descrições
Perfil: https://www.instagram.com/ebook.com.receitas/ (`sales_copy.INSTAGRAM_URL`/`INSTAGRAM_HANDLE`, único lugar do nome; o perfil já foi renomeado uma vez).
`sales_copy.instagram_follow_line()` entra antes das hashtags nas descrições do YouTube (normal, Short, receita completa) e do Facebook.

### SEO deste canal
Título: ver `title_style.py` (nome + emoji + gancho + `| VivaLeve`). **Sem promessa de saúde/emagrecimento.**
Descrição: link na 1ª linha, palavra-chave na 2ª, link repetido no fim, até 4 hashtags. No vídeo normal o link é a página do e-book da receita
(`sales_copy.EBOOK_PAGES`: colecao-1000-receitas → https://viverleve.site/ebooks/colecao-1000-receitas.html, sucos-naturais → …/sucos-naturais.html, `utm_campaign=<e-book>`;
receita completa grátis → Coleção; outros → site). O log mostra `DESCRIPTION_LINK: … status=`. Shorts seguem com o site. Tags do autocomplete filtradas.

### Regras que não podem quebrar
1. Um vídeo por data+horário (ledger `already_published`).
2. Imagens sempre do prato/ingredientes da receita do horário, com licença verificada; nunca imagem de outro prato.
3. Fontes em `cloud/fonts/` são OFL — manter as licenças.

## Como testar (nunca publicar em teste)
- `python -m unittest discover -s video-automation/tests -v` (catálogo privado não é necessário para os testes de thumbnail/SEO).
- Workflow sem enviar ao YouTube: `gh workflow run vivaleve-cloud-videos.yml --ref <branch> -f slot=<1-6> -f date=<AAAA-MM-DD> -f dry_run=true -f publish_public=false`
  (procure `THUMBNAIL_CREATED`, `VIDEO_VALIDATED` e `DRY RUN OK` no log).

## Fluxo de trabalho
Branch → commit → dry-run → PR → merge squash no `main`. Outras sessões commitam aqui: `git fetch` + rebase antes do PR.

## Problemas conhecidos / pendências
- Cota do YouTube: 10.000 unidades/dia (zera à meia-noite do Pacífico = 05:00 em Brasília). Em 12/12/2026 a legenda em todo vídeo + buscas de virais por vídeo esgotaram a cota às 20:00 (2 horários perdidos); por isso legenda só nos horizontais e virais da lista diária.
- Feito (dez/2026): cenas animadas originais quando falta imagem licenciada; `defaultLanguage`/`defaultAudioLanguage = pt-BR`
  e `notifySubscribers` em uploads públicos; gatilho de teste único `ONE_TIME_1945_TEST` removido.
- Narração e descrição continuam sem nomes de ingredientes/quantidades (teaser); os nomes aparecem só nas cartelas e na thumbnail.
- `PEXELS_API_KEY` está vazia (Pexels pausou novas chaves). Pixabay usa `PIXABAY_API_KEY` (ou `PIXABAY_VIDEO_API_KEY`/`PIXABAY_IMAGE_API_KEY`); sem chave, cai nas cenas originais.
- O link do site precisa estar no perfil do canal (YouTube Studio → Personalização → Links): os Shorts mandam para lá.
- Pendente: cron de recuperação a cada 30 min com `next_due_slot.py` (hoje o relógio é o `vivaleve-heartbeat.yml` + watchdog).
