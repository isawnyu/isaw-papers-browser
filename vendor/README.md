# Vendored libraries

Kept in the repo (not loaded from a CDN) so that the pages work offline and when opened from disk.

| File | Library | Version | Source | Licence |
|---|---|---|---|---|
| `d3.v7.9.0.min.js` | [D3](https://d3js.org) (used by `network.html` and `entities.html`) | 7.9.0 | https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js | ISC (Mike Bostock) |
| `land-50m.js` | Land outlines for the places map: [Natural Earth](https://www.naturalearthdata.com) 1:50m land, via the [world-atlas](https://github.com/topojson/world-atlas) npm package | world-atlas 2.0.2 | `land-50m.json` from the npm package | Public domain (Natural Earth) |

sha256 of `d3.v7.9.0.min.js`: `f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539`

sha256 of `land-50m.js`: `ad8c7b1281ec113dda488f408fe5a4fc25e4e7b8f870d0616c785eb6ef590e6d`. Made from `land-50m.json` with topojson-client 3.1.0 (`topojson.feature`), the whole world, coordinates rounded to 0.02° (repeated points dropped, rings under 4 points dropped), written as `window.ISAW_LAND = <GeoJSON MultiPolygon>;`.

To update D3: download the new version from cdnjs, keep the version in the file name, update this table and the `<script>` tag in `network.html`.
