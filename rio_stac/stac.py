"""Create STAC Item from a rasterio dataset."""

import datetime
import math
import os
import re
import warnings
from contextlib import ExitStack
from typing import Dict, Iterator, List, Optional, Sequence, Tuple, Union

import numpy
import pystac
import rasterio
from pystac.extensions.eo import Band as EOBand
from pystac.utils import str_to_datetime
from rasterio import transform, warp
from rasterio.features import bounds as feature_bounds
from rasterio.io import DatasetReader, DatasetWriter, MemoryFile
from rasterio.vrt import WarpedVRT

# pystac's extensions for raster and eo v2.0.0 are not yet available
# Need https://github.com/stac-utils/pystac/pull/1829 released
# rio-stac writes the fields as plain dicts until the updated extension classes are available
PROJECTION_EXT_VERSION = "v2.1.0"
RASTER_EXT_VERSION = "v2.0.0"
EO_EXT_VERSION = "v2.0.0"

# Only these band fields deduplicate up to the asset when all bands have the same value
# Any other field (e.g. `name`, `description`, `statistics`, `raster:histogram`) describes one band and stays in `bands`
# Ref: https://github.com/radiantearth/stac-spec/blob/v1.1.0/best-practices.md#multiple-bands
_SHAREABLE = {
    "data_type",
    "nodata",
    "unit",
    "raster:scale",
    "raster:offset",
    "raster:sampling",
}

# Fields of the older extension versions, replaced in projection v2.x and raster/eo v2.0.0
_REPLACED_FIELDS = {
    "proj:epsg": "proj:code",
    "raster:bands": "bands",
    "eo:bands": "bands",
}

EPSG_4326 = rasterio.crs.CRS.from_epsg(4326)


def bbox_to_geom(bbox: Tuple[float, float, float, float]) -> Dict:
    """Return a geojson geometry from a bbox."""
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [bbox[0], bbox[1]],
                [bbox[2], bbox[1]],
                [bbox[2], bbox[3]],
                [bbox[0], bbox[3]],
                [bbox[0], bbox[1]],
            ]
        ],
    }


def get_dataset_geom(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
    densify_pts: int = 0,
    precision: int = -1,
    geographic_crs: rasterio.crs.CRS = EPSG_4326,
) -> Dict:
    """Get Raster Footprint."""
    if densify_pts < 0:
        raise ValueError("`densify_pts` must be positive")

    if src_dst.crs is not None:
        # 1. Create Polygon from raster bounds
        geom = bbox_to_geom(src_dst.bounds)

        # 2. Densify the Polygon geometry
        if src_dst.crs != geographic_crs and densify_pts:
            # Derived from code found at
            # https://stackoverflow.com/questions/64995977/generating-equidistance-points-along-the-boundary-of-a-polygon-but-cw-ccw
            coordinates = numpy.asarray(geom["coordinates"][0])

            densified_number = len(coordinates) * densify_pts
            existing_indices = numpy.arange(0, densified_number, densify_pts)
            interp_indices = numpy.arange(existing_indices[-1] + 1)
            interp_x = numpy.interp(interp_indices, existing_indices, coordinates[:, 0])
            interp_y = numpy.interp(interp_indices, existing_indices, coordinates[:, 1])
            geom = {
                "type": "Polygon",
                "coordinates": [[(x, y) for x, y in zip(interp_x, interp_y)]],
            }

        # 3. Reproject the geometry to "epsg:4326"
        geom = warp.transform_geom(src_dst.crs, geographic_crs, geom, precision=precision)
        bbox = feature_bounds(geom)

    else:
        warnings.warn(
            "Input file doesn't have CRS information, setting geometry and bbox to (-180,-90,180,90)."
        )
        bbox = (-180.0, -90.0, 180.0, 90.0)
        geom = bbox_to_geom(bbox)

    return {"bbox": list(bbox), "footprint": geom}


def get_projection_info(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
) -> Dict:
    """Get projection metadata.

    The STAC projection extension allows for three different ways to describe the coordinate reference system
    associated with a raster :
    - code (`"<AUTHORITY>:<code>"`, e.g. `"EPSG:32621"` or `"ESRI:54009"`, or None when there is no authority code)
    - WKT2
    - PROJJSON

    The authority code is used if available, otherwise WKT2, or PROJJSON if WKT2 fails.

    `bbox` and `geometry` are omitted when the CRS is WGS84 as per v2.1.0.

    see: https://github.com/stac-extensions/projection

    """

    # Default to_authority confidence threshold (70) still requires an equivalent CRS. Setting to higher values misses good matches
    authority = src_dst.crs.to_authority() if src_dst.crs else None
    code = ":".join(authority) if authority else None

    meta = {
        "code": code,
        "geometry": bbox_to_geom(src_dst.bounds),
        "bbox": list(src_dst.bounds),
        "shape": [src_dst.height, src_dst.width],
        "transform": list(src_dst.transform),
    }

    if src_dst.crs == EPSG_4326:
        del meta["bbox"], meta["geometry"]

    if not code and src_dst.crs:
        # WKT2
        try:
            meta["wkt2"] = src_dst.crs.to_wkt()
        except Exception as ex:
            warnings.warn(f"Could not get WKT2 from dataset : {ex}")
            # PROJJSON
            try:
                meta["projjson"] = src_dst.crs.to_dict(projjson=True)
            except (AttributeError, TypeError) as ex:
                warnings.warn(f"Could not get PROJJSON from dataset : {ex}")

    return meta


def get_core_asset_bands_info(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
) -> List[Dict]:
    """Get the STAC 1.1 core fields of each band, except `statistics` (see `get_pixel_info`).

    `name` is the band index (e.g. `b1`), `description` the GDAL band description, and `data_type`,
    `nodata` and `unit` the band values.

    see: https://github.com/radiantearth/stac-spec/blob/v1.1.0/commons/common-metadata.md#bands

    """
    bands = []
    for band, description, data_type, unit in zip(
        src_dst.indexes, src_dst.descriptions, src_dst.dtypes, src_dst.units
    ):
        value: Dict = {"name": f"b{band}"}
        if description:
            value["description"] = description

        value["data_type"] = data_type

        # If the Nodata is not set we don't forward it. JSON has no nan/inf, so they are "nan", "inf" and "-inf".
        if src_dst.nodata is not None:
            nodata = src_dst.nodata
            value["nodata"] = nodata if math.isfinite(nodata) else str(nodata)

        if unit:
            value["unit"] = unit

        bands.append(value)

    return bands


def get_eo_info(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
) -> List[Dict]:
    """Get the `eo:common_name` of each band, from its color interpretation (e.g. `red`).

    see: https://github.com/stac-extensions/eo/tree/v2.0.0#common-band-names

    """
    # GDAL color interpretations: https://gdal.org/en/stable/user/raster_data_model.html#raster-band
    # pystac's eo:common_name list is v1.1.0 until https://github.com/stac-utils/pystac/pull/1829 upgrades it
    # v2.0.0's adds `green05` and `rededge071/075/078`, none of which are written by GDAL
    # GDAL's `yellow` is the CMYK print color, not the eo `yellow` band.
    return [
        {"eo:common_name": color.name}
        if color.name != "yellow" and EOBand.band_range(color.name)
        else {}
        for color in src_dst.colorinterp
    ]


# The band dicts match `pystac.Band.to_dict()` from https://github.com/stac-utils/pystac/pull/1829
# Once that is released we can migrate to `pystac.Band.from_dict(band)` and `pystac.Asset(bands=...)` for typed objects
def _merge_and_deduplicate_asset_band_fields(*band_lists: List[Dict]) -> Dict:
    """Get the STAC v1.1.0 `bands` asset field from per-band lists of fields.

    raster and eo v2.0.0 write band metadata in the STAC 1.1 core `bands` array.

    Following the STAC best practices, values shared by all bands are written on the asset, and a single
    band is written directly on the asset (without `name`).

    see:
    - https://github.com/radiantearth/stac-spec/blob/v1.1.0/commons/common-metadata.md#bands
    - https://github.com/radiantearth/stac-spec/blob/v1.1.0/best-practices.md#bands

    """
    bands = [
        {key: value for fields in band for key, value in fields.items()}
        for band in zip(*(fields for fields in band_lists if fields))
    ]
    if not bands:
        return {}

    # A single band goes on the asset without `name`
    if len(bands) == 1:
        bands[0].pop("name")
        return bands[0]

    # Fields with the same value in every band are written once on the asset
    shared = {
        key: value
        for key, value in bands[0].items()
        if key in _SHAREABLE and all(band.get(key) == value for band in bands)
    }
    bands = [{k: v for k, v in band.items() if k not in shared} for band in bands]

    return {**shared, "bands": bands}


def read_bands(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
    max_size: int = 1024,
) -> Iterator[numpy.ma.MaskedArray]:
    """Read each band, one at a time, decimated so the longest side is at most `max_size`, with nan/inf masked."""
    height = src_dst.height
    width = src_dst.width
    if max_size and max(width, height) > max_size:
        ratio = height / width
        if ratio > 1:
            height = max_size
            width = math.ceil(height / ratio)
        else:
            height = math.ceil(max_size * ratio)
            width = max_size

    for band in src_dst.indexes:
        pixels = src_dst.read(indexes=band, out_shape=(height, width), masked=True)
        yield numpy.ma.fix_invalid(pixels, copy=False)


def _get_statistics(arr: numpy.ma.MaskedArray) -> Dict:
    """Calculate array statistics."""
    return {
        "mean": arr.mean().item(),
        "minimum": arr.min().item(),
        "maximum": arr.max().item(),
        "stddev": arr.std().item(),
        "valid_percent": float(
            numpy.count_nonzero(~arr.mask) / float(arr.data.size) * 100
        ),
    }


def _get_histogram(
    arr: numpy.ma.MaskedArray,
    bins: Union[int, str, Sequence] = 10,
    range: Optional[Tuple[float, float]] = None,
) -> Dict:
    """Calculate array histogram."""
    try:
        sample, edges = numpy.histogram(arr[~arr.mask], bins=bins, range=range)

    except ValueError as e:
        if "Too many bins for data range." in str(e):
            _, counts = numpy.unique(arr[~arr.mask], return_counts=True)
            warnings.warn(
                f"Could not calculate the histogram, fall back to automatic bin={len(counts) + 1}.",
                UserWarning,
            )
            sample, edges = numpy.histogram(arr[~arr.mask], bins=len(counts) + 1)
        else:
            raise e

    return {
        "count": len(edges),
        "min": float(edges.min()),
        "max": float(edges.max()),
        "buckets": sample.tolist(),
    }


def get_pixel_info(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
    with_statistics: bool = True,
    with_histogram: bool = False,
    max_size: int = 1024,
    histogram_bins: Union[int, str, Sequence] = 10,
    histogram_range: Optional[Tuple[float, float]] = None,
) -> List[Dict]:
    """Read each band once, for its STAC 1.1 core `statistics` and/or raster v2.0.0 `raster:histogram`.

    see:
    - https://github.com/radiantearth/stac-spec/blob/v1.1.0/commons/common-metadata.md#statistics-object
    - https://github.com/stac-extensions/raster/tree/v2.0.0

    """
    if not (with_statistics or with_histogram):
        return []

    bands = []
    for pixels in read_bands(src_dst, max_size):
        value: Dict = {}
        if with_statistics:
            value["statistics"] = _get_statistics(pixels)

        if with_histogram:
            value["raster:histogram"] = _get_histogram(
                pixels, bins=histogram_bins, range=histogram_range
            )

        bands.append(value)

    return bands


def get_raster_info(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
) -> List[Dict]:
    """Get the raster v2.0.0 fields of each band, except `raster:histogram` (see `get_pixel_info`).

    see: https://github.com/stac-extensions/raster/tree/v2.0.0

    """
    area_or_point = src_dst.tags().get("AREA_OR_POINT", "").lower()

    # Missing `bits_per_sample` and `spatial_resolution`
    bands = []
    for scale, offset in zip(src_dst.scales, src_dst.offsets):
        value: Dict = {"raster:scale": scale, "raster:offset": offset}
        if area_or_point:
            value["raster:sampling"] = area_or_point

        bands.append(value)

    return bands


def get_asset_band_fields(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
    with_raster: bool = False,
    with_eo: bool = False,
    with_statistics: bool = True,
    max_size: int = 1024,
    histogram_bins: Union[int, str, Sequence] = 10,
    histogram_range: Optional[Tuple[float, float]] = None,
) -> Dict:
    """Get the STAC 1.1 band fields of an asset, as `create_stac_item` writes them.

    Use it to add band fields to assets passed to `create_stac_item(assets=...)`, which are written as-is.

    """
    return _merge_and_deduplicate_asset_band_fields(
        get_core_asset_bands_info(src_dst),
        get_eo_info(src_dst) if with_eo else [],
        get_raster_info(src_dst) if with_raster else [],
        get_pixel_info(
            src_dst,
            with_statistics=with_statistics,
            with_histogram=with_raster,
            max_size=max_size,
            histogram_bins=histogram_bins,
            histogram_range=histogram_range,
        ),
    )


def _get_extensions(objects: List[Dict]) -> List[str]:
    """Get the projection, raster and eo extension URLs for their fields in item properties or assets.

    To be valid, an extension is declared only when one of its fields is written, whether rio-stac or the
    user (in `properties` or `assets`) wrote it.

    """
    keys = {
        key
        for fields in objects
        for band in [fields, *fields.get("bands", [])]
        for key in band
    }
    for key in sorted(keys & _REPLACED_FIELDS.keys()):
        warnings.warn(
            f"`{key}` is replaced by `{_REPLACED_FIELDS[key]}` in the v2 extensions."
        )

    return [
        f"https://stac-extensions.github.io/{name}/{version}/schema.json"
        for name, prefix, version in [
            ("projection", "proj", PROJECTION_EXT_VERSION),
            ("raster", "raster", RASTER_EXT_VERSION),
            ("eo", "eo", EO_EXT_VERSION),
        ]
        if any(key.startswith(f"{prefix}:") for key in keys)
    ]


def _warn_old_extensions(extensions: List[str]) -> None:
    """Warn for projection, raster or eo extension URLs that aren't v2.x, as rio-stac writes v2 fields."""
    for url in extensions:
        match = re.match(
            r"https://stac-extensions\.github\.io/(projection|raster|eo)/v(\d+)\.", url
        )
        if match and match.group(2) != "2":
            warnings.warn(
                f"{url} is not v2.x, but rio-stac writes {match.group(1)} v2 fields."
            )


def get_media_type(
    src_dst: Union[DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
) -> Optional[pystac.MediaType]:
    """Find MediaType for a raster dataset."""
    driver = src_dst.driver

    if driver == "GTiff":
        if src_dst.crs:
            return pystac.MediaType.GEOTIFF
        else:
            return pystac.MediaType.TIFF

    elif driver in [
        "JP2ECW",
        "JP2KAK",
        "JP2LURA",
        "JP2MrSID",
        "JP2OpenJPEG",
        "JPEG2000",
    ]:
        return pystac.MediaType.JPEG2000

    elif driver in ["HDF4", "HDF4Image"]:
        return pystac.MediaType.HDF

    elif driver in ["HDF5", "HDF5Image"]:
        return pystac.MediaType.HDF5

    elif driver == "JPEG":
        return pystac.MediaType.JPEG

    elif driver == "PNG":
        return pystac.MediaType.PNG

    warnings.warn("Could not determine the media type from GDAL driver.", UserWarning)
    return None


def create_stac_item(
    source: Union[str, DatasetReader, DatasetWriter, WarpedVRT, MemoryFile],
    input_datetime: Optional[datetime.datetime] = None,
    extensions: Optional[List[str]] = None,
    collection: Optional[str] = None,
    collection_url: Optional[str] = None,
    properties: Optional[Dict] = None,
    id: Optional[str] = None,
    assets: Optional[Dict[str, pystac.Asset]] = None,
    asset_name: str = "asset",
    asset_roles: Optional[List[str]] = None,
    asset_media_type: Optional[Union[str, pystac.MediaType]] = "auto",
    asset_href: Optional[str] = None,
    with_proj: bool = False,
    with_raster: bool = False,
    with_eo: bool = False,
    with_statistics: bool = True,
    raster_max_size: int = 1024,
    geom_densify_pts: int = 0,
    geom_precision: int = -1,
    geographic_crs: rasterio.crs.CRS = EPSG_4326,
    histogram_bins: Union[int, str, Sequence] = 10,
    histogram_range: Optional[Tuple[float, float]] = None,
) -> pystac.Item:
    """Create a Stac Item.

    Args:
        source (str or opened rasterio dataset): input path or rasterio dataset.
        input_datetime (datetime.datetime, optional): datetime associated with the item.
        extensions (list of str): input list of extensions to use in the item.
        collection (str, optional): name of collection the item belongs to.
        collection_url (str, optional): Link to the STAC Collection.
        properties (dict, optional): additional properties to add in the item.
        id (str, optional): id to assign to the item (default to the source basename).
        assets (dict, optional): Assets to set in the item. If set we won't create one from the source.
        asset_name (str, optional): asset name in the Assets object.
        asset_roles (list of str, optional): list of str | list of asset's roles.
        asset_media_type (str or pystac.MediaType, optional): asset's media type.
        asset_href (str, optional): asset's URI (default to input path).
        with_proj (bool): Add the `proj:*` item properties (default to False).
        with_raster (bool): Add the `raster:*` band fields (default to False).
        with_eo (bool): Add the `eo:*` band fields and item properties (default to False).
        with_statistics (bool): Add the band `statistics`, which reads the pixels (default to True).
        raster_max_size (int): Limit array size from which to get the band statistics and histograms. Defaults to 1024.
        geom_densify_pts (int): Number of points to add to each edge to account for nonlinear edges transformation (Note: GDAL uses 21).
        geom_precision (int): If >= 0, geometry coordinates will be rounded to this number of decimal.
        geographic_crs (rasterio.crs.CRS): CRS of the item geometry and bbox. Defaults to EPSG:4326, which STAC requires.
        histogram_bins (int, str or sequence): `bins` of `numpy.histogram` for the `raster:histogram`. Defaults to 10.
        histogram_range (tuple of float, optional): `range` of `numpy.histogram` for the `raster:histogram`.

    Returns:
        pystac.Item: valid STAC Item.

    """
    properties = dict(properties or {})
    extensions = list(extensions or [])
    _warn_old_extensions(extensions)
    asset_roles = asset_roles or []

    with ExitStack() as ctx:
        if isinstance(source, (DatasetReader, DatasetWriter, WarpedVRT)):
            dataset = source
        else:
            dataset = ctx.enter_context(rasterio.open(source))

        if dataset.gcps[0]:
            src_dst = ctx.enter_context(
                WarpedVRT(
                    dataset,
                    src_crs=dataset.gcps[1],
                    src_transform=transform.from_gcps(dataset.gcps[0]),
                )
            )
        else:
            src_dst = dataset

        dataset_geom = get_dataset_geom(
            src_dst,
            densify_pts=geom_densify_pts,
            precision=geom_precision,
            geographic_crs=geographic_crs,
        )

        media_type = (
            get_media_type(dataset) if asset_media_type == "auto" else asset_media_type
        )

        if "start_datetime" not in properties and "end_datetime" not in properties:
            # Try to get datetime from https://gdal.org/user/raster_data_model.html#imagery-domain-remote-sensing
            acq_date = src_dst.get_tag_item("ACQUISITIONDATETIME", "IMAGERY")
            tiff_date = src_dst.get_tag_item("TIFFTAG_DATETIME")
            dst_date = acq_date or tiff_date
            try:
                dst_datetime = str_to_datetime(dst_date) if dst_date else None
            except ValueError as err:
                warnings.warn(f"Could not get parse date: {dst_date}: {err}")
                dst_datetime = None

            input_datetime = (
                input_datetime
                or dst_datetime
                or datetime.datetime.now(datetime.timezone.utc)
            )

        # add projection properties
        if with_proj:
            properties.update(
                {
                    f"proj:{name}": value
                    for name, value in get_projection_info(src_dst).items()
                }
            )

        if with_eo:
            cloudcover = src_dst.get_tag_item("CLOUDCOVER", "IMAGERY")
            if cloudcover is not None:
                properties.update({"eo:cloud_cover": int(cloudcover)})

        # Band fields are only written on the asset rio-stac creates. User input parameter `assets` are written as-is.
        band_fields = {}
        if not assets:
            band_fields = get_asset_band_fields(
                dataset,
                with_raster=with_raster,
                with_eo=with_eo,
                with_statistics=with_statistics,
                max_size=raster_max_size,
                histogram_bins=histogram_bins,
                histogram_range=histogram_range,
            )
        user_asset_fields = [asset.extra_fields for asset in (assets or {}).values()]
        extensions += _get_extensions([properties, band_fields, *user_asset_fields])

    # item
    item = pystac.Item(
        id=id or os.path.basename(dataset.name),
        geometry=dataset_geom["footprint"],
        bbox=dataset_geom["bbox"],
        collection=collection,
        stac_extensions=list(dict.fromkeys(extensions)),  # unique, in order
        datetime=input_datetime,
        properties=properties,
    )

    # if we add a collection we MUST add a link
    if collection:
        item.add_link(
            pystac.Link(
                pystac.RelType.COLLECTION,
                collection_url or collection,
                media_type=pystac.MediaType.JSON,
            )
        )

    # item.assets
    if assets:
        for key, asset in assets.items():
            item.add_asset(key=key, asset=asset)

    else:
        item.add_asset(
            key=asset_name,
            asset=pystac.Asset(
                href=asset_href or dataset.name,
                media_type=media_type,
                # pystac will (hopefully soon) release Asset.bands
                extra_fields=band_fields,
                roles=asset_roles,
            ),
        )

    return item
