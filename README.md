# aerynOS package explorer

A small search page for the packages in [aerynOS/recipes](https://github.com/aerynOS/recipes).
Type a name, get the version, summary, license, dependencies and the `moss` command to install it.

**This is unofficial.** I'm not part of the aerynOS project and it doesn't run or endorse this site.
Official resources are at [aerynos.com](https://aerynos.com) and [aerynos.dev](https://aerynos.dev).

## How it works

There's no backend. A GitHub Action runs every 4 hours, clones the recipes repo, parses every
`stone.yaml` and reads the stream indexes from cdn.aerynos.dev. It builds the site with that data and
publishes it to GitHub Pages. The generated files are not committed:

- `static/data/packages.json`: the search index
- `static/data/details/<letter>.json`: build scripts, upstreams and sub-package paths, fetched when
  you open a package
- `static/data/channels.json`: which packages, and which versions, the unstable and volatile
  streams have

The site is a static Svelte app that loads those files and searches them in the browser with Fuse.js.
If any step fails (the CDN is down, the recipes clone looks wrong), the job fails and the previous
deployment stays up.

Two things worth knowing:

- Versions shown at the top come from the recipes on `main`, i.e. the volatile stream. Systems follow
  the unstable stream, which is only moved to a new tag after maintainers have checked a build, so a
  recipe can be newer than what `moss` will install. The package page shows both when they differ.
- Categories are guessed from package names and summaries (see `inferCategory` in
  `scripts/generate-index.ts`). They aren't AerynOS metadata and some are wrong. To fix one, add the
  recipe under the right category in `scripts/category-overrides.yaml`.

## Running it locally

You need Node 20+ and [pnpm](https://pnpm.io). `pnpm dev` generates the data on first run, which
clones aerynOS/recipes and takes about 20 seconds.

```sh
git clone https://github.com/WynnCr/aerynos-package-explorer.git
cd aerynos-package-explorer
pnpm install
pnpm dev
```

Then open http://localhost:5173.

Other commands:

```sh
pnpm build            # production build into dist/
pnpm check            # svelte-check / type check
pnpm test             # parser, categories and stone.index reader tests
pnpm smoke            # browser test of the built site (run pnpm build first; needs
                      # `pnpm exec playwright install chromium` once)
pnpm generate-index   # rebuild static/data/packages.json and details/
pnpm validate-dataset # sanity-check the generated files
```

`generate-index` clones aerynOS/recipes into a temp directory (full history, no file contents, so it
is quick; needs `git`). The history gives each recipe its "updated" date. To use a clone you
already have: `pnpm generate-index --local path/to/recipes` or `RECIPES_DIR=...`; dates are only
available if that clone isn't shallow.
The output is deterministic, so running it twice on the same commit changes nothing. It refuses
to write if more than 1% of recipes fail to parse or the index shrinks by more than 5%
(`--force` overrides the second check).

`python3 scripts/fetch-channels.py` writes `static/data/channels.json` (x86_64 only). It needs
`libzstd` and network access to cdn.aerynos.dev. Without it, `pnpm dev` still works but every
package is labelled "recipe only". Run it before `generate-index` to get the labels and the
unstable-stream versions.

## Deployment

`.github/workflows/update-index.yml` runs every 4 hours (at :17 UTC), on pushes to `main`, and on
demand. It type-checks, runs the tests, fetches the data, builds the site, smoke-tests it in a real browser and publishes it to
GitHub Pages (Settings → Pages → Source: GitHub Actions). Actions are pinned by commit SHA;
Dependabot opens a PR when one has a new release.

## Stack

Svelte 5, Vite, Tailwind CSS 4, TypeScript, Fuse.js, svelte-spa-router (hash routing, so it works
on static hosting).

## Limits

- Channel labels (unstable / volatile) are read from the x86_64 stream indexes only.
- The index reflects recipes in git. Whether a package has actually been built for your
  architecture depends on the build farm.
- Search is fuzzy and loose by design; for exact matches use the letter filter or the recipe repo.

## Contributing

Issues and pull requests are welcome. Please run `pnpm check` and `pnpm test` first.

## License

[WTFPL](LICENSE). aerynOS, moss and boulder belong to the aerynOS project.
