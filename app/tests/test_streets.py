"""Street merging.

Merging street segments by *proximity* -- a spatial hash and a distance
threshold, with no name test on the join -- makes Bahnhofstraße in one
village one search result with Bahnhofstraße in the next. The last test here
is the regression test for it: same name, not touching, must stay two
objects.

Only ways that meet at a node -- an end node of one on any node of the other
-- *and* share a normalized name are joined. Then merged lines of one name
*and* one category within `search.merge_near_m` are folded into one object
(a street broken by a square of another name); beyond it they stay apart.
"""

from __future__ import annotations

import pytest

pytest.importorskip('psycopg', reason='psycopg is installed in the container')

from importer.postprocess import UnionFind, components  # noqa: E402


def groups(rows, inner=()):
    """Component assignment as a set of frozensets, ignoring the ids."""
    assignment = components(rows, inner)
    out: dict[int, set] = {}
    for osm_id, component in assignment.items():
        out.setdefault(component, set()).add(osm_id)
    return {frozenset(v) for v in out.values()}


def test_ways_sharing_an_end_node_and_a_name_merge():
    rows = [(1, 'hauptstrasse', 100, 200),
            (2, 'hauptstrasse', 200, 300)]
    assert groups(rows) == {frozenset({1, 2})}


def test_a_chain_is_one_component():
    rows = [(i, 'hauptstrasse', i * 10, (i + 1) * 10) for i in range(1, 6)]
    assert groups(rows) == {frozenset({1, 2, 3, 4, 5})}


def test_a_chain_joined_from_both_ends():
    # The middle way arrives last, so the two halves have to be united then.
    rows = [(1, 'x', 10, 20), (3, 'x', 30, 40), (2, 'x', 20, 30)]
    assert groups(rows) == {frozenset({1, 2, 3})}


def test_different_names_at_the_same_junction_stay_apart():
    # Two real streets meeting at a corner share a node and are not one road.
    rows = [(1, 'hauptstrasse', 100, 200),
            (2, 'bahnhofstrasse', 200, 300)]
    assert groups(rows) == {frozenset({1}), frozenset({2})}


def test_same_name_without_a_shared_node_stays_apart():
    """The proximity-merge regression test.

    Bahnhofstraße in two neighbouring villages: identical name, close
    together, no shared node. A proximity merge makes these one object.
    """
    rows = [(1, 'bahnhofstrasse', 100, 200),
            (2, 'bahnhofstrasse', 300, 400)]
    assert groups(rows) == {frozenset({1}), frozenset({2})}


def test_a_ring_is_one_component():
    rows = [(1, 'ring', 10, 20), (2, 'ring', 20, 30), (3, 'ring', 30, 10)]
    assert groups(rows) == {frozenset({1, 2, 3})}


def test_a_single_way_is_its_own_component():
    assert groups([(7, 'x', 1, 2)]) == {frozenset({7})}


def test_a_way_whose_ends_coincide():
    # A closed loop mapped as one way: both ends are the same node.
    assert groups([(7, 'x', 1, 1)]) == {frozenset({7})}


def test_a_side_way_meeting_the_street_mid_way_joins_it():
    """Kölner Straße in Lüdenscheid: 72 sidewalks and 37 driveways of its
    name meet it at an inner node, and each was a search hit of its own."""
    rows = [(1, 'koelner strasse', 10, 20), (2, 'koelner strasse', 15, 99)]
    inner = [(1, 'koelner strasse', [14, 15, 16])]
    assert groups(rows, inner) == {frozenset({1, 2})}


def test_a_t_joint_of_another_name_stays_apart():
    rows = [(1, 'koelner strasse', 10, 20), (2, 'am hang', 15, 99)]
    inner = [(1, 'koelner strasse', [15])]
    assert groups(rows, inner) == {frozenset({1}), frozenset({2})}


def test_ways_that_only_cross_stay_apart():
    # Inner node on inner node: a bridge or a level crossing of one name, not a joint.
    rows = [(1, 'x', 10, 20), (2, 'x', 30, 40)]
    inner = [(1, 'x', [15]), (2, 'x', [15])]
    assert groups(rows, inner) == {frozenset({1}), frozenset({2})}


def test_no_rows():
    assert components([]) == {}


def test_three_streets_of_the_same_name_in_one_town():
    # Two connected pieces and one detached: two objects, not one and not
    # three.
    rows = [(1, 'muehlenweg', 10, 20), (2, 'muehlenweg', 20, 30),
            (3, 'muehlenweg', 90, 91)]
    assert groups(rows) == {frozenset({1, 2}), frozenset({3})}


def test_union_find_is_transitive():
    union = UnionFind()
    union.union(1, 2)
    union.union(2, 3)
    union.union(4, 5)
    assert union.find(1) == union.find(3)
    assert union.find(1) != union.find(4)


def test_union_find_handles_repeated_unions():
    union = UnionFind()
    for _ in range(3):
        union.union(1, 2)
    assert union.find(1) == union.find(2)


# --- the merged row ------------------------------------------------------

@pytest.fixture
def merge_schema(db, temp_schema):
    from importer import tables as t
    for table in (t.OSM_LINE, t.LINE_ENDS, t.OSM_SEARCH_OBJECT):
        db.execute(t.ddl(temp_schema, table))
    return temp_schema


def add_way(db, schema, params, osm_id, cls, category, n1, n2, name='Kölner Straße', inner=(),
            x=None):
    """A 10 m way from `x` (EPSG:3857 at the equator, so metres), by default osm_id * 10."""
    from lib import text
    search_name = text.expand_street(name)
    x = osm_id * 10 if x is None else x
    db.execute(f'insert into {schema}.osm_line (osm_id, class, name, z_order, minzoom, geom) '
               f"values (%s, %s, %s, 0, 0, st_geomfromtext('LINESTRING({x} 0, {x + 10} 0)', 3857))",
               (osm_id, cls, name))
    db.execute(f'insert into {schema}._line_ends values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
               (osm_id, name, search_name, text.phonetic(search_name),
                text.phonetic_tokens(search_name), cls, category, params.rank(cls),
                params.merge_group(cls), n1, n2, list(inner)))


def merge(schema, classifier) -> int:
    # The import's connection: merge_lines reads through a named cursor, which needs a
    # transaction, and the db fixture's connection is autocommit.
    from importer import postprocess
    from lib import db as db_module
    with db_module.connection() as conn:
        return postprocess.merge_lines(conn, schema, classifier)


def merged(db, schema):
    return db.execute(
        f'select category, class, cardinality(osm_ids) from {schema}.osm_search_object').fetchall()


def test_a_street_with_a_named_crossing_and_sidepath_keeps_its_road_class(
        db, merge_schema, classifier, params):
    """Kölner Straße in Düsseldorf-Oberbilk: the carriageways share end nodes
    with a crossing way and a cycleway that carry the street's name. Taken by
    min(), the crossing's category (importance 0) dropped the whole street
    from search, and without it the cycleway's made it a path."""
    add_way(db, merge_schema, params, 1, 'cls_road_secondary', 'cat_built_roads_secondary', 10, 20)
    add_way(db, merge_schema, params, 2, 'cls_road_path',
            'cat_built_roads_crossing_pathcrossing_bicyclefoot', 20, 30)
    add_way(db, merge_schema, params, 3, 'cls_road_path', 'cat_built_roads_cycleway', 30, 40)
    assert merge(merge_schema, classifier) == 1
    assert merged(db, merge_schema) == [('cat_built_roads_secondary', 'cls_road_secondary', 3)]


def test_equal_importance_takes_the_higher_road_class(db, merge_schema, classifier, params):
    # Both are roads of importance 80; "minor" sorts first, the secondary road ranks higher.
    add_way(db, merge_schema, params, 1, 'cls_road_minor', 'cat_built_roads_minor', 10, 20)
    add_way(db, merge_schema, params, 2, 'cls_road_secondary', 'cat_built_roads_secondary', 20, 30)
    assert merge(merge_schema, classifier) == 1
    assert merged(db, merge_schema) == [('cat_built_roads_secondary', 'cls_road_secondary', 2)]


def test_a_bridge_does_not_give_the_street_its_class(db, merge_schema, classifier, params):
    """A bridge ranks with its road; the street is the road, not the bridge."""
    add_way(db, merge_schema, params, 1, 'cls_road_primary_bridge', 'cat_built_roads_primary', 10, 20)
    add_way(db, merge_schema, params, 2, 'cls_road_primary', 'cat_built_roads_primary', 20, 30)
    assert merge(merge_schema, classifier) == 1
    assert merged(db, merge_schema) == [('cat_built_roads_primary', 'cls_road_primary', 2)]


def test_a_river_of_several_ways_is_one_object(db, merge_schema, classifier, params):
    """A river split into 40 ways was 40 hits."""
    for osm_id in (1, 2, 3):
        add_way(db, merge_schema, params, osm_id, 'cls_waterway_river',
                'cat_geography_water_river_river', osm_id * 10, osm_id * 10 + 10, name='Stör')
    assert merge(merge_schema, classifier) == 1
    assert merged(db, merge_schema) == [('cat_geography_water_river_river', 'cls_waterway_river', 3)]


def test_a_sidewalk_at_an_inner_node_merges_through_merge_lines(
        db, merge_schema, classifier, params):
    """The inner nodes reach components() from _line_ends: the street keeps its class."""
    add_way(db, merge_schema, params, 1, 'cls_road_secondary', 'cat_built_roads_secondary',
            10, 20, inner=[14, 15, 16])
    add_way(db, merge_schema, params, 2, 'cls_road_path', 'cat_built_roads_footway', 15, 30)
    assert merge(merge_schema, classifier) == 1
    assert merged(db, merge_schema) == [('cat_built_roads_secondary', 'cls_road_secondary', 2)]


def test_a_road_and_a_stream_of_one_name_stay_apart(db, merge_schema, classifier, params):
    """They share an end node at a ford. Merged, the stream would be part of a
    street, and osm_street would offer it to the address search."""
    add_way(db, merge_schema, params, 1, 'cls_road_minor', 'cat_built_roads_minor', 10, 20, name='Mühlbach')
    add_way(db, merge_schema, params, 2, 'cls_waterway_stream', 'cat_geography_water_stream_stream',
            20, 30, name='Mühlbach')
    assert merge(merge_schema, classifier) == 2


# --- merged lines folded by distance --------------------------------------

def merge_near(schema, params) -> int:
    from importer import postprocess
    from lib import db as db_module
    with db_module.connection() as conn:
        return postprocess.merge_near_lines(conn, schema, params.merge_near_m)


def test_a_street_broken_by_a_square_is_one_object(db, merge_schema, classifier, params):
    """Kölner Straße in Düsseldorf runs 103 m across Worringer Platz under
    the square's name: no shared node, and it was two results."""
    secondary = ('cls_road_secondary', 'cat_built_roads_secondary')
    add_way(db, merge_schema, params, 1, *secondary, 10, 20, x=0)
    add_way(db, merge_schema, params, 2, *secondary, 30, 40, x=110)
    assert merge(merge_schema, classifier) == 2
    assert merge_near(merge_schema, params) == 1
    assert merged(db, merge_schema) == [('cat_built_roads_secondary', 'cls_road_secondary', 2)]


def test_same_name_and_category_beyond_the_distance_stay_apart(
        db, merge_schema, classifier, params):
    """Bahnhofstraße in two neighbouring villages: the distance is what keeps them apart."""
    secondary = ('cls_road_secondary', 'cat_built_roads_secondary')
    add_way(db, merge_schema, params, 1, *secondary, 10, 20, x=0)
    add_way(db, merge_schema, params, 2, *secondary, 30, 40, x=10 + params.merge_near_m + 50)
    merge(merge_schema, classifier)
    assert merge_near(merge_schema, params) == 0
    assert len(merged(db, merge_schema)) == 2


def test_a_sidewalk_of_the_name_nearby_stays_apart(db, merge_schema, classifier, params):
    """Only one category folds: a path beside the street is not the street."""
    add_way(db, merge_schema, params, 1, 'cls_road_secondary', 'cat_built_roads_secondary',
            10, 20, x=0)
    add_way(db, merge_schema, params, 2, 'cls_road_path', 'cat_built_roads_path', 30, 40, x=20)
    merge(merge_schema, classifier)
    assert merge_near(merge_schema, params) == 0
    assert len(merged(db, merge_schema)) == 2


# --- a node folded into the area of its name and category ----------------

@pytest.fixture
def twin_schema(db, temp_schema):
    from importer import tables as t
    for table in (t.OSM_SEARCH_OBJECT, t.OSM_SEARCH_ADDRESS):
        db.execute(t.ddl(temp_schema, table))
    return temp_schema


def add_object(db, schema, osm_id, name, category, geometry):
    column = 'geom_point' if geometry.startswith('POINT') else 'geom_polygon'
    return db.execute(
        f'insert into {schema}.osm_search_object (osm_ids, name, search_name, search_text, '
        f'categories, category, {column}, geom_center, tags) '
        f"values (%s, %s, lower(%s), lower(%s), %s, %s, st_geomfromtext(%s, 4326), "
        f"st_pointonsurface(st_geomfromtext(%s, 4326)), %s) returning id",
        ([osm_id], name, name, name, [category], category, geometry, geometry,
         f'{{"name": "{name}"}}')).fetchone()[0]


def test_a_station_mapped_as_node_and_area_is_one_object(db, twin_schema):
    """"Neumünster Bahnhof" was the station three times: a node and its outline
    (and the outline once more as a line, the other import fix)."""
    from importer import postprocess
    from lib import db as db_module
    station = 'cat_built_transport_station'
    area = add_object(db, twin_schema, 2, 'Neumünster', station,
                      'MULTIPOLYGON(((10 54, 10.01 54, 10.01 54.01, 10 54.01, 10 54)))')
    node = add_object(db, twin_schema, 1, 'Neumünster', station, 'POINT(10.005 54.005)')
    # Same name, other category: a shop in a mall of its name stays a shop.
    add_object(db, twin_schema, 3, 'Neumünster', 'cat_poi_shopping', 'POINT(10.006 54.006)')
    # Same name and category, outside: another station.
    add_object(db, twin_schema, 4, 'Neumünster', station, 'POINT(11 54)')
    db.execute(f'insert into {twin_schema}.osm_search_address (osm_id, street, search_street, '
               f"housenumber, geom, id_object) values (1, 'Bahnhofstraße', 'bahnhofstrasse', '1', "
               f"st_geomfromtext('POINT(10.005 54.005)', 4326), %s)", (node,))
    with db_module.connection() as conn:
        assert postprocess.merge_node_into_area(conn, twin_schema) == 1
    rows = db.execute(f'select id, osm_ids, category, st_astext(geom_center) '
                      f'from {twin_schema}.osm_search_object order by id').fetchall()
    assert [r[1] for r in rows] == [[2, 1], [3], [4]]
    assert rows[0][0] == area and rows[0][3] == 'POINT(10.005 54.005)'
    assert db.execute(f'select id_object from {twin_schema}.osm_search_address').fetchone()[0] == area
