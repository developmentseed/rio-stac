## Unreleased

* **breaking**: In STAC 1.1. statistics is now a core item field (from raster v1.1), so band reads occur by default.
* **breaking**: write STAC 1.1 items with the raster and eo extensions `v2.0.0` (was `v1.1.0`), and require pystac >= 1.12 (which writes `"stac_version": "1.1.0"`). Band metadata moves from `raster:bands`/`eo:bands` to the STAC 1.1 `bands` array: `name`, `description`, `data_type`, `nodata`, `unit` and `statistics` are core fields, and `scale`, `offset`, `sampling` and `histogram` become `raster:scale`, `raster:offset`, `raster:sampling` and `raster:histogram`. The core band fields are always written, and `with_proj`, `with_raster` and `with_eo` only add the `proj:*`, `raster:*` and `eo:*` fields. An extension is declared when one of its fields is written, including fields passed in `properties` or `assets`, and `raster:bands`/`eo:bands` raise a warning. For STAC 1.0 output, use rio-stac 0.12 (closes https://github.com/developmentseed/rio-stac/issues/92)
* **breaking**: `get_raster_info` only returns the raster v2.0.0 fields (`raster:scale`, `raster:offset`, `raster:sampling`, `raster:histogram`). The core `data_type`, `nodata`, `unit` and `statistics` move to `get_core_asset_bands_info`
* **breaking**: band `description` is only the GDAL band description (no longer the color interpretation, e.g. `gray`), and the color interpretation is written as `eo:common_name` when it is an [eo common band name](https://github.com/stac-extensions/eo/tree/v2.0.0#common-band-names) (e.g. `red`)
* **breaking**: replace `get_eobands_info` with `get_core_asset_bands_info` and `get_eo_info`. The core band fields (`name`, `description`, `data_type`, `nodata`, `unit` and `statistics`) are always written, `with_raster` and `with_eo` only control the `raster:*` and `eo:*` fields
* add `merge_and_deduplicate_asset_band_fields` to build the `bands` asset field from `get_core_asset_bands_info`, `get_eo_info` and `get_raster_info`
* band metadata follows the [STAC best practices for bands](https://github.com/radiantearth/stac-spec/blob/v1.1.0/best-practices.md#bands): values shared by all bands (e.g. `data_type`, `nodata`, `raster:scale`) are written on the asset, and a single band is written directly on the asset without `name`. `name`, `description`, `statistics` and `raster:histogram` always stay per band
* **breaking**: update the `projection` extension to `v2.1.0` (was `v1.1.0`). `proj:epsg` (e.g. `32621`) becomes `proj:code` (e.g. `"EPSG:32621"`, or another authority such as `"ESRI:54009"`, or `null` when there is no authority code), and `proj:bbox`/`proj:geometry` are omitted when the CRS is WGS84. `get_projection_info` returns `code` instead of `epsg`.

## 0.12.0 (2025-09-17)

* remove python 3.9 support

## 0.11.2 (2025-09-09)

* fix statistics for Raster with Nan/Inf values and missing Nodata
* add `histogram_bins` and `histogram_range` options for histogram configuration
* add fallback for histogram calculation when data is homogenous

## 0.11.1 (2025-08-28)

* avoid serialization issue for statistics

## 0.11.0 (2025-04-25)

* Use timezone-aware objects to represent datetimes in UTC (avoid future deprecation)
* remove python 3.8 support
* add python 3.13 support

## 0.10.1 (2024-11-21)

* exclude rasterio version `1.4.2` from requirements
* catch date parsing issue and raise warning

## 0.10.0 (2024-10-29)

* handle `TIFFTAG_DATETIME` metadata for STAC datetime
* only set `proj:epsg` if present else use `proj:wkt2` or `proj:projjson`
* add `geographic_crs` parameter to `create_stac_item` function to enable non-earth raster dataset

## 0.9.0 (2023-12-08)

* add `wkt2` representation of the dataset CRS if available (author @emileten, https://github.com/developmentseed/rio-stac/pull/55)

## 0.8.1 (2023-09-27)

* update `tests` requirements

## 0.8.0 (2023-05-26)

* update `proj` extension to `v1.1.0`
* update `eo` extension to `v1.1.0`

## 0.7.1 (2023-05-03)

* fix bad precision default (author @hrodmn, https://github.com/developmentseed/rio-stac/pull/50)

## 0.7.0 (2023-04-05)

* add `geom_densify_pts` option allow adding points on Polygon edges to account for non-linear transformation
* add `geom_precision` option to control the decimal precision of the output geometry
* rename `rio_stac.stac.get_metadata` to `rio_stac.stac.get_dataset_geom`

## 0.6.1 (2022-10-26)

* add python 3.11 support

## 0.6.0 (2022-10-20)

* remove python 3.7 support (https://github.com/developmentseed/rio-stac/pull/42)
* add `projjson` representation of the dataset CRS if available (author @clausmichele, https://github.com/developmentseed/rio-stac/pull/41)

## 0.5.0 (2022-09-05)

* add python 3.10 support (https://github.com/developmentseed/rio-stac/pull/37)
* get dataset datetime from GDAL Raster Data Model **breaking**
* add `eo` extension support (`eo:cloud_cover`, `eo:bands`) **breaking**
* use `auto` by default for `asset_media_type` **breaking**

## 0.4.2 (2022-06-09)

* fix bad `nan/inf/-inf` nodata test

## 0.4.1 (2022-04-26)

* handle `nan/inf` values to avoid `numpy.histogram` issue (https://github.com/developmentseed/rio-stac/pull/32)

## 0.4.0 (2022-03-29)

* Switch to `pyproject.toml` to simplify setup.

**bug fixes**

* Split geometry to MultiPolygon for dataset crossing the dataline separation (https://github.com/developmentseed/rio-stac/pull/30)
* Use correct coordinates order for Polygon (ref https://github.com/developmentseed/geojson-pydantic/pull/49)

## 0.3.2 (2021-10-29)

**bug fixes**
* Use the raster_max_size and asset_roles arguments in create_stac_item (author @alexgleith, https://github.com/developmentseed/rio-stac/pull/23)
* Fix json serialisation by converting numpy float32 to float (author @alexgleith, https://github.com/developmentseed/rio-stac/pull/24)

## 0.3.1 (2021-10-07)

* update `pystac` requirement to allow up to `<2.0` (author @alexgleith, https://github.com/developmentseed/rio-stac/pull/20)

## 0.3.0 (2021-09-10)

* Move `raster:bands` information in assets (not in properties).
* update pystac version
* fix typo for `stddev` raster information
* drop support of python 3.6 (pystac 1.0.0 dropped support of python 3.6)

## 0.2.1 (2021-08-24)

* use WarpedVRT for data with internal GCPS

## 0.2.0 (2021-07-06)

* fix validation issue with Collection and extension for STAC 1.0.0
* add collection_url option to customize the collection link
* add `raster` extension option (https://github.com/developmentseed/rio-stac/pull/12)
* set `proj:epsg` value to `None` when no `CRS` is found in the dataset.

**breaking changes**

* update pystac version to `>=1.0.0rc1`
* use full URL for extension
* add Collection Link when adding a collection
* add with_proj (--with-proj/--without-proj in the CLI) in `create_stac_item` to add the extension and proj properties in the stac items (will do the same for the raster extension)

## 0.1.1 (2021-03-19)

* fix CLI asset-href default

## 0.1.0 (2021-03-19)

Initial release.

* Design API
* add CLI
* add tests
* write docs
