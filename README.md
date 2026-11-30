# VivaLeve — automação de vídeos

Este repositório público contém exclusivamente o código e os workflows de geração de vídeos do canal VivaLeve. O site, catálogo integral de receitas, credenciais, tokens, vídeos renderizados e arquivos de publicação permanecem fora deste repositório.

## Rotina

- Geração horizontal 16:9 (1920×1080), com narração pt-BR, legendas sincronizadas, thumbnail, SEO e busca de referências.
- Execuções agendadas: **08h, 11h, 14h, 17h e 20h**, todos os dias (`America/Sao_Paulo`; cron UTC 11h, 14h, 17h, 20h e 23h). São cinco vídeos por dia.
- Execuções manuais começam em dry-run e não publicam. Para upload privado, desmarque dry-run e mantenha publicação pública desmarcada. A publicação pública manual exige autorização explícita.
- O agendamento publica automaticamente após passar por todas as validações.

## Secrets necessários

Configure em Settings → Secrets and variables → Actions:

1. `VIVALEVE_SOURCE_TOKEN`: fine-grained PAT com acesso **Contents: Read and write** somente ao repositório privado `marketingdigitalmkt24-code/emagrecer-vivaleve`. É usado para buscar apenas `video-automation/data/recipes.json` e gravar o arquivo/ledger de vídeos em Releases privados no repositório original.
2. `YOUTUBE_UPLOAD_ENABLED`: `true`.
3. `YOUTUBE_CLIENT_ID`.
4. `YOUTUBE_CLIENT_SECRET`.
5. `YOUTUBE_REFRESH_TOKEN`.
6. `PEXELS_API_KEY` (opcional; habilita a fonte gratuita do Pexels).

Não coloque valores de secrets em arquivos deste repositório. O canal está fixado no código como `UCY3xA7DHiiD-8gTeVAcWNgg`; o upload falha se o OAuth apontar para outro canal.

## Primeiro teste

Execute Actions → “VivaLeve — automação de vídeos” → Run workflow, mantenha `dry_run=true` e `publish_public=false`. Isso gera e valida o vídeo sem enviar ao YouTube. Depois de validar o resultado, um upload privado pode ser autorizado manualmente; o agendamento diário mantém publicação pública automática.

## Segurança

O catálogo completo nunca é copiado para o branch público. O workflow faz sparse checkout somente do arquivo de receitas para o runner efêmero e não publica artifacts de vídeo no repositório público. Os vídeos e o ledger ficam no Release privado do repositório original.
