# Render profile -- 2026-12-01 13:29 UTC

- server http://127.0.0.1:8099, styles `/data/styles/de_sh_20261127_182156/DE_EPSG_25832_ADV`, mapnik 4.3.2, PostgreSQL 17.5 (Debian 17.5-1.pgdg110+1)
- postgres: effective_cache_size=4GB, jit=off, max_parallel_workers_per_gather=2, random_page_cost=4, shared_buffers=2GB, work_mem=64MB
- hardware: Intel(R) Core(TM) i7-8650U CPU @ 1.90GHz x 8, 14.9 GB RAM, linux 7.0.0-1017-oem x86_64
- tile box (lon/lat, given): 8.300 53.400 -- 11.300 55.000, seed 42, up to 6 tiles with buildings per zoom
- themes: default_std; /xyz at pixel ratio 1 (256 px tiles), WMTS at 2 (512 px)
- crs: EPSG:25832 (DE_EPSG_25832_ADV)

## 1. HTTP: uncached render vs cache hit

Render ms are min / median / max over all themes and tiles at that zoom; hit ms and KB are medians. For a non-3857 CRS "zoom" is the 3857 zoom the tile was picked for; the level actually requested is the closest scale of that TileMatrixSet (in parentheses). The picks are distinct tiles of that grid; where the box holds fewer tiles with buildings at a level, `tiles` is smaller. The first render after a cache clear is consistently slow, so unreported warm-up tiles per CRS are fetched first.

### EPSG:25832

| zoom | level | tiles | render ms | hit ms | KB |
|---|---|---|---|---|---|
| 8 | 03 | 4 | 89 / 95 / 132 | 4.4 | 28 |
| 12 | 07 | 6 | 47 / 76 / 102 | 4.6 | 44 |
| 14 | 09 | 6 | 48 / 57 / 79 | 4.4 | 32 |
| 16 | 11 | 6 | 37 / 41 / 51 | 4.4 | 19 |

| theme | crs | tiles | render ms | z<=12 render ms | z>12 render ms |
|---|---|---|---|---|---|
| default_std | EPSG:25832 | 22 | 37 / 57 / 132 | 47 / 90 / 132 | 37 / 49 / 79 |

Total render time for the 22 tiles: 1.5 s.

<details><summary>Every tile</summary>

| theme | crs | zoom | level | col | row | render ms | hit ms | KB |
|---|---|---|---|---|---|---|---|---|
| default_std | EPSG:25832 | 8 | 03 | 4 | 2 | 92 | 4.3 | 24.6 |
| default_std | EPSG:25832 | 8 | 03 | 3 | 2 | 99 | 4.3 | 26.4 |
| default_std | EPSG:25832 | 8 | 03 | 4 | 1 | 89 | 5.7 | 28.8 |
| default_std | EPSG:25832 | 8 | 03 | 3 | 1 | 132 | 4.4 | 67.7 |
| default_std | EPSG:25832 | 12 | 07 | 68 | 30 | 102 | 4.4 | 59.8 |
| default_std | EPSG:25832 | 12 | 07 | 57 | 34 | 48 | 4.9 | 8.5 |
| default_std | EPSG:25832 | 12 | 07 | 59 | 37 | 47 | 4.5 | 7.1 |
| default_std | EPSG:25832 | 12 | 07 | 65 | 38 | 78 | 4.5 | 51.3 |
| default_std | EPSG:25832 | 12 | 07 | 67 | 29 | 95 | 4.6 | 65.6 |
| default_std | EPSG:25832 | 12 | 07 | 55 | 31 | 75 | 5.0 | 36.0 |
| default_std | EPSG:25832 | 14 | 09 | 271 | 123 | 62 | 4.3 | 36.9 |
| default_std | EPSG:25832 | 14 | 09 | 218 | 88 | 53 | 5.5 | 35.6 |
| default_std | EPSG:25832 | 14 | 09 | 243 | 112 | 79 | 4.4 | 20.0 |
| default_std | EPSG:25832 | 14 | 09 | 217 | 100 | 49 | 4.4 | 6.1 |
| default_std | EPSG:25832 | 14 | 09 | 217 | 92 | 48 | 4.3 | 29.2 |
| default_std | EPSG:25832 | 14 | 09 | 234 | 136 | 62 | 4.4 | 50.5 |
| default_std | EPSG:25832 | 16 | 11 | 884 | 379 | 44 | 4.4 | 18.7 |
| default_std | EPSG:25832 | 16 | 11 | 1036 | 549 | 37 | 4.3 | 20.8 |
| default_std | EPSG:25832 | 16 | 11 | 877 | 361 | 40 | 4.4 | 11.9 |
| default_std | EPSG:25832 | 16 | 11 | 939 | 563 | 41 | 4.9 | 20.3 |
| default_std | EPSG:25832 | 16 | 11 | 889 | 464 | 51 | 5.2 | 25.0 |
| default_std | EPSG:25832 | 16 | 11 | 888 | 452 | 42 | 4.5 | 14.7 |

</details>

## 2. Per layer, theme `default_std`, in-process

One tile per zoom and CRS, rendered with a single Mapnik layer active at a time; layers Mapnik does not query at that scale are left out. `render` is the wall time of that render (query + draw); `db` is planning + execution of the same query under EXPLAIN ANALYZE; `rows` is what the query returns; `scans` are the plan's scan nodes. Layers sorted by render time.

