# Render profile -- 2026-12-01 13:27 UTC

- server http://127.0.0.1:8099, styles `/data/styles/de_sh_20261127_182156/DE_EPSG_25832_ADV`, mapnik 4.3.2, PostgreSQL 17.5 (Debian 17.5-1.pgdg110+1)
- postgres: effective_cache_size=4GB, jit=off, max_parallel_workers_per_gather=2, random_page_cost=4, shared_buffers=2GB, work_mem=64MB
- hardware: Intel(R) Core(TM) i7-8650U CPU @ 1.90GHz x 8, 14.9 GB RAM, linux 7.0.0-1017-oem x86_64
- tile box (lon/lat, given): 8.300 53.400 -- 11.300 55.000, seed 42, up to 6 tiles with buildings per zoom
- themes: default_std; pixel ratio 1 (256 px tiles)
- crs: EPSG:25832 (DE_EPSG_25832_ADV)

## 1. HTTP: uncached render vs cache hit

Render ms are min / median / max over all themes and tiles at that zoom; hit ms and KB are medians. For a non-3857 CRS "zoom" is the 3857 zoom the tile was picked for; the level actually requested is the closest scale of that TileMatrixSet (in parentheses). The picks are distinct tiles of that grid; where the box holds fewer tiles with buildings at a level, `tiles` is smaller. The first render after a cache clear is consistently slow, so unreported warm-up tiles per CRS are fetched first.

### EPSG:25832

| zoom | level | tiles | render ms | hit ms | KB |
|---|---|---|---|---|---|
| 8 | 03 | 4 | 75 / 97 / 108 | 85.6 | 10 |
| 12 | 07 | 6 | 77 / 261 / 703 | 61.9 | 19 |
| 14 | 09 | 6 | 53 / 70 / 267 | 48.1 | 14 |
| 16 | 11 | 6 | 41 / 46 / 53 | 40.4 | 9 |

| theme | crs | tiles | render ms | z<=12 render ms | z>12 render ms |
|---|---|---|---|---|---|
| default_std | EPSG:25832 | 22 | 41 / 76 / 703 | 75 / 108 / 703 | 41 / 53 / 267 |

Total render time for the 22 tiles: 3.2 s.

<details><summary>Every tile</summary>

| theme | crs | zoom | level | col | row | render ms | hit ms | KB |
|---|---|---|---|---|---|---|---|---|
| default_std | EPSG:25832 | 8 | 03 | 4 | 2 | 99 | 82.9 | 8.7 |
| default_std | EPSG:25832 | 8 | 03 | 3 | 2 | 95 | 88.2 | 9.8 |
| default_std | EPSG:25832 | 8 | 03 | 4 | 1 | 75 | 76.9 | 10.7 |
| default_std | EPSG:25832 | 8 | 03 | 3 | 1 | 108 | 121.5 | 23.6 |
| default_std | EPSG:25832 | 12 | 07 | 68 | 30 | 703 | 89.9 | 25.4 |
| default_std | EPSG:25832 | 12 | 07 | 57 | 34 | 404 | 51.2 | 3.8 |
| default_std | EPSG:25832 | 12 | 07 | 59 | 37 | 492 | 49.6 | 3.1 |
| default_std | EPSG:25832 | 12 | 07 | 65 | 38 | 109 | 64.5 | 21.9 |
| default_std | EPSG:25832 | 12 | 07 | 67 | 29 | 118 | 76.1 | 26.4 |
| default_std | EPSG:25832 | 12 | 07 | 55 | 31 | 77 | 59.3 | 15.5 |
| default_std | EPSG:25832 | 14 | 09 | 271 | 123 | 75 | 51.6 | 15.8 |
| default_std | EPSG:25832 | 14 | 09 | 218 | 88 | 57 | 44.6 | 15.1 |
| default_std | EPSG:25832 | 14 | 09 | 243 | 112 | 90 | 66.6 | 8.6 |
| default_std | EPSG:25832 | 14 | 09 | 217 | 100 | 66 | 44.0 | 2.8 |
| default_std | EPSG:25832 | 14 | 09 | 217 | 92 | 53 | 40.2 | 13.6 |
| default_std | EPSG:25832 | 14 | 09 | 234 | 136 | 267 | 52.1 | 20.4 |
| default_std | EPSG:25832 | 16 | 11 | 884 | 379 | 46 | 40.3 | 8.2 |
| default_std | EPSG:25832 | 16 | 11 | 1036 | 549 | 45 | 32.8 | 9.3 |
| default_std | EPSG:25832 | 16 | 11 | 877 | 361 | 41 | 45.4 | 5.4 |
| default_std | EPSG:25832 | 16 | 11 | 939 | 563 | 46 | 39.4 | 8.9 |
| default_std | EPSG:25832 | 16 | 11 | 889 | 464 | 51 | 40.6 | 11.0 |
| default_std | EPSG:25832 | 16 | 11 | 888 | 452 | 53 | 41.9 | 6.6 |

</details>

## 2. Per layer, theme `default_std`, in-process

One tile per zoom and CRS, rendered with a single Mapnik layer active at a time; layers Mapnik does not query at that scale are left out. `render` is the wall time of that render (query + draw); `db` is planning + execution of the same query under EXPLAIN ANALYZE; `rows` is what the query returns; `scans` are the plan's scan nodes. Layers sorted by render time.

