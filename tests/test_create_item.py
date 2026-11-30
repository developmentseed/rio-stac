"""test media type functions."""

import datetime
import json
import os
import sys
import warnings

import numpy
import pystac
import pytest
import rasterio
from rasterio.vrt import WarpedVRT

from rio_stac.stac import (
    create_stac_item,
    get_pixel_info,
    merge_and_deduplicate_asset_band_fields,
)

from .conftest import requires_hdf4, requires_hdf5

PREFIX = os.path.join(os.path.dirname(__file__), "fixtures")
input_date = datetime.datetime.now(datetime.timezone.utc)


@pytest.mark.parametrize(
    "file",
    [
        "dataset_nodata_nan.tif",
        "dataset_nodata_and_nan.tif",
        "dataset_cog.tif",
        "dataset_gdalcog.tif",
        "dataset_geo.tif",
        "dataset.tif",
        "dataset.jp2",
        "dataset.jpg",
        "dataset.png",
        "dataset.webp",
        "dataset_gcps.tif",
        "issue_22.tif",
        "dataset_dateline.tif",
        "dataset_int16_nodata.tif",
    ],
)
def test_create_item(file):
    """Should run without exceptions."""
    src_path = os.path.join(PREFIX, file)
    with rasterio.open(src_path) as src_dst:
        assert create_stac_item(
            src_dst, input_datetime=input_date, with_raster=True
        ).validate()


@requires_hdf4
def test_hdf4():
    """Test hdf4."""
    src_path = os.path.join(PREFIX, "dataset.hdf")
    with rasterio.open(src_path) as src_dst:
        assert create_stac_item(src_dst, input_datetime=input_date).validate()


@requires_hdf5
def test_hdf5():
    """Test hdf5."""
    src_path = os.path.join(PREFIX, "dataset.h5")
    with rasterio.open(src_path) as src_dst:
        assert create_stac_item(src_dst, input_datetime=input_date).validate()


def test_create_item_options():
    """Should return the correct mediatype."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")

    # pass string
    assert create_stac_item(src_path, input_datetime=input_date).validate()

    # default COG
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        asset_media_type=pystac.MediaType.COG,
        with_proj=False,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["assets"]["asset"]["type"] == pystac.MediaType.COG
    assert item_dict["links"] == []
    assert item_dict["stac_extensions"] == []
    assert list(item_dict["properties"]) == ["datetime"]

    # additional extensions and properties
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        extensions=["https://stac-extensions.github.io/scientific/v1.0.0/schema.json"],
        properties={"sci:citation": "A nice image"},
        with_proj=False,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["links"] == []
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/scientific/v1.0.0/schema.json",
    ]
    assert "datetime" in item_dict["properties"]
    assert "proj:code" not in item_dict["properties"]
    assert "sci:citation" in item_dict["properties"]

    # additional extensions and properties
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        extensions=["https://stac-extensions.github.io/scientific/v1.0.0/schema.json"],
        properties={"sci:citation": "A nice image"},
        with_proj=True,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["links"] == []
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/scientific/v1.0.0/schema.json",
        "https://stac-extensions.github.io/projection/v2.1.0/schema.json",
    ]
    assert "datetime" in item_dict["properties"]
    assert item_dict["properties"]["proj:code"] == "EPSG:32621"
    assert "proj:epsg" not in item_dict["properties"]
    assert "proj:wkt2" not in item_dict["properties"]
    assert "proj:projjson" not in item_dict["properties"]
    assert "sci:citation" in item_dict["properties"]

    # external assets
    assets = {"cog": pystac.Asset(href=src_path)}
    item = create_stac_item(
        src_path, input_datetime=input_date, assets=assets, with_proj=False
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["assets"]["cog"]
    assert item_dict["links"] == []
    assert item_dict["stac_extensions"] == []
    assert "datetime" in item_dict["properties"]

    # collection
    item = create_stac_item(
        src_path, input_datetime=input_date, collection="mycollection", with_proj=False
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["links"][0]["href"] == "mycollection"
    assert item_dict["stac_extensions"] == []
    assert "datetime" in item_dict["properties"]
    assert item_dict["collection"] == "mycollection"

    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        collection="mycollection",
        collection_url="https://stac.somewhere.io/mycollection.json",
        with_proj=False,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["links"][0]["href"] == "https://stac.somewhere.io/mycollection.json"
    assert item_dict["stac_extensions"] == []
    assert "datetime" in item_dict["properties"]
    assert item_dict["collection"] == "mycollection"


def test_proj_without_proj():
    """Use the Proj extension without proj info."""
    src_path = os.path.join(PREFIX, "dataset.tif")

    # additional extensions and properties
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        with_proj=True,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["links"] == []
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/projection/v2.1.0/schema.json",
    ]
    assert "datetime" in item_dict["properties"]
    # No CRS: no code, and not WGS84 so `proj:bbox` is kept
    assert item_dict["properties"]["proj:code"] is None
    with rasterio.open(src_path) as src_dst:
        assert item_dict["properties"]["proj:bbox"] == list(src_dst.bounds)


def test_proj_wgs84():
    """`proj:bbox` and `proj:geometry` are omitted when the CRS is WGS84. bbox and geometry are kept."""
    src_path = os.path.join(PREFIX, "dataset_nodata_nan.tif")
    item = create_stac_item(src_path, input_datetime=input_date, with_proj=True)
    assert item.validate()
    properties = item.to_dict()["properties"]
    assert properties["proj:code"] == "EPSG:4326"
    assert "proj:bbox" not in properties
    assert "proj:geometry" not in properties
    assert properties["proj:shape"] == [341, 316]
    with rasterio.open(src_path) as src_dst:
        assert item.bbox == list(src_dst.bounds)


def test_create_item_raster():
    """Should return a valid item with raster properties."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        with_raster=True,
        raster_max_size=128,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["links"] == []
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/raster/v2.0.0/schema.json",
    ]
    # A single band is written directly on the asset (no `bands` or `name`)
    asset = item_dict["assets"]["asset"]
    assert set(asset) == {
        "href",
        "type",
        "roles",
        "data_type",
        "raster:scale",
        "raster:offset",
        "raster:sampling",
        "statistics",
        "raster:histogram",
    }
    assert asset["data_type"] == "uint16"
    assert asset["raster:sampling"] == "point"

    src_path = os.path.join(PREFIX, "dataset_nodata_nan.tif")
    item = create_stac_item(src_path, input_datetime=input_date, with_raster=True)
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/raster/v2.0.0/schema.json",
    ]

    assert item_dict["assets"]["asset"]["nodata"] == "nan"

    src_path = os.path.join(PREFIX, "dataset_with_offsets.tif")
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        with_raster=True,
    )
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/raster/v2.0.0/schema.json",
    ]
    assert item_dict["assets"]["asset"]["raster:scale"] == 0.0001
    assert item_dict["assets"]["asset"]["raster:offset"] == 1000.0


def test_create_item_raster_with_gcps():
    """Should return a valid item with raster properties."""
    src_path = os.path.join(PREFIX, "dataset_gcps.tif")
    item = create_stac_item(
        src_path, input_datetime=input_date, with_raster=True, with_proj=True
    )
    assert item.validate()


@pytest.mark.xfail
def test_dateline_polygon_split():
    """make sure we return a multipolygon."""
    src_path = os.path.join(PREFIX, "dataset_dateline.tif")
    item = create_stac_item(
        src_path, input_datetime=input_date, with_raster=True, with_proj=True
    )
    item_dict = item.to_dict()
    assert item_dict["geometry"]["type"] == "MultiPolygon"


def test_negative_nodata():
    """Make sure we catch valid nodata (issue 33)."""
    src_path = os.path.join(PREFIX, "dataset_int16_nodata.tif")
    item = create_stac_item(
        src_path, input_datetime=input_date, with_raster=True, with_proj=True
    )
    item_dict = item.to_dict()
    assert item_dict["assets"]["asset"]["nodata"] == -9999


def test_create_item_eo():
    """eo:common_name and eo:cloud_cover are written, and eo is declared when one is."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(src_path, with_eo=True)
    assert item.validate()
    item_dict = item.to_dict()
    # no eo:* field (no cloud cover, and `gray` is not an eo common band name), so no eo extension
    assert item_dict["stac_extensions"] == []
    assert "eo:common_name" not in item_dict["assets"]["asset"]

    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="FALSE"):
        src_path = os.path.join(PREFIX, "dataset_cloud_date_metadata.tif")
        item = create_stac_item(src_path, with_eo=True)
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["stac_extensions"] == [
        "https://stac-extensions.github.io/eo/v2.0.0/schema.json",
    ]
    assert item_dict["properties"]["eo:cloud_cover"] == 2
    # eo:common_name from the RGB color interpretation
    assert [
        (band["name"], band["eo:common_name"])
        for band in item_dict["assets"]["asset"]["bands"]
    ] == [("b1", "red"), ("b2", "green"), ("b3", "blue")]


def test_create_item_extensions_unique():
    """Extensions passed by the user and added by rio-stac are listed once."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    raster = "https://stac-extensions.github.io/raster/v2.0.0/schema.json"
    extensions = [raster]
    item = create_stac_item(src_path, extensions=extensions, with_raster=True)
    assert item.validate()
    assert item.stac_extensions == [raster]
    # the user's list is not modified
    assert extensions == [raster]


@pytest.mark.parametrize("name", ["projection", "raster", "eo"])
def test_create_item_old_extensions(name):
    """Warn for user projection, raster or eo extensions that aren't v2.x."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    old = f"https://stac-extensions.github.io/{name}/v1.1.0/schema.json"
    with pytest.warns(UserWarning, match="is not v2.x"):
        create_stac_item(src_path, extensions=[old])


@pytest.mark.parametrize(
    "extension",
    [
        "https://stac-extensions.github.io/projection/v2.0.0/schema.json",
        "https://stac-extensions.github.io/file/v1.0.0/schema.json",
    ],
    ids=["projection-v2", "other-extension-v1"],
)
def test_create_item_supported_extensions(extension):
    """No warning for v2.x projection, raster or eo extensions, or for other extensions."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        create_stac_item(src_path, extensions=[extension])


def test_create_item_properties_not_modified():
    """The user's properties dict is not modified."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    properties = {"comment": "hello"}
    item = create_stac_item(src_path, properties=properties, with_proj=True)
    assert item.properties["proj:code"] == "EPSG:32621"
    assert properties == {"comment": "hello"}


def test_create_item_datetime():
    """Should return a valid item with datetime from IMD."""
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="FALSE"):
        src_path = os.path.join(PREFIX, "dataset_cloud_date_metadata.tif")
        item = create_stac_item(src_path, with_eo=True)
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["properties"]["datetime"] == "2011-05-01T13:00:00Z"

    src_path = os.path.join(PREFIX, "dataset_tiff_datetime.tif")
    item = create_stac_item(src_path, with_eo=True)
    assert item.validate()
    item_dict = item.to_dict()
    assert item_dict["properties"]["datetime"] == "2023-10-30T11:37:13Z"


def test_densify_geom():
    """Should run without exceptions."""
    src_path = os.path.join(PREFIX, "dataset_geom.tif")

    item = create_stac_item(src_path, with_eo=True)
    assert item.validate()
    item_dict = item.to_dict()

    item_dens = create_stac_item(src_path, geom_densify_pts=21)
    assert item_dens.validate()
    item_dens_dict = item_dens.to_dict()

    assert item_dict["bbox"] != item_dens_dict["bbox"]


def test_mars_dataset():
    """Test with Mars Dataset."""
    MARS2000_SPHERE = rasterio.crs.CRS.from_proj4("+proj=longlat +R=3396190 +no_defs")
    src_path = os.path.join(PREFIX, "dataset_mars.tif")

    item = create_stac_item(src_path, geographic_crs=MARS2000_SPHERE, with_proj=True)
    assert item.validate()
    item_dict = item.to_dict()

    # No EPSG code: `proj:code` is None and the CRS is written as `proj:wkt2`
    assert item_dict["properties"]["proj:code"] is None
    with rasterio.open(src_path) as src_dst:
        assert (
            rasterio.crs.CRS.from_wkt(item_dict["properties"]["proj:wkt2"]) == src_dst.crs
        )


def test_proj_non_epsg_authority():
    """A CRS from another authority (e.g. ESRI) is written as its `proj:code`, without `proj:wkt2`."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    with rasterio.open(src_path) as src_dst:
        with WarpedVRT(src_dst, crs="ESRI:54009") as vrt:
            item = create_stac_item(vrt, with_proj=True)
    assert item.validate()
    properties = item.to_dict()["properties"]
    assert properties["proj:code"] == "ESRI:54009"
    assert "proj:wkt2" not in properties


def test_json_serialization():
    """Test JSON serialization"""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(src_path, with_raster=True)
    assert item.validate()
    item_dict = item.to_dict()
    assert json.dumps(item_dict)


@pytest.mark.xfail(sys.version_info < (3, 10), reason="Old numpy do not raise error")
def test_stats_unique_values():
    """issue 68 -
    ref: https://github.com/developmentseed/rio-stac/issues/68
    """
    src_path = os.path.join(
        PREFIX, "S2A_MSIL2A_20220722T105631_N0400_R094_T31TCN_20220722T171159.tif"
    )
    with pytest.warns(UserWarning):
        item = create_stac_item(src_path, with_raster=True)
    assert item.validate()
    item_dict = item.to_dict()
    stats = item_dict["assets"]["asset"]["bands"][9]["raster:histogram"]
    assert len(stats["buckets"]) == 3

    # Should not raise warnings when bins is good
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        item = create_stac_item(src_path, with_raster=True, histogram_bins=3)

    with pytest.raises(ValueError):
        create_stac_item(
            src_path, with_raster=True, histogram_bins=3, histogram_range=(0, -1)
        )

    with pytest.raises(ValueError):
        create_stac_item(src_path, with_raster=True, histogram_range=(0, -1))


def test_create_item_raster_custom_histogram():
    """Should return a valid item with raster properties."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(
        src_path,
        input_datetime=input_date,
        with_raster=True,
        raster_max_size=128,
        histogram_bins=5,
        histogram_range=[0, 10],
    )
    assert item.validate()
    item_dict = item.to_dict()
    stats = item_dict["assets"]["asset"]["raster:histogram"]
    assert len(stats["buckets"]) == 5
    assert stats["max"] == 10
    assert stats["min"] == 0


def test_stats_with_nan_missing_nodata():
    """Stats should ignore nan/inf values.

    Ref: https://github.com/developmentseed/rio-stac/issues/70
    """
    src_path = os.path.join(PREFIX, "dataset_missing_nodata_nan.tif")
    with rasterio.open(src_path) as src:
        arr = src.read(masked=True)
        assert numpy.isnan(arr.max().item())

        info = get_pixel_info(src)
        assert info[0]["statistics"]["minimum"] > 0
        assert info[0]["statistics"]["maximum"] > 0


def test_merge_and_deduplicate_asset_band_fields():
    """Core, eo and raster band metadata is merged into STAC 1.1 `bands`."""
    core = [
        {
            "name": "b1",
            "description": "red band",
            "data_type": "uint8",
            "nodata": 0,
            "unit": "m",
            "statistics": {"minimum": 0},
        }
    ]
    eo = [{"eo:common_name": "red"}]
    raster = [
        {
            "raster:scale": 1.0,
            "raster:offset": 0.0,
            "raster:sampling": "area",
            "raster:histogram": {"count": 10},
        }
    ]
    # A single band is written directly on the asset, without `name`
    assert merge_and_deduplicate_asset_band_fields(core, eo, raster) == {
        "description": "red band",
        "eo:common_name": "red",
        "data_type": "uint8",
        "raster:scale": 1.0,
        "raster:offset": 0.0,
        "raster:sampling": "area",
        "nodata": 0,
        "unit": "m",
        "statistics": {"minimum": 0},
        "raster:histogram": {"count": 10},
    }
    assert merge_and_deduplicate_asset_band_fields([], []) == {}


def test_merge_and_deduplicate_asset_band_fields_shared_values():
    """Values shared by all bands move to the asset; per-band values stay in `bands`."""
    core = [
        {
            "name": f"b{i}",
            "description": "same",
            "data_type": "uint8",
            "unit": unit,
            "statistics": {"minimum": 0},
        }
        for i, unit in enumerate(["m", "m", "cm"], 1)
    ]
    raster = [{"raster:scale": 1.0}] * 3
    assert merge_and_deduplicate_asset_band_fields(core, raster) == {
        "data_type": "uint8",
        "raster:scale": 1.0,
        # name, description and statistics always stay per band
        "bands": [
            {
                "name": f"b{i}",
                "description": "same",
                "unit": unit,
                "statistics": {"minimum": 0},
            }
            for i, unit in enumerate(["m", "m", "cm"], 1)
        ],
    }
    # without raster and eo (empty lists are skipped), only the core fields are merged
    assert merge_and_deduplicate_asset_band_fields(core, [], [])["data_type"] == "uint8"


def test_create_item_core_band_fields():
    """Core band fields are written without the raster or eo flags."""
    src_path = os.path.join(PREFIX, "dataset_description.tif")
    item = create_stac_item(src_path)
    assert item.validate()
    assert item.to_dict()["stac_extensions"] == []
    asset = item.to_dict()["assets"]["asset"]
    assert asset["description"] == "b1"
    assert asset["data_type"] == "uint16"
    assert asset["statistics"]["minimum"] == 1
    assert asset["statistics"]["maximum"] == 7872

    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="FALSE"):
        src_path = os.path.join(PREFIX, "dataset_cloud_date_metadata.tif")
        item = create_stac_item(src_path)
    assert item.validate()
    assert item.to_dict()["stac_extensions"] == []
    asset = item.to_dict()["assets"]["asset"]
    assert asset["data_type"] == "uint8"
    assert [set(band) for band in asset["bands"]] == [{"name", "statistics"}] * 3


def test_create_item_without_statistics():
    """`with_statistics=False` writes the other band fields, without `statistics`."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(src_path, with_statistics=False)
    assert item.validate()
    asset = item.to_dict()["assets"]["asset"]
    assert asset["data_type"] == "uint16"
    assert "statistics" not in asset

    # the raster histogram is independent of the statistics
    item = create_stac_item(src_path, with_statistics=False, with_raster=True)
    assert item.validate()
    asset = item.to_dict()["assets"]["asset"]
    assert "statistics" not in asset
    assert "raster:histogram" in asset


def test_create_item_user_assets():
    """When `assets` is passed, extensions are declared from their fields."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(
        src_path,
        assets={"cog": pystac.Asset(href=src_path)},
        with_raster=True,
        with_eo=True,
    )
    assert item.validate()
    assert item.to_dict()["stac_extensions"] == []

    bands = {"bands": [{"name": "b1", "eo:common_name": "red", "raster:scale": 2.0}]}
    item = create_stac_item(
        src_path,
        assets={"cog": pystac.Asset(href=src_path, extra_fields=bands)},
        with_eo=True,
    )
    assert item.validate()
    assert item.to_dict()["stac_extensions"] == [
        "https://stac-extensions.github.io/raster/v2.0.0/schema.json",
        "https://stac-extensions.github.io/eo/v2.0.0/schema.json",
    ]


@pytest.mark.parametrize(
    "key,replacement",
    [("raster:bands", "bands"), ("eo:bands", "bands"), ("proj:epsg", "proj:code")],
)
def test_create_item_replaced_fields(key, replacement):
    """Warn for user fields of the older extension versions, in `assets` or `properties`."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    match = f"`{key}` is replaced by `{replacement}`"
    with pytest.warns(UserWarning, match=match):
        create_stac_item(
            src_path,
            assets={"cog": pystac.Asset(href=src_path, extra_fields={key: []})},
        )

    with pytest.warns(UserWarning, match=match):
        create_stac_item(src_path, properties={key: []})


def test_create_item_extensions_from_properties():
    """Extensions are declared for the fields passed by the user in `properties`."""
    src_path = os.path.join(PREFIX, "dataset_cog.tif")
    item = create_stac_item(
        src_path,
        properties={"eo:snow_cover": 10},
        with_eo=True,
    )
    assert item.validate()
    assert item.to_dict()["stac_extensions"] == [
        "https://stac-extensions.github.io/eo/v2.0.0/schema.json",
    ]

    # the extensions are declared from the fields, not the flags
    item = create_stac_item(
        src_path,
        properties={"eo:snow_cover": 10, "proj:code": "EPSG:32621"},
    )
    assert item.validate()
    assert item.to_dict()["stac_extensions"] == [
        "https://stac-extensions.github.io/projection/v2.1.0/schema.json",
        "https://stac-extensions.github.io/eo/v2.0.0/schema.json",
    ]


def test_create_item_shared_band_values():
    """Multi-band rasters: shared values are on the asset, per-band values in `bands`."""
    src_path = os.path.join(
        PREFIX, "S2A_MSIL2A_20220722T105631_N0400_R094_T31TCN_20220722T171159.tif"
    )
    with pytest.warns(UserWarning, match="histogram"):
        item = create_stac_item(src_path, with_raster=True, with_eo=True)
    assert item.validate()
    asset = item.to_dict()["assets"]["asset"]
    # Exact keys, so no other field (e.g. STAC 1.0 `raster:bands`/`eo:bands`) is written
    assert set(asset) == {
        "href",
        "type",
        "roles",
        "data_type",
        "nodata",
        "raster:scale",
        "raster:offset",
        "raster:sampling",
        "bands",
    }
    assert asset["data_type"] == "float32"
    assert asset["nodata"] == "nan"
    assert len(asset["bands"]) == 14
    for i, band in enumerate(asset["bands"], 1):
        assert set(band) == {"name", "description", "statistics", "raster:histogram"}
        assert band["name"] == f"b{i}"
