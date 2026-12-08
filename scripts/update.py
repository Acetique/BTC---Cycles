name: Actualiser Bitcoin Cycles
on:
  workflow_dispatch:
  schedule:
    - cron: '23 8,16 * * *'
permissions:
  contents: write
  pages: write
  id-token: write
concurrency: bitcoin-pages
jobs:
  update:
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deploy.outputs.page_url }}
    steps:
      - uses: actions/checkout@v4
      - name: Recuperer les donnees
        id: fetch
        continue-on-error: true
        run: python3 scripts/update.py
      - name: Publier les donnees disponibles
        run: |
          git config user.name 'github-actions[bot]'
          git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
          git add data/
          git diff --cached --quiet || (git commit -m 'Actualiser BTC' && git push)
          mkdir -p public
          cp index.html public/
          cp -r data public/
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: public
      - uses: actions/deploy-pages@v4
        id: deploy
      - name: Signaler les erreurs
        if: steps.fetch.outcome == 'failure'
        run: exit 1
