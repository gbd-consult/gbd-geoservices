"""What the pbf passes decide per object, without a pbf."""

from __future__ import annotations

import pytest

pytest.importorskip('osmium', reason='pyosmium is installed in the container')

from importer import passes  # noqa: E402


def is_line(classifier, tags):
    return passes.closed_way_is_line(classifier, classifier.tag_bits(tags), tags)


@pytest.mark.parametrize('tags', [
    # A loop or a turning circle: as an area it has no class and was a second
    # search object, filed as "other road".
    {'highway': 'residential', 'name': 'name_1'},
    {'highway': 'living_street', 'name': 'name_1'},
    # A closed pedestrian way without area=yes is a loop, though the
    # classifier has an area class for it.
    {'highway': 'pedestrian', 'name': 'name_1'},
    # A race circuit (Heidbergring): a track, not a field.
    {'highway': 'raceway', 'sport': 'motor', 'name': 'name_1'},
    {'railway': 'rail', 'name': 'name_1'},
    {'amenity': 'school', 'area': 'no', 'name': 'name_1'},
])
def test_a_closed_line(classifier, tags):
    assert is_line(classifier, tags)


@pytest.mark.parametrize('tags', [
    {'highway': 'pedestrian', 'area': 'yes', 'name': 'name_1'},
    # A square that says so with place=square rather than area=yes.
    {'highway': 'pedestrian', 'place': 'square', 'name': 'name_1'},
    # "Autohof Neumünster": a line and an area of one name, two results.
    {'highway': 'services', 'shop': 'yes', 'name': 'name_1'},
    {'highway': 'rest_area', 'name': 'name_1'},
    {'landuse': 'forest'},
    {'amenity': 'school', 'name': 'name_1'},
    # A class in both shapes: the area is what a click hits.
    {'public_transport': 'platform', 'railway': 'platform', 'name': 'name_1'},
    # No class in either shape, only a name: one object, the area.
    {'power': 'substation', 'name': 'name_1'},
])
def test_a_closed_area(classifier, tags):
    assert not is_line(classifier, tags)


@pytest.mark.parametrize('tags', [
    {'highway': 'residential', 'name': 'name_1'},
    {'highway': 'services', 'shop': 'yes', 'name': 'name_1'},
    {'power': 'substation', 'name': 'name_1'},
    {'historic': 'archaeological_site', 'name': 'name_1'},
    {'building:part': 'yes', 'name': 'name_1'},
])
def test_a_closed_way_is_written_by_one_pass(classifier, tags):
    """The ways pass writes the line exactly when the areas pass drops the
    area: 1 443 ways on de_sh were written by both."""
    admin = passes.admin_classes(classifier)
    bits = classifier.tag_bits(tags)
    line_writes = passes.line_dispatch(
        classifier, admin, tags, level=None, relevant=True,
        closed_area=not is_line(classifier, tags))
    area = classifier.classify(bits, 'polygon')
    area_writes = passes.worth_keeping(area, tags) and not is_line(classifier, tags)
    assert bool(line_writes) != bool(area_writes)


@pytest.mark.parametrize('option, ways', [
    ('flex_mem', 'flex_mem'),
    # Two passes may run at once; one file would be written by both.
    ('sparse_file_array,/data/tmp/nodes', 'sparse_file_array,/data/tmp/nodes.ways'),
])
def test_a_file_node_cache_is_a_file_per_pass(monkeypatch, option, ways):
    monkeypatch.setattr(passes.config, 'opt', lambda path, default=None: option)
    assert passes.location_store('ways') == ways
    assert passes.location_store('areas') == ways.replace('.ways', '.areas')


def test_no_osm_object_is_two_search_objects(db, small):
    """A closed way the ways and areas passes both wrote was two results of
    one name ("Autohof Neumünster", "Aalbek-West"): 1 443 on de_sh."""
    twice = db.execute(f"""
        select osm_ids from {small}.osm_search_object
        where cardinality(osm_ids) = 1 group by osm_ids having count(*) > 1
    """).fetchall()
    assert twice == []
